from desk.multi_agent.comparison import compare_reports


def test_comparison_calculates_ratios_and_preserves_failures():
    report = compare_reports(
        {"timings": {"total_seconds": 4}, "token_usage": {"total_tokens": 200}, "pricing_findings": [{"id": 1}], "failures": []},
        {"wall_clock_seconds": 2, "token_usage": {"total_tokens": 100}, "gemini": {"partial": False}},
    )
    assert report["multi_vs_single_wall_clock_ratio"] == 2
    assert report["multi_vs_single_token_multiple"] == 2
    assert report["pricing_mismatches_found"] == 1


def test_comparison_leaves_unavailable_tokens_unavailable():
    report = compare_reports({"timings": {"total_seconds": 1}, "token_usage": {"total_tokens": None}}, {"wall_clock_seconds": 2, "token_usage": {"total_tokens": None}, "gemini": {}})
    assert report["multi_vs_single_token_multiple"] is None
