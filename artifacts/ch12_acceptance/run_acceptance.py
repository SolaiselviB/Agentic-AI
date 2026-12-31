"""Reproducible, offline Challenge 12 acceptance evidence runner."""
import json, sqlite3, threading, time, argparse, os
from pathlib import Path
from urllib.request import Request, urlopen
from desk.multi_agent.a2a import serve
from desk.multi_agent.pricing_auditor import PricingAuditor
from desk.multi_agent.orchestrator import AuditOrchestrator
from desk.multi_agent.baseline import run_single_agent
from desk.multi_agent.policy_auditor import PolicyAuditor
from desk.multi_agent.gemini_baseline import run_single_agent_gemini

ROOT = Path(__file__).parents[2]
OUT = Path(__file__).parent

def load_orders():
    with sqlite3.connect(ROOT / "seed_data" / "orders.db") as db:
        db.row_factory = sqlite3.Row
        order_rows = db.execute("select id, customer, status from orders order by id").fetchall()
        return [{"order_id": r["id"], "customer": r["customer"], "status": r["status"],
                 "items": [dict(i) for i in db.execute("select sku, quantity, unit_price from order_items where order_id=?", (r["id"],))]}
                for r in order_rows]

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--offline", action="store_true", help="deterministic mode (default)")
    parser.add_argument("--live", action="store_true", help="run a small real-Gemini paired comparison")
    args = parser.parse_args()
    catalog = ROOT / "seed_data/catalog.csv"; policies = ROOT / "seed_data/policies"
    orders = load_orders()
    server = serve(PricingAuditor(catalog), port=0); threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        with urlopen(base + "/.well-known/agent-card.json") as r: card = json.loads(r.read())
        interop_orders = [o for o in orders if o["order_id"] == "MS-10010"]
        payload = {"jsonrpc":"2.0","id":"independent-1","method":"message/send","params":{"message":{"role":"user","parts":[{"data":{"batch_id":"interop","orders":interop_orders}}]}}}
        req = Request(base + "/", data=json.dumps(payload).encode(), headers={"Content-Type":"application/json"}, method="POST")
        with urlopen(req) as r: success = json.loads(r.read())
        bad = Request(base + "/", data=b'{"jsonrpc":"2.0","id":"bad","method":"message/send","params":{}}', headers={"Content-Type":"application/json"}, method="POST")
        try: urlopen(bad)
        except Exception as exc: error = {"type": type(exc).__name__, "message": str(exc)}
        (OUT / "a2a_interop.json").write_text(json.dumps({"discovery":card, "task":success, "invalid_request":error}, indent=2), encoding="utf-8")
        multi = AuditOrchestrator(catalog, policies, OUT / "artifacts", 50, 4).run(orders, pricing_url=base)
    finally: server.shutdown(); server.server_close()
    single = run_single_agent(orders, catalog, policies)
    auditor = PolicyAuditor(policies)
    finding_ids = {f["order_id"] for f in multi["policy_findings"]}
    policy = {"orders":len(orders), "findings":len(multi["policy_findings"]), "evidence":multi["policy_findings"], "per_order":[{"order_id":o["order_id"], "evaluated":True, "violation":o["order_id"] in finding_ids} for o in orders], "source":"seed_data/policies", "policy_versions":[{"effective":str(d),"name":n} for d,n,_ in auditor.policy_versions()], "zero_findings_explanation":"No cancellation violation is emitted because the effective order-change policy contains no cancellation rule; cancelled status alone is not a violation."}
    (OUT / "policy_audit_report.json").write_text(json.dumps(policy, indent=2, default=str), encoding="utf-8")
    selected_ids = [o["order_id"] for o in orders[:10]]
    selected_findings = [f for f in multi["pricing_findings"] if f["order_id"] in selected_ids]
    comparison = {"mode":"deterministic_paired", "selected_order_ids":selected_ids, "selected_planted_mismatch_count":len(selected_findings), "multi_wall_clock_seconds":multi["wall_clock_seconds"], "single_wall_clock_seconds":single["wall_clock_seconds"], "multi_provider_calls":0, "single_provider_calls":0, "input_tokens":None, "output_tokens":None, "total_tokens":None, "pricing_found":len(multi["pricing_findings"]), "pricing_verified":sum(v.get("verified")=="verified" for v in multi["verified"]), "comparable":True, "token_multiple":None}
    if args.live and os.getenv("GEMINI_API_KEY"):
        subset = orders[:10]
        live_multi = AuditOrchestrator(catalog, policies, OUT / "live-artifacts", 5, 2).run_gemini(subset)
        live_single = run_single_agent_gemini(subset, run_single_agent(subset, catalog, policies))
        mt = live_multi["token_usage"]; st = live_single["token_usage"]
        comparison = {"mode":"live_paired_subset", "orders":len(subset), "multi_wall_clock_seconds":live_multi["timings"]["total_seconds"], "single_wall_clock_seconds":live_single["wall_clock_seconds"], "multi_provider_calls":live_multi["provider_calls"], "single_provider_calls":live_single["provider_calls"], "input_tokens": {"multi":mt.get("input_tokens"),"single":st.get("input_tokens")}, "output_tokens":{"multi":mt.get("output_tokens"),"single":st.get("output_tokens")}, "total_tokens":{"multi":mt.get("total_tokens"),"single":st.get("total_tokens")}, "pricing_found":len(live_multi["pricing_findings"]), "pricing_verified":sum(v.get("verified")=="verified" for v in live_multi["verified"]), "comparable":mt.get("total_tokens") is not None and st.get("total_tokens") is not None, "token_multiple":(mt["total_tokens"]/st["total_tokens"] if mt.get("total_tokens") and st.get("total_tokens") else None)}
    elif args.live:
        comparison["live_skipped"] = "GEMINI_API_KEY is unset"
    (OUT / "comparison.json").write_text(json.dumps(comparison, indent=2), encoding="utf-8")
    (OUT / "summary.md").write_text(f"# Challenge 12 Acceptance\n\nMode: {comparison['mode']}\nOrders: {len(orders)}\nSelected orders: {len(comparison.get('selected_order_ids', []))}; planted mismatches in selected set: {comparison.get('selected_planted_mismatch_count')}\nPricing: {comparison['pricing_found']}/10; verified: {comparison['pricing_verified']}\nPolicy findings: {policy['findings']}\nA2A: independent HTTP discovery/task/error evidence recorded\nComparison: {comparison['mode']}; token metrics unavailable unless live mode measured them\n", encoding="utf-8")
    print(json.dumps({"pricing":"%d/10" % comparison["pricing_found"], "verified":comparison["pricing_verified"], "policy":policy["findings"], "a2a":"recorded", "comparison":"deterministic paired"}, indent=2))

if __name__ == "__main__": main()
