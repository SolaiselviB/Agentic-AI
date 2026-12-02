from desk.retrieval import retrieve_chunks
from desk.generation import generate_answer
from desk.session import save_session, load_session
from desk.llm import stream_response, MODEL, SYSTEM_PROMPT, rewrite_query
from dotenv import load_dotenv
import os
import tiktoken


load_dotenv()


MAX_HISTORY_TOKENS = 4000



# Local token estimation for GPT conversation history
ENCODING = tiktoken.get_encoding("o200k_base")


def get_token_count(messages):

    total_tokens = 0

    for message in messages:

        role = message.get("role", "")

        text = "".join(
            part.get("text", "")
            for part in message.get("parts", [])
        )

        # Count role and message content
        total_tokens += len(
            ENCODING.encode(role + text)
        )

        # Approximate message formatting overhead
        total_tokens += 4

    return total_tokens



def trim_history(messages):

    while True:

        token_count = get_token_count(messages)

        if token_count <= MAX_HISTORY_TOKENS:
            break

        removable_index = None

        # Preserve the first user/model exchange.
        # Search for the oldest complete exchange after it.
        for i in range(2, len(messages) - 1):

            if (
                messages[i]["role"] == "user"
                and messages[i + 1]["role"] == "model"
            ):
                removable_index = i
                break

        if removable_index is None:
            print(
                "\n[History exceeds the token limit, but "
                "no complete conversation turn can be removed.]"
            )
            break

        del messages[removable_index:removable_index + 2]

        print(
            "\n[Oldest conversation turn removed. "
            "First message preserved.]"
        )

    return messages



def start_chat():

    messages = []

    total_input_tokens = 0
    total_output_tokens = 0

    print("\n===== DESK CHAT =====")
    print("Start chatting with Desk.")
    print("Commands: /reset, /save <name>, /load <name>, /exit")

    while True:

        question = input("\n\nYou: ").strip()

        if not question:
            continue

        # Exit command
        if question == "/exit":
            print("\nEnding conversation.")
            break

        # Reset conversation
        if question == "/reset":

            messages.clear()

            total_input_tokens = 0
            total_output_tokens = 0

            print("Conversation reset.")
            continue

        # Save session
        if question.startswith("/save "):

            name = question.split(maxsplit=1)[1].strip()

            if not name:
                print("Please provide a session name.")
                continue

            save_session(name, messages)
            continue

        # Load session
        if question.startswith("/load "):

            name = question.split(maxsplit=1)[1].strip()

            try:
                messages = load_session(name)

                total_input_tokens = 0
                total_output_tokens = 0

            except (FileNotFoundError, ValueError) as error:
                print(f"Error: {error}")

            continue

        if question.startswith("/"):
            print("Unknown command.")
            continue

        # Add new user message
        messages.append({
            "role": "user",
            "parts": [{"text": question}]
        })

        # Keep history within the token limit
        messages = trim_history(messages)

        print("\nDesk: ", end="", flush=True)

        try:
            # 1. Retrieve relevant documents
          

                        # 1. Build conversation history
            history = "\n".join(
                f"{message['role']}: " +
                "".join(
                    part.get("text", "")
                    for part in message.get("parts", [])
                )
                for message in messages[:-1]
            )

            # 2. Rewrite follow-up into a standalone search query
            search_query = rewrite_query(question, history)

            print(f"\n[Search query: {search_query}]")

            # 3. Retrieve using the rewritten query
            chunks = retrieve_chunks(search_query, top_k=5)

            # 4. Generate grounded answer using the original question
            answer = generate_answer(question, chunks)

            print(answer)

            # 5. Save answer in conversation history
            messages.append({
                "role": "model",
                "parts": [{"text": answer}]
            })

        except Exception as error:

            messages.pop()
            print(f"\nError: {error}")

        




# c- 2 stretch


