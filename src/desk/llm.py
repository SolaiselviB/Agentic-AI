
import os
import time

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
