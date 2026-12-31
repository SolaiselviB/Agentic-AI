from types import SimpleNamespace
from pathlib import Path
from unittest.mock import Mock

from desk.multi_agent.gemini_agents import PricingGeminiAgent, PolicyGeminiAgent, SpecialistResult
import json
from desk.multi_agent.gemini_baseline import run_single_agent_gemini


def test_budget_exhaustion_is_partial():
    result = PricingGeminiAgent(client_factory=lambda: None, max_calls=0).run({"evidence": []})
    assert result["partial"] and "budget" in result["error"]


def test_usage_metadata_is_recorded():
    response = SimpleNamespace(output_parsed=SpecialistResult(findings=[]), usage=SimpleNamespace(input_tokens=3, output_tokens=4))
    client = lambda: SimpleNamespace(responses=SimpleNamespace(parse=lambda **kwargs: response))
    result = PricingGeminiAgent(client_factory=client).run({"evidence": []})
    assert result["usage"]["calls"] == 1
    assert result["usage"]["input_tokens"] == 3
    assert result["usage"]["output_tokens"] == 4


def test_single_agent_baseline_preserves_deterministic_findings():
    response = SimpleNamespace(output_parsed=SpecialistResult(findings=[]), usage=SimpleNamespace(input_tokens=2, output_tokens=2))
    client = lambda: SimpleNamespace(responses=SimpleNamespace(parse=lambda **kwargs: response))
    deterministic = {"pricing_findings": [{"order_id": "MS-1"}], "policy_findings": []}
    report = run_single_agent_gemini([{"order_id": "MS-1", "customer": "Acme"}], deterministic, client)
    assert report["deterministic"] == deterministic
    assert report["token_usage"]["total_tokens"] == 4


def test_input_budget_is_rejected_before_provider_call():
    calls = []
    def client():
        calls.append(True)
        return None
    result = PricingGeminiAgent(client_factory=client, max_tokens=1).run({"orders": ["x" * 100]})
    assert result["partial"] is True
    assert "pre-call" in result["error"]
    assert calls == []


def test_policy_payload_contains_orders_and_is_parsed():
    captured = {}
    response = SimpleNamespace(output_parsed=SpecialistResult(findings=[{"order_id": "MS-9", "evidence": "policy.md"}]), usage=None)
    def parse(**kwargs):
        captured.update(kwargs)
        return response
    agent = PolicyGeminiAgent(client_factory=lambda: SimpleNamespace(responses=SimpleNamespace(parse=parse)))
    result = agent.run({"orders": [{"order_id": "MS-9", "status": "cancelled"}], "policies": [{"document": "policy.md", "text": "Effective date: 2026-01-01"}]})
    payload = json.loads(captured["input"])
    assert payload["orders"][0]["order_id"] == "MS-9"
    assert result["findings"][0]["order_id"] == "MS-9"
