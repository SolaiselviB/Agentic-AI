from types import SimpleNamespace
from desk.multi_agent.gemini_agents import PricingGeminiAgent, PolicyGeminiAgent, VerifierGeminiAgent, SummariserGeminiAgent, SpecialistResult


def test_specialist_isolated_prompt_and_usage():
    parsed = SpecialistResult(findings=[{"order_id": "MS-1"}])
    response = SimpleNamespace(output_parsed=parsed, usage=SimpleNamespace(input_tokens=4, output_tokens=6))
    client = lambda: SimpleNamespace(responses=SimpleNamespace(parse=lambda **kwargs: response))
    # The budget includes the serialized input and output; use a realistic
    # small-test budget so the mocked request reaches the provider.
    agent = PricingGeminiAgent(client_factory=client, max_tokens=1000)
    result = agent.run({"batch_id": "b", "evidence": [{"order_id": "MS-1"}]})
    assert result["findings"] == [{
        "finding_type": "finding",
        "order_id": "MS-1",
        "evidence": "",
    }]
    assert result["usage"]["input_tokens"] == 4
    assert agent.system_prompt != ""


def test_specialist_call_budget_returns_partial():
    client = lambda: (_ for _ in ()).throw(AssertionError("Gemini must not be called"))
    agent = PricingGeminiAgent(client_factory=client, max_calls=0)
    result = agent.run({"batch_id": "b"})
    assert result["partial"] is True and "budget" in result["error"]


def test_specialist_default_budgets():
    assert (PricingGeminiAgent().max_calls, PricingGeminiAgent().max_tokens) == (1, 12000)
    assert (PolicyGeminiAgent().max_calls, PolicyGeminiAgent().max_tokens) == (1, 12000)
    assert (VerifierGeminiAgent().max_calls, VerifierGeminiAgent().max_tokens) == (1, 8000)
    assert (SummariserGeminiAgent().max_calls, SummariserGeminiAgent().max_tokens) == (1, 8000)


def test_specialist_custom_budgets_are_accepted():
    agent = PricingGeminiAgent(max_calls=3, max_tokens=99)
    assert agent.max_calls == 3
    assert agent.max_tokens == 99