# from desk.llm import stream_response, MODEL, SYSTEM_PROMPT
# from desk.session import save_session, load_session
# from google import genai

# from dotenv import load_dotenv
# import os


# load_dotenv()

# API_KEY = os.getenv("GEMINI_API_KEY")

# MAX_HISTORY_TOKENS = 4000


# def get_token_count(messages):

#     client = genai.Client(api_key=API_KEY)

#     result = client.models.count_tokens(
#         model=MODEL,
#         contents=messages
#     )

#     return result.total_tokens or 0



# def trim_history(messages):

#     while True:

#         token_count = get_token_count(messages)

#         if token_count <= MAX_HISTORY_TOKENS:
#             break

#         # Preserve the first user message and its first model response.
#         # Remove the oldest complete exchange after the pinned pair.
#         removable_index = None

#         for i in range(2, len(messages) - 1):

#             if (
#                 messages[i]["role"] == "user"
#                 and messages[i + 1]["role"] == "model"
#             ):
#                 removable_index = i
#                 break

#         # Do not remove the pinned messages or the current pending message.
#         if removable_index is None:
#             print(
#                 "\n[History exceeds the token limit, but no "
#                 "complete conversation turn can be removed.]"
#             )
#             break

#         del messages[removable_index:removable_index + 2]

#         print(
#             "\n[Oldest conversation turn removed. "
#             "First message preserved.]"
#         )

#     return messages



# def start_chat():

#     messages = []

#     total_input_tokens = 0
#     total_output_tokens = 0

#     print("\n===== DESK CHAT =====")
#     print("Start chatting with Desk.")
#     print("Commands: /reset, /save <name>, /load <name>, /exit")

#     while True:

#         question = input("\n\nYou: ").strip()

#         if not question:
#             continue

#         # Exit command
#         if question == "/exit":
#             print("\nEnding conversation.")
#             break

#         # Reset conversation
#         if question == "/reset":

#             messages.clear()

#             total_input_tokens = 0
#             total_output_tokens = 0

#             print("Conversation reset.")
#             continue

#         # Save session
#         if question.startswith("/save "):

#             name = question.split(maxsplit=1)[1].strip()

#             if not name:
#                 print("Please provide a session name.")
#                 continue

#             save_session(name, messages)
#             continue

#         # Load session
#         if question.startswith("/load "):

#             name = question.split(maxsplit=1)[1].strip()

#             try:
#                 messages = load_session(name)

#                 total_input_tokens = 0
#                 total_output_tokens = 0

#             except (FileNotFoundError, ValueError) as error:
#                 print(f"Error: {error}")

#             continue

#         if question.startswith("/"):
#             print("Unknown command.")
#             continue

#         # Add new user message
#         messages.append({
#             "role": "user",
#             "parts": [{"text": question}]
#         })

#         # Keep history within the token limit
#         messages = trim_history(messages)

#         print("\nDesk: ", end="", flush=True)

#         try:

#             result = stream_response(messages)

#             answer = result["answer"]

#             # Store model response in history
#             messages.append({
#                 "role": "model",
#                 "parts": [{"text": answer}]
#             })

#             input_tokens = result["input_tokens"]
#             output_tokens = result["output_tokens"]

#             total_input_tokens += input_tokens
#             total_output_tokens += output_tokens

#             print("\n\n------ TOKEN USAGE ------")
#             print(f"Input tokens this turn: {input_tokens}")
#             print(f"Output tokens this turn: {output_tokens}")
#             print(
#                 f"Running input total: {total_input_tokens}"
#             )
#             print(
#                 f"Running output total: {total_output_tokens}"
#             )
#             print(
#                 f"Running total: "
#                 f"{total_input_tokens + total_output_tokens}"
#             )
#             print("------------------------")

#         except Exception as error:

#             # Remove failed user message so it isn't
#             # accidentally sent as part of the next turn
#             messages.pop()

#             print(f"\nError: {error}")
