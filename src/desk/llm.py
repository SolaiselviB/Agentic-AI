
import os
import time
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
                instructions=SYSTEM_PROMPT,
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
