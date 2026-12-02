
from types import SimpleNamespace

import desk.llm as llm


def test_retries_temporary_network_failure(monkeypatch):

    calls = []
    waits = []

    # Simulate an OpenAI network exception
    class SimulatedNetworkError(Exception):
        pass

    class FakeResponses:

        def create(self, **kwargs):

            calls.append(1)

            if len(calls) < 3:
                raise SimulatedNetworkError(
                    "Simulated network failure"
                )

            return SimpleNamespace(
                output_text="Hello from Desk",
                usage=SimpleNamespace(
                    input_tokens=10,
                    output_tokens=20
                )
            )

    class FakeClient:

        def __init__(self):
            self.responses = FakeResponses()

    # Replace the real client with our fake client
    monkeypatch.setattr(
        llm,
        "get_client",
        lambda: FakeClient()
    )

    # Make the retry handler catch our simulated exception
    monkeypatch.setattr(
        llm,
        "APIConnectionError",
        SimulatedNetworkError
    )

    # Avoid actual waiting during the test
    monkeypatch.setattr(
        llm.time,
        "sleep",
        lambda seconds: waits.append(seconds)
    )

    result = llm.ask_model("Hello")

    assert len(calls) == 3
    assert waits == [1, 2]

    assert result["answer"] == "Hello from Desk"
    assert result["input_tokens"] == 10
    assert result["output_tokens"] == 20
