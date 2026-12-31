import re
import uuid
import json
import os
import time
import asyncio
import tiktoken
from pathlib import Path
from desk.schemas import OrderRequest
from pydantic import ValidationError
from dotenv import load_dotenv
from google import genai
from google.genai import types
from desk.mcp_client import (
    discover_all_tools,
    convert_to_openai_tools,
    select_relevant_tools,
    call_mcp_tool,
)

load_dotenv()

# Gemini configuration. GOOGLE_API_KEY is accepted for compatibility with the
# Google SDK, while GEMINI_API_KEY remains the documented project setting.
API_KEY = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

TIMEOUT = float(os.getenv("REQUEST_TIMEOUT", "30"))
MAX_RETRIES = int(os.getenv("MAX_RETRIES", "3"))

INPUT_PRICE = float(os.getenv("GEMINI_INPUT_PRICE_PER_MILLION", "0"))
OUTPUT_PRICE = float(os.getenv("GEMINI_OUTPUT_PRICE_PER_MILLION", "0"))


class APIConnectionError(Exception):
    pass


class APITimeoutError(Exception):
    pass


class RateLimitError(Exception):
    pass


class APIStatusError(Exception):
    def __init__(self, message="Gemini API error", status_code=500):
        super().__init__(message)
        self.status_code = status_code


class _Usage:
    def __init__(self, metadata=None):
        metadata = metadata or object()
        self.input_tokens = getattr(metadata, "prompt_token_count", 0) or 0
        self.output_tokens = getattr(metadata, "candidates_token_count", 0) or 0


class _FunctionCall:
    type = "function_call"

    def __init__(self, name, arguments, call_id):
        self.name, self.arguments, self.call_id = name, json.dumps(arguments), call_id


class _GeminiResponse:
    def __init__(self, response, response_id):
        self._response = response
        self.id = response_id
        self.usage = _Usage(getattr(response, "usage_metadata", None))
        self.output_text = getattr(response, "text", "") or ""
        self.output = []
        candidate = (getattr(response, "candidates", None) or [None])[0]
        content = getattr(candidate, "content", None)
        for part in getattr(content, "parts", None) or []:
            function_call = getattr(part, "function_call", None)
            if function_call:
                args = dict(getattr(function_call, "args", {}) or {})
                self.output.append(_FunctionCall(
                    getattr(function_call, "name", ""), args,
                    f"gemini-call-{uuid.uuid4().hex}",
                ))


class _GeminiResponses:
    def __init__(self, client):
        self.client = client
        self.histories = {}

    @staticmethod
    def _tool_config(tools):
        declarations = []
        for tool in tools or []:
            if tool.get("type") != "function":
                continue
            declarations.append(types.FunctionDeclaration(
                name=tool["name"],
                description=tool.get("description", ""),
                parameters=tool.get("parameters", {"type": "object", "properties": {}}),
            ))
        return [types.Tool(function_declarations=declarations)] if declarations else None

    @staticmethod
    def _contents(value):
        if isinstance(value, str):
            return value
        if isinstance(value, list):
            parts = []
            for item in value:
                if isinstance(item, dict) and item.get("type") == "function_call_output":
                    parts.append(f"Tool result for {item.get('call_id')}: {item.get('output')}")
                elif isinstance(item, dict):
                    parts.append(item.get("content", item.get("text", json.dumps(item))))
                else:
                    parts.append(str(item))
            return "\n".join(parts)
        return str(value)

    def create(self, *, model, instructions=None, input=None, tools=None, stream=False,
               previous_response_id=None, temperature=None, **kwargs):
        history = list(self.histories.get(previous_response_id, []))
        if instructions:
            history.insert(0, instructions)
        history.append(self._contents(input))
        config = types.GenerateContentConfig(
            system_instruction=instructions,
            temperature=temperature,
            tools=self._tool_config(tools),
        )
        response = self.client.models.generate_content(
            model=model, contents=history, config=config,
        )
        response_id = f"gemini-response-{uuid.uuid4().hex}"
        self.histories[response_id] = history + [getattr(response, "text", "") or ""]
        wrapped = _GeminiResponse(response, response_id)
        if stream:
            return self._stream(response)
        return wrapped

    def parse(self, *, model, instructions=None, input=None, text_format=None, **kwargs):
        response_schema = self._developer_schema(text_format) if text_format else None
        config = types.GenerateContentConfig(
            system_instruction=instructions,
            response_mime_type="application/json",
            response_schema=response_schema,
            max_output_tokens=kwargs.get("max_output_tokens"),
        )
        response = self.client.models.generate_content(
            model=model, contents=self._contents(input), config=config,
        )
        wrapped = _GeminiResponse(response, f"gemini-response-{uuid.uuid4().hex}")
        raw = json.loads(wrapped.output_text)
        wrapped.output_parsed = text_format.model_validate(raw) if text_format else raw
        return wrapped

    @staticmethod
    def _developer_schema(model):
        """Return a Gemini Developer API-compatible JSON schema.

        Pydantic emits ``additionalProperties: false`` for object models.
        Gemini Developer API structured output rejects that keyword. The
        response is still validated with the original Pydantic model above.
        """
        schema = model.model_json_schema()

        def strip(value):
            if isinstance(value, dict):
                return {k: strip(v) for k, v in value.items() if k != "additionalProperties"}
            if isinstance(value, list):
                return [strip(item) for item in value]
            return value

        return strip(schema)

    @staticmethod
    def _stream(response):
        # The SDK's streaming iterator is exposed through a compatible subset.
        for chunk in response:
            text = getattr(chunk, "text", "") or ""
            if text:
                yield type("GeminiStreamEvent", (), {"type": "response.output_text.delta", "delta": text})()


