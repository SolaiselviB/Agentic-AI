import time
from .gemini_agents import GeminiSpecialist, SpecialistResult


def run_single_agent_gemini(orders, deterministic_report, client_factory=None, max_tokens=40000):
    """One-context Gemini baseline. Source-derived findings remain authoritative."""
    started = time.perf_counter()
    agent = GeminiSpecialist("single-agent", "You are the lead auditor. Analyze supplied pricing and policy evidence and summarize it without inventing facts.", SpecialistResult, max_calls=1, max_tokens=max_tokens, client_factory=client_factory or __import__('desk.llm', fromlist=['get_client']).get_client)
    result = agent.run({"orders": [{"order_id": o["order_id"], "customer": o.get("customer")} for o in orders], "pricing_findings": deterministic_report["pricing_findings"], "policy_findings": deterministic_report["policy_findings"]})
    usage = agent.usage.__dict__ | {"total_tokens": agent.usage.total_tokens, "input_tokens": agent.usage.input_tokens if agent.usage.available else None, "output_tokens": agent.usage.output_tokens if agent.usage.available else None}
    return {"gemini": result, "model": agent.model, "provider_calls": agent.usage.calls, "wall_clock_seconds": time.perf_counter()-started, "partial": result.get("partial", False), "token_usage": usage, "deterministic": deterministic_report}
