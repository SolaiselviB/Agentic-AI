
from desk.llm import count_tokens, compact_context


def test_60_step_context_compaction():
    original_goal = (
        "Analyze customer C001 and preserve the original instruction "
        "to report its preferred carrier."
    )

    completed_actions = []
    attempted_actions = []
    tool_results = []

    token_usage = []

    for step in range(1, 61):
        action = f"simulated_action_{step}"

        attempted_actions.append(action)
        completed_actions.append(action)

        tool_results.append(
            f"Result from simulated step {step}"
        )

        if step % 10 == 0:
            compacted = compact_context(
                original_goal,
                completed_actions,
                attempted_actions,
                tool_results,
            )
            
            
            # Original instruction must survive compaction.
            assert original_goal in compacted

            # Completed actions must be preserved.
            assert action in compacted

            assert "'simulated_action_1'" not in compacted
            assert "earlier actions completed" in compacted
            
            # Only the latest three results should remain.
            token_usage.append(count_tokens(compacted))

            # Start the next simulated phase with recent results.
            tool_results = tool_results[-3:]

        

    
    print("\n===== 60-STEP TEST =====")
    print("Total measurements:", len(token_usage))
    print("Tokens at step 10:", token_usage[0])
    print("Tokens at step 20:", token_usage[1])
    print("Tokens at step 30:", token_usage[2])
    print("Tokens at step 40:", token_usage[3])
    print("Tokens at step 50:", token_usage[4])
    print("Tokens at step 60:", token_usage[5])
    print("========================")

    assert len(token_usage) == 6