class _GeminiClient:
    def __init__(self, api_key):
        # google-genai exposes timeout through HttpOptions (milliseconds).
        self._client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=int(TIMEOUT * 1000)))
        self.responses = _GeminiResponses(self._client)

SYSTEM_PROMPT = """
You are Desk, a customer-operations assistant
for Meridian Supply Co.

Be clear and professional.
Do not invent order details or company policies.
If you do not know something, say so.
"""

ENCODING = tiktoken.get_encoding("o200k_base")

MAX_TOOL_RESULT_CHARS = 4000 
COMPACTION_THRESHOLD = 12000

def count_tokens(value):
    """Estimate tokens locally without an API call."""
    if not isinstance(value, str):
        value = json.dumps(value, default=str)

    return len(ENCODING.encode(value))



RESULT_STORE_DIR = Path("tool_results")
RESULT_PAGE_SIZE = 2000


def save_tool_result(result_text):
    """Save a large tool result and return a retrieval handle."""
    RESULT_STORE_DIR.mkdir(parents=True, exist_ok=True)

    result_id = str(uuid.uuid4())
    result_path = RESULT_STORE_DIR / f"{result_id}.json"

    result_path.write_text(result_text, encoding="utf-8")

    return {
        "result_id": result_id,
        "file_path": str(result_path),
        "characters": len(result_text),
    }


def get_result_path(result_id):
    """Resolve a result ID safely."""
    try:
        result_id = str(uuid.UUID(result_id))
    except (ValueError, TypeError, AttributeError):
        raise ValueError("Invalid result ID.")

    path = RESULT_STORE_DIR / f"{result_id}.json"

    if not path.is_file():
        raise FileNotFoundError("Saved tool result not found.")

    return path


def read_tool_result(result_id, page=1):
    """Read one page of a saved tool result."""
    if page < 1:
        return {"ok": False, "error": "Page must be 1 or greater."}

    path = get_result_path(result_id)
    content = path.read_text(encoding="utf-8")

    total_chars = len(content)
    total_pages = max(
        1,
        (total_chars + RESULT_PAGE_SIZE - 1) // RESULT_PAGE_SIZE
    )

    if page > total_pages:
        return {
            "ok": False,
            "error": f"Page {page} does not exist. Total pages: {total_pages}."
        }

    start = (page - 1) * RESULT_PAGE_SIZE
    end = start + RESULT_PAGE_SIZE

    return {
        "ok": True,
        "result_id": result_id,
        "page": page,
        "total_pages": total_pages,
        "content": content[start:end],
        "has_more": page < total_pages,
    }


