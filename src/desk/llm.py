import re
import json
import os
import time
import asyncio
from desk.schemas import OrderRequest
from pydantic import ValidationError
from dotenv import load_dotenv
from openai import (
    OpenAI,
    APIConnectionError,
    APITimeoutError,
    RateLimitError,
    APIStatusError,
)
from desk.mcp_client import (
    discover_all_tools,
    convert_to_openai_tools,
    call_mcp_tool,
)

load_dotenv()

# GPT configuration
API_KEY = os.getenv("GPT_API_KEY")
BASE_URL = os.getenv("GPT_BASE_URL")
MODEL = os.getenv("GPT_MODEL", "gpt-6.2-sol")

TIMEOUT = float(os.getenv("REQUEST_TIMEOUT", "30"))
MAX_RETRIES = int(os.getenv("MAX_RETRIES", "3"))

INPUT_PRICE = float(
    os.getenv("GPT_INPUT_PRICE_PER_MILLION", "0")
)
OUTPUT_PRICE = float(
    os.getenv("GPT_OUTPUT_PRICE_PER_MILLION", "0")
)

SYSTEM_PROMPT = """
You are Desk, a customer-operations assistant
for Meridian Supply Co.

Be clear and professional.
Do not invent order details or company policies.
If you do not know something, say so.
"""


def get_client():

    if not API_KEY:
        raise ValueError("GPT_API_KEY is missing in .env")

    if not BASE_URL:
        raise ValueError("GPT_BASE_URL is missing in .env")

    return OpenAI(
        base_url=BASE_URL,
        api_key=API_KEY,
        timeout=TIMEOUT
    )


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
    openai_tools = convert_to_openai_tools(mcp_tools)


    """Run a multi-step agent using the GPT Responses API."""

    start_time = time.monotonic()
    total_tokens = 0
    seen_calls = set()
    trace_step = 0
    attempted_actions = []
    completed_actions = []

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
    """

    response = client.responses.create(
        model=MODEL,
        instructions=instructions,
        input=question,
        tools=openai_tools,
    )

    while True:

        # Track token usage
        usage = response.usage
        if usage:
            total_tokens += (
                usage.input_tokens + usage.output_tokens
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

            result = await call_mcp_tool(
                call.name,
                arguments,
            )

            if isinstance(result, dict) and result.get("ok") is not False:
                completed_actions.append(call.name)

            result_text = json.dumps(result, default=str)

            # Readable execution trace
            print(f"\n[AGENT STEP {trace_step}]")
            print(f"Tool: {call.name}")
            print(f"Arguments: {call.arguments}")
            print(f"Result size: {len(result_text)} characters")
            print(f"Tokens used so far: {total_tokens}")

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