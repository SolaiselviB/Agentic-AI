
import json
from types import SimpleNamespace

import pytest
from desk import llm


@pytest.mark.asyncio
async def test_agent_completes_60_steps_and_preserves_goal(monkeypatch):
    original_goal = (
        "Complete 60 simulated checks and report that all checks "
        "were completed successfully."
    )

    fake_tool = SimpleNamespace(
        name="mock_step",
        description="A harmless simulated test step.",
    )

    async def fake_discover_all_tools():
        return [fake_tool], {}

    def fake_select_tools(question, tools, max_tools=8):
        return tools

    def fake_convert_tools(tools):
        return [{
            "type": "function",
            "name": "mock_step",
            "description": "A harmless simulated test step.",
            "parameters": {
                "type": "object",
                "properties": {
                    "step": {"type": "integer"},
                },
                "required": ["step"],
                "additionalProperties": False,
            },
        }]

    async def fake_call_mcp_tool(name, arguments):
        return {
            "ok": True,
            "step": arguments["step"],
            "message": f"Simulated step {arguments['step']} completed.",
        }

    monkeypatch.setattr(
        llm, "discover_all_tools", fake_discover_all_tools
    )
    monkeypatch.setattr(
        llm, "select_relevant_tools", fake_select_tools
    )
    monkeypatch.setattr(
        llm, "convert_to_openai_tools", fake_convert_tools
    )
    monkeypatch.setattr(
        llm, "call_mcp_tool", fake_call_mcp_tool
    )
    monkeypatch.setattr(
        llm, "update_scratchpad", lambda content: None
    )
    monkeypatch.setattr(
        llm, "print_context_budget", lambda *args: None
    )

    # Force compaction so the real compaction branch is exercised.
    monkeypatch.setattr(llm, "COMPACTION_THRESHOLD", 1500)

    compacted_inputs = []
    compacted_token_counts = []
    real_compact_context = llm.compact_context

    def tracked_compaction(*args, **kwargs):
        result = real_compact_context(*args, **kwargs)
        compacted_inputs.append(result)
        compacted_token_counts.append(llm.count_tokens(result))
        return result

    monkeypatch.setattr(
        llm, "compact_context", tracked_compaction
    )

    class FakeResponses:
        def __init__(self):
            self.generated_steps = 0
            self.request_count = 0

        def create(self, **kwargs):
            self.request_count += 1

            usage = SimpleNamespace(
                input_tokens=100,
                output_tokens=10,
                input_tokens_details=SimpleNamespace(
                    cached_tokens=0
                ),
            )

            if self.generated_steps < 60:
                self.generated_steps += 1

                call = SimpleNamespace(
                    type="function_call",
                    name="mock_step",
                    arguments=json.dumps({
                        "step": self.generated_steps
                    }),
                    call_id=f"call-{self.generated_steps}",
                )

                return SimpleNamespace(
                    id=f"response-{self.request_count}",
                    output=[call],
                    output_text="",
                    usage=usage,
                )

            return SimpleNamespace(
                id=f"response-{self.request_count}",
                output=[],
                output_text="All 60 simulated checks completed.",
                usage=usage,
            )

    fake_responses = FakeResponses()
    fake_client = SimpleNamespace(responses=fake_responses)

    monkeypatch.setattr(llm, "get_client", lambda: fake_client)

    result = await llm.run_agent_async(
        question=original_goal,
        max_steps=80,
        max_tokens=50000,
        timeout_seconds=120,
    )

    assert result == "All 60 simulated checks completed."
    assert fake_responses.generated_steps == 60

    # The original goal must survive every compaction.
    assert 2 <= len(compacted_inputs) <= 3
    assert max(compacted_token_counts) < 1500
    assert all(
        original_goal in compacted
        for compacted in compacted_inputs
    )

    # The loop must have executed 60 steps plus a final response.
    assert fake_responses.request_count == 61

    print("\n===== 60-STEP AGENT EVALUATION =====")
    print("Simulated tool steps:", fake_responses.generated_steps)
    print("Compaction operations:", len(compacted_inputs))
    print("Original goal preserved: YES")
    print("Final response received: YES")
    print("Compacted summary token counts:", compacted_token_counts)
    print("Maximum compacted summary tokens:", max(compacted_token_counts))
    print("===================================")