def search_tool_result(result_id, query):
    """Search saved result text and return matching excerpts."""
    if not query.strip():
        return {"ok": False, "error": "Search query cannot be empty."}

    path = get_result_path(result_id)
    content = path.read_text(encoding="utf-8")

    matches = []
    query_lower = query.lower()

    for line_number, line in enumerate(content.splitlines(), start=1):
        if query_lower in line.lower():
            matches.append({
                "line": line_number,
                "text": line[:500],
            })

            if len(matches) >= 20:
                break

    return {
        "ok": True,
        "result_id": result_id,
        "query": query,
        "matches": matches,
        "match_limit": 20,
    }


def limit_tool_result(result):
    """Keep small results inline and save large results to disk."""
    result_text = json.dumps(result, default=str, ensure_ascii=False)

    if len(result_text) <= MAX_TOOL_RESULT_CHARS:
        return result_text

    saved = save_tool_result(result_text)

    return json.dumps({
        "ok": True,
        "large_result_saved": True,
        "result_id": saved["result_id"],
        "characters": saved["characters"],
        "preview": result_text[:1000],
        "message": (
            "The complete result was saved to disk. "
            "Use read_tool_result with the result_id and page number "
            "to retrieve it, or search_tool_result to find matching content."
        ),
    }, ensure_ascii=False)

    
def print_context_budget(instructions, tools, question, tool_results):
    system_tokens = count_tokens(instructions)
    tool_tokens = count_tokens(tools)
    history_tokens = count_tokens(question)
    result_tokens = count_tokens(tool_results)

    estimated_total = (
        system_tokens
        + tool_tokens
        + history_tokens
        + result_tokens
    )

    print("\n===== CONTEXT BUDGET =====")
    print(f"System prompt:  {system_tokens}")
    print(f"Tool definitions: {tool_tokens}")
    print(f"History:        {history_tokens}")
    print(f"Tool results:   {result_tokens}")
    print("--------------------------")
    print(f"Estimated total: {estimated_total}")
    print("==========================\n")
    

def compact_context(question, completed_actions, attempted_actions, tool_results):
    """Build a compact summary while preserving important context."""

    recent_completed = completed_actions[-5:]
    recent_attempted = attempted_actions[-5:]
    recent_results = tool_results[-3:]

    older_completed_count = max(
        0, len(completed_actions) - len(recent_completed)
    )

    scratchpad = read_scratchpad()

    summary = f"""
ORIGINAL USER GOAL:
{question}

SAVED SCRATCHPAD:
{scratchpad}

COMPLETED ACTIONS:
{older_completed_count} earlier actions completed.
Most recent completed actions:
{recent_completed}

RECENT ATTEMPTED ACTIONS:
{recent_attempted}

RECENT TOOL RESULTS:
{recent_results}

Continue the original task. Do not repeat completed actions.
Preserve all known IDs and decisions.
Never invent missing information.
"""

    return summary



SCRATCHPAD_FILE = Path("notes.md")

START_MARKER = "<!-- SCRATCHPAD START -->"
END_MARKER = "<!-- SCRATCHPAD END -->"


def read_scratchpad():
    """Read the agent's persistent working notes."""

    content = SCRATCHPAD_FILE.read_text(encoding="utf-8")

    start = content.find(START_MARKER)
    end = content.find(END_MARKER)

    if start == -1 or end == -1 or end <= start:
        return "Scratchpad section not found."

    return content[start + len(START_MARKER):end].strip()


def update_scratchpad(new_notes):
    """Update only the scratchpad section in notes.md."""

    content = SCRATCHPAD_FILE.read_text(encoding="utf-8")

    start = content.find(START_MARKER)
    end = content.find(END_MARKER)

    if start == -1 or end == -1 or end <= start:
        raise ValueError("Scratchpad markers are missing or invalid.")

    updated = (
        content[:start + len(START_MARKER)]
        + "\n"
        + new_notes.strip()
        + "\n"
        + content[end:]
    )

    SCRATCHPAD_FILE.write_text(updated, encoding="utf-8")
    
    
def get_client():
    if not API_KEY:
        raise ValueError("GEMINI_API_KEY is missing in .env")
    return _GeminiClient(API_KEY)


