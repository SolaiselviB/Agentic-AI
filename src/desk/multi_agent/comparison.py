def compare_reports(multi: dict, single: dict) -> dict:
    multi_time = multi.get("timings", {}).get("total_seconds", multi.get("wall_clock_seconds"))
    single_time = single.get("wall_clock_seconds", single.get("timings", {}).get("total_seconds"))
    multi_tokens = multi.get("token_usage", {}).get("total_tokens")
    single_tokens = single.get("token_usage", {}).get("total_tokens")
    equivalent_outputs = all(key in multi and key in single for key in ("pricing_findings", "policy_findings", "verified", "summary"))
    comparable = equivalent_outputs and not (multi.get("partial") or single.get("partial") or multi.get("failures"))
    return {
        "multi_wall_clock_seconds": multi_time,
        "single_wall_clock_seconds": single_time,
        "multi_vs_single_wall_clock_ratio": (multi_time / single_time) if multi_time is not None and single_time else None,
        "multi_vs_single_token_multiple": (multi_tokens / single_tokens) if multi_tokens is not None and single_tokens else None,
        "pricing_mismatches_found": len(multi.get("pricing_findings", [])),
        "multi_failures": multi.get("failures", []),
        "single_partial": single.get("gemini", {}).get("partial", False),
        "single_failure": single.get("gemini", {}).get("error"),
        "multi_policy_findings": len(multi.get("policy_findings", [])),
        "single_policy_findings": len(single.get("deterministic", {}).get("policy_findings", [])),
        "multi_provider_calls": multi.get("provider_calls"),
        "single_provider_calls": single.get("provider_calls"),
        "comparable": comparable,
        "comparison_limitation": (None if multi_tokens is not None and single_tokens is not None else "token usage unavailable for deterministic runs"),
    }
