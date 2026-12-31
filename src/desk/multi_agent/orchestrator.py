from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
import time
import uuid
import threading
from threading import Lock
from .artifacts import ArtifactStore
from .pricing_auditor import PricingAuditor
from .policy_auditor import PolicyAuditor
from .summariser import Summariser
from .verifier import Verifier
from .a2a import call_pricing_agent
from .gemini_agents import PricingGeminiAgent, PolicyGeminiAgent, SummariserGeminiAgent, VerifierGeminiAgent
from .a2a import serve


@dataclass
class AuditOrchestrator:
    catalog_path: Path
    policy_dir: Path
    artifact_root: Path
    batch_size: int = 50
    concurrency: int = 4
    retries: int = 2

    def __post_init__(self):
        self.store=ArtifactStore(self.artifact_root); self.pricing=PricingAuditor(self.catalog_path); self.policy=PolicyAuditor(self.policy_dir); self.summariser=Summariser(); self.verifier=Verifier(self.catalog_path)

    @staticmethod
    def _valid_summary(summary, findings, orders):
        """Reject structurally valid but semantically incomplete summaries."""
        expected = {f.get("order_id") for f in findings}
        owners = {o["order_id"]: o.get("customer", "Unknown") for o in orders}
        grouped = {entry.get("customer"): entry.get("findings", []) for entry in summary}
        if not expected:
            return True
        represented = {f.get("order_id") for values in grouped.values() for f in values if isinstance(f, dict)}
        if represented != expected:
            return False
        for customer, values in grouped.items():
            for finding in values:
                if owners.get(finding.get("order_id"), "Unknown") != customer:
                    return False
        return True

    @staticmethod
    def _summary_validation_reason(summary, findings, orders):
        expected = {f.get("order_id") for f in findings}
        owners = {o["order_id"]: o.get("customer", "Unknown") for o in orders}
        represented = {f.get("order_id") for e in summary for f in e.get("findings", []) if isinstance(f, dict)}
        if represented != expected:
            return f"summary finding IDs differ (missing={sorted(expected-represented)}, unexpected={sorted(represented-expected)})"
        for entry in summary:
            for finding in entry.get("findings", []):
                if owners.get(finding.get("order_id"), "Unknown") != entry.get("customer"):
                    return f"finding {finding.get('order_id')} assigned to {entry.get('customer')!r}, expected {owners.get(finding.get('order_id'), 'Unknown')!r}"
        return "unknown semantic validation failure"

    def plan(self, orders):
        return [(f"batch-{i//self.batch_size+1:03d}", orders[i:i+self.batch_size]) for i in range(0,len(orders),self.batch_size)]

    def run(self, orders, pricing_url=None, timing=None):
        started=time.perf_counter(); batches=self.plan(orders); results=[]; failures=[]; timing=timing if timing is not None else {}; timing.setdefault("a2a_seconds", 0.0); timing_lock=Lock()
        def worker(kind, batch_id, batch):
            def invoke():
                if kind == "pricing" and pricing_url:
                    a2a_started=time.perf_counter()
                    try: return call_pricing_agent(pricing_url, batch_id, batch)
                    finally:
                        with timing_lock: timing["a2a_seconds"] += time.perf_counter()-a2a_started
                return self.pricing.audit(batch_id,batch) if kind=="pricing" else self.policy.audit(batch_id,batch)
            fn = invoke
            for attempt in range(self.retries+1):
                try: return fn()
                except Exception as exc:
                    if attempt==self.retries: raise exc
                    time.sleep(0.01*(2**attempt))
        with ThreadPoolExecutor(max_workers=self.concurrency) as pool:
            futures={pool.submit(worker,k,bid,b): (k,bid) for bid,b in batches for k in ("pricing","policy")}
            for future in as_completed(futures):
                kind,bid=futures[future]
                try:
                    result=future.result(); self.store.write(kind,bid,result); results.append(result)
                except Exception as exc: failures.append({"agent":kind,"batch_id":bid,"error":str(exc)})
        pricing=[f for r in results if r["agent"]=="pricing-auditor" for f in r["findings"]]; policy=[f for r in results if r["agent"]=="policy-auditor" for f in r["findings"]]
        verify_started = time.perf_counter()
        verified=self.verifier.verify(pricing,policy)
        timing["deterministic_verifier_seconds"] = time.perf_counter() - verify_started
        summary_started = time.perf_counter()
        summary=self.summariser.summarize(pricing+policy,orders)
        timing["deterministic_summary_seconds"] = time.perf_counter() - summary_started
        return {"run_id":uuid.uuid4().hex,"pricing_findings":pricing,"policy_findings":policy,"verified":verified,"summary":summary,"failures":failures,"wall_clock_seconds":time.perf_counter()-started,"timings":timing,"model":None,"provider_calls":0,"token_usage":{"measured":False,"input_tokens":None,"output_tokens":None,"total_tokens":None}}

    def run_gemini(self, orders, agents=None):
        """Run isolated Gemini judgements over compact deterministic evidence.

        Source-derived findings remain authoritative. Gemini results are
        returned as advisory specialist outputs and are never used to replace
        deterministic pricing or policy decisions.
        """
        agents = agents or {"pricing": PricingGeminiAgent(), "policy": PolicyGeminiAgent(), "summariser": SummariserGeminiAgent(), "verifier": VerifierGeminiAgent()}
        a2a_server = serve(self.pricing, port=0); threading.Thread(target=a2a_server.serve_forever, daemon=True).start()
        deterministic_started = time.perf_counter()
        try:
            deterministic = self.run(orders, pricing_url=f"http://127.0.0.1:{a2a_server.server_address[1]}")
        finally:
            a2a_server.shutdown(); a2a_server.server_close()
        deterministic["timings"]["deterministic_validation_seconds"] = deterministic["wall_clock_seconds"]
        specialist_started = time.perf_counter()
        # Only send source rows relevant to deterministic findings. This keeps
        # each isolated context bounded while deterministic validation remains
        # authoritative for the complete dataset.
        mismatch_ids = {f["order_id"] for f in deterministic["pricing_findings"]}
        compact_orders = [{"order_id": o["order_id"], "customer": o.get("customer"),
                           "items": o.get("items", [])} for o in orders if o["order_id"] in mismatch_ids]
        mismatch_skus = {f["sku"].upper() for f in deterministic["pricing_findings"]}
        catalog = [{"sku": sku, "unit_price": row.get("unit_price")} for sku, row in self.pricing.catalog.items() if sku in mismatch_skus]
        compact = {"orders": compact_orders, "catalog": catalog, "findings": deterministic["pricing_findings"]}
        outputs = {}
        # Policy context must not depend on already-reported violations. A
        # clean deterministic result can still require model review. Include
        # policy-relevant order cases (currently cancelled orders) directly.
        policy_ids = {f.get("order_id") for f in deterministic["policy_findings"]}
        policy_ids.update(o["order_id"] for o in orders
                          if str(o.get("status", "")).lower() == "cancelled")
        policy_orders = [{"order_id": o["order_id"], "customer": o.get("customer"),
                          "status": o.get("status")} for o in orders if o["order_id"] in policy_ids]
        referenced_policy_names = {str(f.get("policy", "")) for f in deterministic["policy_findings"]}
        policy_text = []
        for path in sorted(self.policy_dir.glob("*.md")):
            if referenced_policy_names and path.name not in referenced_policy_names:
                continue
            policy_text.append({"document": path.name, "text": path.read_text(encoding="utf-8")})
        specialist_inputs = {
            "pricing": compact,
            "policy": {"orders": policy_orders, "findings": deterministic["policy_findings"], "policies": policy_text},
        }
        # Do not let the auditor's advisory status influence verification.
        # The verifier must recompute status from source evidence.
        verifier_findings = [{k: v for k, v in finding.items() if k != "verified"}
                             for finding in deterministic["pricing_findings"][:10]]
        specialist_inputs["verifier"] = {"findings": verifier_findings, "catalog": catalog, "orders": compact_orders}
        with ThreadPoolExecutor(max_workers=3) as pool:
            pending = {name: pool.submit(agents[name].run, payload) for name, payload in specialist_inputs.items()}
            artifact_refs = {}
            for name, future in pending.items():
                outputs[name] = future.result()
                path = self.store.write("gemini-" + name, "run", outputs[name])
                artifact_refs[name] = str(path)
        customer_by_order = {o["order_id"]: o.get("customer", "Unknown") for o in orders}
        summary_findings = []
        for finding in deterministic["pricing_findings"] + deterministic["policy_findings"]:
            summary_findings.append({**finding, "customer": customer_by_order.get(finding.get("order_id"), "Unknown")})
        outputs["summariser"] = agents["summariser"].run({
            "pricing": {"findings": [f for f in summary_findings if f.get("sku")]},
            "policy": {"findings": [f for f in summary_findings if not f.get("sku")]},
            "verification": {"findings": outputs["verifier"].get("findings", [])},
            "deterministic_counts": {"pricing": len(deterministic["pricing_findings"]),
                                     "policy": len(deterministic["policy_findings"])},
            "customers": sorted({o.get("customer", "Unknown") for o in orders}),
            "artifact_refs": artifact_refs,
        })
        self.store.write("gemini-summariser", "run", outputs["summariser"])
        summary_valid = self._valid_summary(outputs["summariser"].get("summary", []), summary_findings, orders)
        if outputs["summariser"].get("partial") or not summary_valid:
            # Deterministic, source-derived fallback; never label this as
            # Gemini-generated output.
            customers = self.summariser.summarize(
                deterministic["pricing_findings"] + deterministic["policy_findings"], orders
            ).get("customers", {})
            fallback_reason = outputs["summariser"].get("error")
            if not fallback_reason:
                fallback_reason = "Gemini summary failed semantic validation: " + self._summary_validation_reason(outputs["summariser"].get("summary", []), summary_findings, orders)
            outputs["summariser"] = {
                "summary": [{"customer": customer, "findings": findings} for customer, findings in customers.items()],
                "partial": True,
                "fallback": "deterministic",
                "error": fallback_reason,
                "usage": outputs["summariser"].get("usage", {}),
            }
        else:
            outputs["summariser"]["source"] = "gemini"
        usage = {name: agent.usage.__dict__ | {"total_tokens": agent.usage.total_tokens} for name, agent in agents.items()}
        measured_agents = [item for item in usage.values() if item["available"]]
        measured = bool(measured_agents)
        deterministic["timings"]["gemini_specialist_seconds"] = time.perf_counter()-specialist_started
        deterministic["timings"]["total_seconds"] = deterministic["timings"]["deterministic_validation_seconds"] + deterministic["timings"]["gemini_specialist_seconds"]
        total_input = sum(item["input_tokens"] for item in measured_agents) if measured else None
        total_output = sum(item["output_tokens"] for item in measured_agents) if measured else None
        deterministic.update({"model": next(iter(agents.values())).model, "provider_calls": sum(item["calls"] for item in usage.values()), "timings": {**deterministic["timings"], "gemini_specialist_seconds": time.perf_counter()-specialist_started}})
        deterministic["timings"]["total_seconds"] = deterministic["timings"]["deterministic_validation_seconds"] + deterministic["timings"]["gemini_specialist_seconds"]
        outputs["verifier"]["verification_source"] = "gemini" if not outputs["verifier"].get("partial") else "unavailable"
        return {**deterministic, "gemini_specialists": outputs, "gemini_verifier_status": "partial" if outputs["verifier"].get("partial") else "completed", "partial": any(v.get("partial") for v in outputs.values()), "token_usage": {"measured": measured, "input_tokens": total_input, "output_tokens": total_output, "provider_calls": sum(item["calls"] for item in usage.values()), "agents": usage, "unavailable_agents": [name for name, item in usage.items() if not item["available"]], "total_tokens": (total_input + total_output) if measured else None}}