def ask_model(question, model=None, temperature=0.7):

    selected_model = model or MODEL

    client = get_client()

    for attempt in range(1, MAX_RETRIES + 1):

        start_time = time.perf_counter()

        try:

            response = client.responses.create(
                model=selected_model,
                instructions=SYSTEM_PROMPT  + """

                    TOOL USAGE RULES:

                    1. For numerical questions, use the calculate tool.
                    2. Preserve every number and quantity exactly as stated by the user.
                    3. Never invent, replace, or assume prices, quantities, or percentages.
                    4. Do not introduce additional multipliers or discounts.
                    5. For a percentage discount:
                    - Original total = quantity * unit price
                    - Discount = original total * (percentage / 100)
                    - Final total = original total - discount
                    6. Use only values explicitly provided or retrieved from tools.
                    7. Present the calculator's returned result without changing it.
                    """,
                input=question
            )

            latency = time.perf_counter() - start_time

            answer = response.output_text or ""

            usage = response.usage

            input_tokens = usage.input_tokens if usage else 0
            output_tokens = usage.output_tokens if usage else 0

            cost = (
                input_tokens * INPUT_PRICE
                + output_tokens * OUTPUT_PRICE
            ) / 1_000_000

            return {
                "answer": answer,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "latency": latency,
                "cost": cost,
                "model": selected_model,
                "temperature": None,
            }

        except (
            APIConnectionError,
            APITimeoutError,
            RateLimitError
        ) as error:

            retryable = True
            error_message = f"GPT connection/API error: {error}"

        except APIStatusError as error:

            retryable = (
                error.status_code == 429
                or error.status_code >= 500
            )

            error_message = f"GPT API error: {error}"

        if not retryable:
            raise RuntimeError(error_message)

        if attempt == MAX_RETRIES:
            raise RuntimeError(
                f"Request failed after {MAX_RETRIES} attempts. "
                f"{error_message}"
            )

        wait_time = 2 ** (attempt - 1)

        print(
            f"Temporary failure. Retrying in {wait_time} seconds..."
        )

        time.sleep(wait_time)

    raise RuntimeError("Request failed.")


#challenge 5

def rewrite_query(question: str, history: str) -> str:
    """Convert a follow-up question into a standalone search query."""

    if not history.strip():
        return question

    client = get_client()

    response = client.responses.create(
        model=MODEL,
        instructions="""
        You rewrite follow-up questions into standalone search queries.

        Rules:
        1. Use conversation history to understand references
           such as 'it', 'that order', and 'what about'.
        2. Preserve the user's actual intent.
        3. Do not answer the question.
        4. Do not add facts that are not in the conversation.
        5. If the question is already standalone, keep its meaning.
        6. Return only the rewritten question.
        """,
        input=f"""
        CONVERSATION HISTORY:
        {history}

        CURRENT QUESTION:
        {question}

        STANDALONE SEARCH QUERY:
        """
    )

    rewritten = (response.output_text or "").strip()

    return rewritten or question



# Challenge 5 


def rerank_chunks(question: str, chunks: list[dict], top_k: int = 5):
    """Use GPT to rerank retrieved chunks by relevance."""

    if not chunks:
        return []

    client = get_client()

    candidates = [
        {
            "id": index,
            "source": chunk["source"],
            "chunk_index": chunk["chunk_index"],
            "content": chunk["content"],
            "metadata": chunk.get("metadata", {}),
        }
        for index, chunk in enumerate(chunks)
    ]

    response = client.responses.create(
        model=MODEL,
        instructions="""
        You are a document relevance evaluator.

        Evaluate how relevant each document chunk is
        to answering the user's question.

        Return JSON only in this format:
        {
            "ranked_ids": [0, 2, 1]
        }

        Rules:
        - Rank the most useful chunks first.
        - Consider factual relevance, not just keyword overlap.
        - Do not invent information.
        - Include only IDs from the supplied candidates.
        - Do not include duplicate IDs.
        
        - For questions about current policies, prioritize the latest
        effective version of the relevant policy.
        - Compare dates only between documents covering the same policy topic.
        - Do not prioritize an unrelated document because it has a newer date.
        - For historical questions, respect the requested date or version.
        - Retain older versions when they are useful for explaining changes
        or conflicts.
        """,
        input=f"""
        Question:
        {question}

        Candidate chunks:
        {json.dumps(candidates)}
        """
    )

    result = json.loads(response.output_text)

    ranked_ids = result["ranked_ids"]

    valid_ids = []
    for item_id in ranked_ids:
        if (
            isinstance(item_id, int)
            and 0 <= item_id < len(chunks)
            and item_id not in valid_ids
        ):
            valid_ids.append(item_id)

    # Retain any candidates GPT omitted, after its ranked results.
    valid_ids.extend(
        index for index in range(len(chunks))
        if index not in valid_ids
    )

    reranked = []

    for rank, index in enumerate(valid_ids[:top_k], start=1):
        chunk = chunks[index].copy()
        chunk["rerank_position"] = rank
        reranked.append(chunk)

    return reranked


