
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
import json
from pathlib import Path
from desk.llm import run_agent
from desk.chat import start_chat
from desk.llm import ask_model
from desk.retrieval import retrieve_chunks
from desk.generation import generate_answer
from desk.harness import HarnessRunner, PermissionMode
from desk.harness.sandbox import Sandbox, SandboxUnavailable
from desk.workflows.refund import RefundWorkflow
from desk.multi_agent.orchestrator import AuditOrchestrator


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

    harness_parser = subparsers.add_parser(
        "harness",
        help="Run Challenge 10 harness controls"
    )
    harness_subparsers = harness_parser.add_subparsers(dest="harness_command", required=True)
    harness_run = harness_subparsers.add_parser("run")
    harness_run.add_argument("goal")
    harness_run.add_argument("--mode", choices=[mode.value for mode in PermissionMode],
                             default=PermissionMode.ASK_ON_WRITE.value)
    harness_run.add_argument("--tool")
    harness_run.add_argument("--arguments", default="{}")
    harness_resume = harness_subparsers.add_parser("resume")
    harness_resume.add_argument("run_id")
    harness_resume.add_argument("--runs", default="runs")

    workflow_parser = subparsers.add_parser("workflow", help="Durable business workflows")
    workflow_sub = workflow_parser.add_subparsers(dest="workflow_command", required=True)
    refund_start = workflow_sub.add_parser("refund")
    refund_start.add_argument("request")
    refund_start.add_argument("--root", default="workflow_runs")
    refund_approve = workflow_sub.add_parser("approve")
    refund_approve.add_argument("run_id")
    refund_approve.add_argument("decision", choices=["approve", "reject", "edit-amount"])
    refund_approve.add_argument("--amount", type=float)
    refund_approve.add_argument("--root", default="workflow_runs")
    workflow_timeline = workflow_sub.add_parser("timeline")
    workflow_timeline.add_argument("run_id")
    workflow_timeline.add_argument("--root", default="workflow_runs")

    audit_parser = subparsers.add_parser("audit", help="Run order audits")
    audit_sub = audit_parser.add_subparsers(dest="audit_command", required=True)
    multi = audit_sub.add_parser("multi-agent")
    multi.add_argument("--artifact-root", default="outputs/multi_agent")
    multi.add_argument("--batch-size", type=int, default=50)
    multi.add_argument("--concurrency", type=int, default=4)
    audit_sub.add_parser("gemini-multi-agent")
    audit_sub.add_parser("gemini-single-agent")
    audit_sub.add_parser("single-agent")

    args = parser.parse_args()

    if args.command == "ask":

        try:
            answer = run_agent(args.question)

            print("\nDesk:")
            print(answer)

        except Exception as error:
            print(f"\nError: {error}")

    elif args.command == "chat":

        start_chat()

    elif args.command == "harness":
        if args.harness_command == "run":
            runner = HarnessRunner(Path("runs"), PermissionMode(args.mode))
            state = runner.start(args.goal)
            print(f"Harness run started: {state.run_id}")
            if args.tool:
                try:
                    runner.set_executor(lambda name, values: {"ok": True, "tool": name, "arguments": values})
                    result = runner.execute(args.tool, json.loads(args.arguments))
                    print(json.dumps(result, indent=2))
                except Exception as error:
                    print(f"Harness action stopped: {error}")
            runner.stop("completed")
        else:
            runner = HarnessRunner(Path(args.runs))
            state = runner.resume(args.run_id)
            print(f"Harness run resumed: {state.run_id}, step {state.step}")

    elif args.command == "workflow":
        workflow = RefundWorkflow(Path(args.root))
        if args.workflow_command == "refund":
            print(json.dumps(workflow.start(args.request), indent=2))
        elif args.workflow_command == "approve":
            print(json.dumps(workflow.approve(args.run_id, args.decision, args.amount), indent=2))
        else:
            print(json.dumps(workflow.timeline(args.run_id), indent=2))

    elif args.command == "audit":
        import sqlite3
        from desk.tools import DB_PATH
        rows=[]
        with sqlite3.connect(DB_PATH) as conn:
            conn.row_factory=sqlite3.Row
            for order in conn.execute("SELECT id, customer, status FROM orders ORDER BY id"):
                items=[dict(item) for item in conn.execute("SELECT sku, quantity, unit_price FROM order_items WHERE order_id=?", (order["id"],))]
                rows.append({"order_id":order["id"],"customer":order["customer"],"status":order["status"],"items":items})
        root = Path(__file__).resolve().parents[2] / "seed_data"
        if args.audit_command == "multi-agent":
            import threading
            from desk.multi_agent.a2a import serve
            from desk.multi_agent.pricing_auditor import PricingAuditor
            a2a_server = serve(PricingAuditor(root/"catalog.csv"), port=0)
            threading.Thread(target=a2a_server.serve_forever, daemon=True).start()
            try:
                pricing_url = f"http://127.0.0.1:{a2a_server.server_address[1]}"
                report=AuditOrchestrator(root/"catalog.csv", root/"policies", Path(args.artifact_root), args.batch_size, args.concurrency).run(rows, pricing_url=pricing_url)
            finally:
                a2a_server.shutdown(); a2a_server.server_close()
        elif args.audit_command == "gemini-multi-agent":
            report=AuditOrchestrator(root/"catalog.csv", root/"policies", Path("outputs/gemini_multi_agent"), 50, 4).run_gemini(rows)
        elif args.audit_command == "gemini-single-agent":
            from desk.multi_agent.baseline import run_single_agent
            from desk.multi_agent.gemini_baseline import run_single_agent_gemini
            deterministic = run_single_agent(rows, root/"catalog.csv", root/"policies")
            report = run_single_agent_gemini(rows, deterministic)
        else:
            from desk.multi_agent.baseline import run_single_agent
            report=run_single_agent(rows, root/"catalog.csv", root/"policies")
        print(json.dumps(report, indent=2))

if __name__ == "__main__":
    main()
