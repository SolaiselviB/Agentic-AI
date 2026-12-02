
# import argparse

# from desk.llm import ask_model


# def main():

#     parser = argparse.ArgumentParser(
#         description="Desk - Meridian Supply Co. assistant"
#     )

#     subparsers = parser.add_subparsers(
#         dest="command",
#         required=True
#     )

#     ask_parser = subparsers.add_parser("ask")
#     ask_parser.add_argument(
#         "question",
#         help="Question to ask Desk"
#     )
#     ask_parser.add_argument(
#         "--model",
#         help="Choose the Gemini model"
#     )

#     ask_parser.add_argument(
#         "--temperature",
#         type=float,
#         default=0.7,
#         help="Control response randomness"
#     )

#     args = parser.parse_args()

#     if args.command == "ask":

#         try:
#             result = ask_model(args.question, model=args.model, temperature=args.temperature)

#             print("\nDesk:")
#             print(result["answer"])

#             print("\n========== USAGE ==========")
#             print(f"Model: {__import__('os').getenv('GEMINI_MODEL')}")
#             print(f"Input tokens: {result['input_tokens']}")
#             print(f"Output tokens: {result['output_tokens']}")
#             print(f"Latency: {result['latency']:.2f} seconds")
#             print(f"Estimated cost: ${result['cost']:.8f}")
#             print("===========================\n")

#         except Exception as error:
#             print(f"\nError: {error}")


# if __name__ == "__main__":
#     main()


#c-2


# import argparse

# from desk.llm import ask_model
# from desk.chat import start_chat

# def main():

#     parser = argparse.ArgumentParser(
#         description="Desk - Meridian Supply Co. assistant"
#     )

#     subparsers = parser.add_subparsers(
#         dest="command",
#         required=True
#     )

#     ask_parser = subparsers.add_parser("ask")
#     ask_parser.add_argument(
#         "question",
#         help="Question to ask Desk"
#     )
    
#     chat_parser = subparsers.add_parser(
#         "chat",
#         help="Start an interactive conversation"
#     )
    
#     ask_parser.add_argument(
#         "--model",
#         help="Choose the Gemini model"
#     )

#     ask_parser.add_argument(
#         "--temperature",
#         type=float,
#         default=0.7,
#         help="Control response randomness"
#     )

#     args = parser.parse_args()

#     if args.command == "ask":

#     # Keep your existing Challenge 1 implementation here

#         try:
#             result = ask_model(
#                 args.question,
#                 model=args.model,
#                 temperature=args.temperature
#             )

#             print("\nDesk:")
#             print(result["answer"])

#             print("\n========== USAGE ==========")
#             print(f"Model: {result['model']}")
#             print(f"Input tokens: {result['input_tokens']}")
#             print(f"Output tokens: {result['output_tokens']}")
#             print(f"Latency: {result['latency']:.2f} seconds")
#             print(f"Estimated cost: ${result['cost']:.8f}")
#             print("===========================")

#         except Exception as error:
#             print(f"\nError: {error}")

#     elif args.command == "chat":

#         start_chat()

# c- 3


import argparse

from desk.llm import ask_model
from desk.chat import start_chat
from desk.retrieval import retrieve_chunks
from desk.generation import generate_answer


def main():

    parser = argparse.ArgumentParser(
        description="Desk - Meridian Supply Co. assistant"
    )

    subparsers = parser.add_subparsers(
        dest="command",
        required=True
    )

    ask_parser = subparsers.add_parser(
        "ask",
        help="Ask a question using Meridian documents"
    )

    ask_parser.add_argument(
        "question",
        help="Question to ask Desk"
    )

    ask_parser.add_argument(
        "--debug",
        action="store_true",
        help="Display retrieved chunks and similarity scores"
    )

    chat_parser = subparsers.add_parser(
        "chat",
        help="Start an interactive conversation"
    )

    args = parser.parse_args()

    if args.command == "ask":

        try:
            # 1. Retrieve relevant document chunks
            chunks = retrieve_chunks(args.question, top_k=4)

            # 2. Display retrieved chunks when debug is enabled
            if args.debug:
                print("\n===== RETRIEVED CHUNKS =====")

                for chunk in chunks:
                    print(f"\nSource: {chunk['source']}")
                    print(f"Citation: {chunk['citation']}")
                    print(f"Similarity: {chunk['similarity']:.4f}")
                    print(f"Content:\n{chunk['content']}")

                print("\n============================")

            # 3. Generate an answer using retrieved context
            answer = generate_answer(args.question, chunks)

            print("\nDesk:")
            print(answer)

        except Exception as error:
            print(f"\nError: {error}")

    elif args.command == "chat":

        start_chat()


if __name__ == "__main__":
    main()