# Challenge 3 – Structured output with validation and repair

def extract_order_request(email_text, max_repairs=2):

    client = get_client()

    repair_feedback = None

    for attempt in range(max_repairs + 1):

        instructions = """
        You are Desk, a customer-operations assistant
        for Meridian Supply Co.

        Extract the customer's information accurately.
        Do not invent missing details.
        Use null when information is unavailable.
        Identify all relevant intents.
        
        CUSTOMER EXTRACTION RULE:
        - The customer field must contain only the individual contact person's name.
        - Extract the person's name from the From header or email signature.
        - Never use the company or organization name as the customer.
        - Never combine the person's name with the company name.
        - If the person's name cannot be identified, use null.
        - The company name must not be included in the customer field.
        """

        if repair_feedback:
            instructions += f"""

            Your previous response failed validation.

            Validation error:
            {repair_feedback}

            Correct the response and return valid structured data.
            """

        try:

            response = client.responses.parse(
                model=MODEL,
                instructions=instructions,
                input=email_text,
                text_format=OrderRequest
            )

            result = response.output_parsed

            if result is None:
                raise ValueError(
                    "GPT did not return a parsed OrderRequest."
                )

            # Validate the parsed data again.
            validated_result = OrderRequest.model_validate(
                result.model_dump()
            )

            return validated_result

        except (ValidationError, ValueError) as error:

            repair_feedback = str(error)

            if attempt == max_repairs:
                raise ValueError(
                    f"Extraction failed after {max_repairs} "
                    f"repair attempts: {repair_feedback}"
                ) from error

            print(
                f"Validation failed. "
                f"Repair attempt {attempt + 1}/{max_repairs}..."
            )

    raise ValueError("Extraction failed.")

# Challenge 2 – Streaming conversation


def stream_response(messages):

    client = get_client()

    # Convert Gemini-style message history into
    # the role/content format expected by GPT.
    conversation = []

    for message in messages:

        role = message["role"]

        if role == "model":
            role = "assistant"

        content = "".join(
            part.get("text", "")
            for part in message.get("parts", [])
        )

        conversation.append({
            "role": role,
            "content": content
        })

    answer_parts = []

    input_tokens = 0
    output_tokens = 0

    response_stream = client.responses.create(
        model=MODEL,
        instructions=SYSTEM_PROMPT,
        input=conversation,
        stream=True
    )

    for event in response_stream:

        if event.type == "response.output_text.delta":

            print(event.delta, end="", flush=True)
            answer_parts.append(event.delta)

        elif event.type == "response.completed":

            usage = event.response.usage

            if usage:
                input_tokens = usage.input_tokens
                output_tokens = usage.output_tokens

        elif event.type == "response.failed":

            raise RuntimeError(
                f"GPT response failed: {event.response.error}"
            )

        elif event.type == "error":

            raise RuntimeError(
                f"GPT streaming error: {event}"
            )

    answer = "".join(answer_parts)

    return {
        "answer": answer,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens
    }




