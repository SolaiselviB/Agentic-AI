import json
from types import SimpleNamespace
from unittest.mock import Mock
import pytest

from desk import llm
from desk.multi_agent.gemini_agents import PricingGeminiAgent, PolicyGeminiAgent, VerifierGeminiAgent, SummariserGeminiAgent, SpecialistResult
from desk.multi_agent.gemini_baseline import run_single_agent_gemini


def test_developer_schema_removes_additional_properties():
    schema = llm._GeminiResponses._developer_schema(SpecialistResult)
    assert "additionalProperties" not in json.dumps(schema)


@pytest.mark.parametrize("agent_type", [PricingGeminiAgent, PolicyGeminiAgent, VerifierGeminiAgent, SummariserGeminiAgent])
def test_specialists_construct_developer_compatible_requests(agent_type):
    captured = {}
    class Responses:
        def parse(self, **kwargs):
            captured.update(kwargs)
            return SimpleNamespace(output_parsed=SpecialistResult(findings=[]), usage=None)
    agent = agent_type(client_factory=lambda: SimpleNamespace(responses=Responses()))
    agent.run({"evidence": []})
    sanitized = llm._GeminiResponses._developer_schema(captured["text_format"])
    assert "additionalProperties" not in json.dumps(sanitized)


def test_invalid_structured_output_is_rejected():
    response = SimpleNamespace(output_parsed=None)
    agent = PricingGeminiAgent(client_factory=lambda: SimpleNamespace(responses=SimpleNamespace(parse=lambda **kwargs: response)))
    result = agent.run({"evidence": []})
    assert result["partial"] is True


def test_single_agent_uses_structured_specialist_schema():
    response = SimpleNamespace(output_parsed=SpecialistResult(findings=[]), usage=SimpleNamespace(input_tokens=1, output_tokens=1))
    client = lambda: SimpleNamespace(responses=SimpleNamespace(parse=lambda **kwargs: response))
    report = run_single_agent_gemini([], {"pricing_findings": [], "policy_findings": []}, client)
    assert report["token_usage"]["total_tokens"] == 2