def ask_with_tools(question: str) -> str:
    """Answer a question using one round of model-requested tool calls."""

    from desk.tools import TOOL_SCHEMAS, execute_tool

    client = get_client()

    response = client.responses.create(
        model=MODEL,
        instructions=SYSTEM_PROMPT,
        input=question,
        tools=TOOL_SCHEMAS,
    )

    tool_calls = [
        item for item in response.output
        if item.type == "function_call"
    ]

    if not tool_calls:
        return response.output_text or "I couldn't generate an answer."

    tool_outputs = []

    for call in tool_calls:
        result = None

        if call.name == "calculate":
            try:
                arguments = json.loads(call.arguments)
                expression = arguments.get("expression", "")

                currency_values = re.findall(
                    r"[$₹]\s*([\d,]+(?:\.\d+)?)",
                    question
                )

                missing_values = [
                    value.replace(",", "")
                    for value in currency_values
                    if value.replace(",", "") not in expression.replace(",", "")
                ]

                if missing_values:
                    result = {
                        "ok": False,
                        "error": {
                            "type": "MissingInput",
                            "message": (
                                f"Calculator omitted user-provided amounts: "
                                f"{missing_values}. Do not guess the result."
                            )
                        }
                    }

            except (json.JSONDecodeError, AttributeError):
                pass

        if result is None:
            result = execute_tool(call.name, call.arguments)

        tool_outputs.append({
            "type": "function_call_output",
            "call_id": call.call_id,
            "output": json.dumps(result),
        })

    final_response = client.responses.create(
        model=MODEL,
        instructions=SYSTEM_PROMPT + """

        Use the returned tool results to answer.
        Never invent or alter tool results.
        If a tool reports an error or missing input,
        explain that clearly and do not guess a numerical answer.
        Do not request additional tools.
        """,
        input=list(response.output) + tool_outputs,
    )

    return final_response.output_text or "I couldn't generate a final answer."



async def run_agent_async(
    question: str,
    max_steps: int = 80,
    max_tokens: int = 50000,
    timeout_seconds: int = 120,
) -> str:
        
    mcp_tools, tool_server_map = await discover_all_tools()

    
    selected_tools = select_relevant_tools(question, mcp_tools)

    if not selected_tools:
        selected_tools = mcp_tools[:8]

    # Keep customer lookup and memory reading available.
    # The agent retrieves memory only when the task requires it.
    required_customer_tools = {
        "search_customers",
        "read_customer_memory",
    }

    selected_names = {tool.name for tool in selected_tools}

    for tool in mcp_tools:
        if (
            tool.name in required_customer_tools
            and tool.name not in selected_names
        ):
            selected_tools.append(tool)
            selected_names.add(tool.name)


    openai_tools = convert_to_openai_tools(selected_tools)
    
    openai_tools.append({
        "type": "function",
        "name": "search_tools",
        "description": (
            "Search the complete MCP tool catalogue when a required "
            "business capability is not available among the current tools. "
            "Use this to discover additional tools by describing the task."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Describe the capability or tool needed."
                }
            },
            "required": ["query"],
            "additionalProperties": False
        }
    })




    openai_tools.extend([
        {
            "type": "function",
            "name": "read_tool_result",
            "description": (
                "Read a page of a previously saved large tool result. "
                "Use the result_id returned by the original tool."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "result_id": {"type": "string"},
                    "page": {
                        "type": "integer",
                        "description": "Page number starting from 1."
                    }
                },
                "required": ["result_id", "page"],
                "additionalProperties": False
            }
        },
        {
            "type": "function",
            "name": "search_tool_result",
            "description": (
                "Search within a previously saved large tool result "
                "without reading every page."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "result_id": {"type": "string"},
                    "query": {"type": "string"}
                },
                "required": ["result_id", "query"],
                "additionalProperties": False
            }
        }
    ])



    print(
        f"\n[TOOL SELECTION] "
        f"Selected {len(selected_tools)} of {len(mcp_tools)} available tools."
    )


    """Run a multi-step agent using the GPT Responses API."""

    start_time = time.monotonic()
    total_tokens = 0
    total_input_tokens = 0
    cached_input_tokens = 0
    seen_calls = set()
    trace_step = 0
    attempted_actions = []
    completed_actions = []
    tool_result_texts = []

    def stop_report(reason: str) -> str:
        attempted = ", ".join(attempted_actions) or "None"
        completed = ", ".join(completed_actions) or "None"

        return (
            f"Agent stopped: {reason}\n\n"
            f"Actions attempted: {attempted}\n"
            f"Actions completed: {completed}\n"
            f"Total tool steps executed: {trace_step}\n"
            f"Some requested actions may remain incomplete."
        )
        
    client = get_client()

    instructions = SYSTEM_PROMPT + """

    You are an autonomous customer-operations agent.

    TOOL RULES:
    1. Complete every action explicitly requested by the user.
    2. Do not stop after retrieving information if more requested
       actions remain.
    3. For order-related tasks, retrieve all relevant orders first.
    4. For every relevant order, collect all ordered SKUs.
        Combine them into one list of unique SKUs across all relevant orders.
        Call check_stock_bulk once with that complete list.
        Do not call check_stock individually when check_stock_bulk is available.
        Report the stock result for every unique SKU.
    5. Search the relevant company policies using search_policies once.
        Review the retrieved policy information carefully.
        Reuse the retrieved policy results throughout the task.
        Do not call search_policies again unless the first result is
        empty or clearly does not cover the required policy question.
        Never invent policy rules, refund eligibility, or compensation.
        Do not treat delivery taking more than five days as proof
        of a policy violation.
        The Damaged, Missing & Incorrect Shipments policy states
        that late delivery alone does not entitle customers to
        a freight refund.
        Do not promise refunds, credits, or compensation unless
        an applicable policy explicitly supports them.
        Mention relevant policy findings in the final report.
    6. Use customer contact details returned by search_orders.
    7. If the user requests email drafts, call draft_email for
       each requested recipient. Do not merely offer to draft them.
    8. Never send emails. draft_email only saves drafts.
    9. Do not invent order details, stock quantities, email
       addresses, or policy clauses.
    10. If a requested action cannot be completed, explain exactly
        what is missing and what remains unfinished.
    11. Before responding, verify that every requested action
        has been attempted.
    12. Provide a final summary of completed and incomplete actions.
    13. CUSTOMER MEMORY:
        When a task concerns a specific customer, identify the customer
        using search_customers if the customer ID is unknown.
        Then call read_customer_memory for that customer.
        Use relevant saved preferences when completing the task.
        Do not retrieve customer memory for unrelated requests.
        Never invent customer preferences or treat missing memory
        as a known preference.
    """

    response = client.responses.create(
        model=MODEL,
        instructions=instructions,
        input=question,
        tools=openai_tools,
    )
    
    print_context_budget(
        instructions,
        openai_tools,
        question,
        tool_result_texts,
    )
    

    while True:

        # Track token usage
        # Track token usage, including cached input tokens
        usage = response.usage

        if usage:
            total_tokens += (
                usage.input_tokens + usage.output_tokens
            )
            total_input_tokens += usage.input_tokens
            
            
            input_details = getattr(
                usage, "input_tokens_details", None
            )

            cached_now = (
                getattr(input_details, "cached_tokens", 0)
                if input_details else 0
            )

            print(
                f"[USAGE DEBUG] Input: {usage.input_tokens}, "
                f"Cached: {cached_now}"
            )



            input_details = getattr(
                usage, "input_tokens_details", None
            )

            if input_details:
                cached_input_tokens += getattr(
                    input_details, "cached_tokens", 0
                )

        # Stop if the token budget is exceeded
        if total_tokens >= max_tokens:
            return stop_report(
                f"token budget reached ({total_tokens}/{max_tokens})"
            )

        # Stop if the overall time limit is exceeded
        elapsed = time.monotonic() - start_time
        if elapsed >= timeout_seconds:
            return stop_report(
                f"time limit reached ({elapsed:.1f}/{timeout_seconds} seconds)"
            )

        tool_calls = [
            item for item in response.output
            if item.type == "function_call"
        ]

        # No more tool calls means GPT has finished
        if not tool_calls:
            cache_percentage = (
                cached_input_tokens / total_input_tokens * 100
                if total_input_tokens > 0
                else 0
            )

            print("\n===== PROMPT CACHE REPORT =====")
            print(f"Total tokens used: {total_tokens}")
            print(f"Cached input tokens: {cached_input_tokens}")
            print(f"Cache hit percentage: {cache_percentage:.2f}%")
            print("================================")

            return (
                response.output_text
                or "The agent finished without a final text response."
            )


        # Stop before executing tools beyond the step limit
        if trace_step + len(tool_calls) > max_steps:
             return stop_report(
                f"maximum tool steps reached ({max_steps})"
            )

        tool_outputs = []

        for call in tool_calls:

            # Detect repeated tool calls with identical arguments
            call_key = (
                call.name,
                json.dumps(
                    json.loads(call.arguments),
                    sort_keys=True,
                ),
            )

            if call_key in seen_calls:
                print(
                    f"\n[AGENT STOP] Repeated tool call detected: "
                    f"{call.name} {call.arguments}"
                )   
                return stop_report(
                    f"repeated tool call detected: {call.name} {call.arguments}"
                )

            seen_calls.add(call_key)

            trace_step += 1

            attempted_actions.append(call.name)
            # Execute the requested tool
            
            arguments = json.loads(call.arguments)

            if call.name == "read_tool_result":
                try:
                    result = read_tool_result(
                        arguments["result_id"],
                        arguments.get("page", 1),
                    )
                except (ValueError, FileNotFoundError) as exc:
                    result = {"ok": False, "error": str(exc)}

            elif call.name == "search_tool_result":
                try:
                    result = search_tool_result(
                        arguments["result_id"],
                        arguments["query"],
                    )
                except (ValueError, FileNotFoundError) as exc:
                    result = {"ok": False, "error": str(exc)}

            elif call.name == "search_tools":
                query = arguments.get("query", "")

                matching_tools = select_relevant_tools(
                    query,
                    mcp_tools,
                    max_tools=8,
                )

                new_tool_definitions = convert_to_openai_tools(
                    matching_tools
                )

                existing_names = {
                    tool["name"] for tool in openai_tools
                }

                newly_loaded = []

                for tool in new_tool_definitions:
                    if tool["name"] not in existing_names:
                        openai_tools.append(tool)
                        existing_names.add(tool["name"])
                        newly_loaded.append(tool["name"])

                result = {
                    "ok": True,
                    "newly_loaded_tools": newly_loaded,
                    "matching_tools": [
                        {
                            "name": tool.name,
                            "description": tool.description or ""
                        }
                        for tool in matching_tools
                    ],
                    "message": (
                        "Additional tools are now available."
                        if matching_tools
                        else "No matching tools found. Try a different search query."
                    )
                }

            else:
                result = await call_mcp_tool(
                    call.name,
                    arguments,
                )

            if isinstance(result, dict) and result.get("ok") is not False:
                completed_actions.append(call.name)

            result_text = limit_tool_result(result)
            
            tool_result_texts.append(result_text)


            update_scratchpad(f"""
            ## Current Task
            {question}

            ## Completed Actions
            {completed_actions}

            ## Pending Actions
            {[a for a in attempted_actions if a not in completed_actions]}

            ## Important IDs and Decisions
            Preserve IDs and decisions found in the task and tool results.

            ## Latest Findings
            {result_text[-1500:]}
            """)

            # Readable execution trace
            print(f"\n[AGENT STEP {trace_step}]")
            print(f"Tool: {call.name}")
            print(f"Arguments: {call.arguments}")
            print(f"Result size: {len(result_text)} characters")
            print(f"Tokens used so far: {total_tokens}")



            print_context_budget(
                instructions,
                openai_tools,
                question,
                tool_result_texts,
            )


            tool_outputs.append({
                "type": "function_call_output",
                "call_id": call.call_id,
                "output": result_text,
            })

            # Check the overall time limit between tool executions
            if time.monotonic() - start_time >= timeout_seconds:
                return stop_report(
                   "time limit reached between tool executions"
                )

        # Give tool results back to GPT for its next decision
        # Estimate the current context size
        context_estimate = (
            count_tokens(instructions)
            + count_tokens(openai_tools)
            + count_tokens(question)
            + count_tokens(tool_result_texts)
        )

        if context_estimate >= COMPACTION_THRESHOLD:

            print(
                f"\n[COMPACTION] Context reached "
                f"{context_estimate} tokens."
            )

            compacted_input = compact_context(
                question,
                completed_actions,
                attempted_actions,
                tool_result_texts,
            )

            # Start a fresh Responses API conversation
            response = client.responses.create(
                model=MODEL,
                instructions=instructions,
                input=compacted_input,
                tools=openai_tools,
            )

            # Keep only recent results for future budget estimates
            completed_actions = completed_actions[-5:]
            attempted_actions = attempted_actions[-5:]
            tool_result_texts = tool_result_texts[-3:]

            print("[COMPACTION] Context reset completed.")

        else:
            # Continue the existing conversation
            response = client.responses.create(
                model=MODEL,
                previous_response_id=response.id,
                instructions=instructions,
                input=tool_outputs,
                tools=openai_tools,
            )

def run_agent(
    question: str,
    max_steps: int = 80,
    max_tokens: int = 50000,
    timeout_seconds: int = 120,
) -> str:
    return asyncio.run(
        run_agent_async(
            question=question,
            max_steps=max_steps,
            max_tokens=max_tokens,
            timeout_seconds=timeout_seconds,
        )
    )
