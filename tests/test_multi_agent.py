import json
import threading
from urllib.request import Request, urlopen
from http.client import HTTPConnection
from pathlib import Path
from http.server import HTTPServer

from desk.multi_agent.a2a import AGENT_CARD, serve, call_pricing_agent
from desk.multi_agent.artifacts import ArtifactStore
from desk.multi_agent.orchestrator import AuditOrchestrator
from desk.multi_agent.pricing_auditor import PricingAuditor
from desk.multi_agent.summariser import Summariser
from desk.multi_agent.verifier import Verifier
from desk.multi_agent.policy_auditor import PolicyAuditor
from datetime import date


def paths():
    root=Path(__file__).parents[1]/"seed_data"
    return root/"catalog.csv", root/"policies"


def orders():
    return [{"order_id":"MS-10010","customer":"Acme","status":"open","items":[{"sku":"MS-SEN-0950","unit_price":637.68}]}]


def test_pricing_finds_seed_mismatch():
    catalog,_=paths(); result=PricingAuditor(catalog).audit("b",orders())
    assert len(result["findings"]) == 1
    assert result["findings"][0]["difference"] == -36.0


def test_a2a_card_and_http_request():
    catalog,_=paths(); server=serve(PricingAuditor(catalog), port=0); port=server.server_address[1]
    thread=threading.Thread(target=server.serve_forever,daemon=True); thread.start()
    try:
        assert AGENT_CARD["name"] == "desk-pricing-auditor"
        result=call_pricing_agent(f"http://127.0.0.1:{port}","b",orders())
        assert result["findings"][0]["order_id"] == "MS-10010"
    finally: server.shutdown(); server.server_close()


def test_a2a_json_rpc_interoperability_shape():
    catalog,_=paths(); server=serve(PricingAuditor(catalog), port=0); port=server.server_address[1]
    thread=threading.Thread(target=server.serve_forever,daemon=True); thread.start()
    try:
        request = Request(f"http://127.0.0.1:{port}/", data=json.dumps({"jsonrpc":"2.0","id":"interop-1","method":"message/send","params":{"message":{"role":"user","parts":[{"data":{"batch_id":"b","orders":orders()}}]}}}).encode(), headers={"Content-Type":"application/json"}, method="POST")
        with urlopen(request) as response: envelope=json.loads(response.read())
        assert envelope["jsonrpc"] == "2.0" and envelope["id"] == "interop-1"
        assert envelope["result"]["status"]["state"] == "completed"
    finally: server.shutdown(); server.server_close()


def test_artifact_store_and_summary(tmp_path):
    store=ArtifactStore(tmp_path); path=store.write("pricing","b",{"findings":[]}); assert path.exists(); assert store.read("pricing","b")=={"findings":[]}
    summary=Summariser().summarize([{"order_id":"MS-1","evidence":"x"}], [{"order_id":"MS-1","customer":"Acme"}])
    assert summary["customers"]["Acme"][0]["evidence"] == "x"


def test_verifier_marks_missing_evidence_uncertain():
    assert Verifier().verify([{"order_id":"MS-1"}],[],1)[0]["verified"] == "uncertain"


def test_verifier_catches_incorrect_pricing_finding():
    catalog,_=paths()
    finding={"order_id":"MS-10010","sku":"MS-SEN-0950","expected_price":1.0,"actual_price":637.68,"difference":636.68,"evidence":"fake"}
    assert Verifier(catalog).verify([finding],[],1)[0]["verified"] == "incorrect"


def test_policy_latest_effective_returns_document():
    _,policy_dir=paths()
    latest=PolicyAuditor(policy_dir).latest_returns_policy(date(2026, 12, 30))
    assert latest[1] == "02-returns-rma-policy-revised.md"
    old=PolicyAuditor(policy_dir).latest_returns_policy(date(2025, 12, 31))
    assert old[1] == "01-returns-policy.md"
    boundary=PolicyAuditor(policy_dir).latest_returns_policy(date(2026, 3, 1))
    assert boundary[1] == "02-returns-rma-policy-revised.md"
    before=PolicyAuditor(policy_dir).latest_returns_policy(date(2026, 2, 28))
    assert before[1] == "01-returns-policy.md"
    auditor = PolicyAuditor(policy_dir)
    assert auditor.applicable_policy(date(2025, 1, 1))[1] == "01-returns-policy.md"
    assert auditor.applicable_policy(date(2026, 3, 1))[1] == "02-returns-rma-policy-revised.md"
    assert len(auditor.policy_versions()) == 12
    assert auditor.applicable_policy(date(2025, 1, 1), topic="shipping") is None
    assert auditor.applicable_policy(date(2025, 4, 1), topic="shipping")[1] == "05-shipping-international.md"
    assert all("returns" in name for _, name, _ in auditor.policy_versions("returns"))


def test_orchestrator_detects_all_ten_seed_mismatches(tmp_path):
    import sqlite3
    catalog,policies=paths(); db=sqlite3.connect(Path(__file__).parents[1]/"seed_data/orders.db"); db.row_factory=sqlite3.Row
    data=[]
    for order in db.execute("select id,customer,status from orders order by id"):
        items=[dict(i) for i in db.execute("select sku,unit_price,quantity from order_items where order_id=?",(order["id"],))]
        data.append({"order_id":order["id"],"customer":order["customer"],"status":order["status"],"items":items})
    report=AuditOrchestrator(catalog,policies,tmp_path,batch_size=50,concurrency=4).run(data)
    assert len(report["pricing_findings"]) == 10
    assert not report["failures"]


def test_summary_semantic_validation_rejects_omitted_and_wrong_customer():
    orders = [{"order_id": "MS-1", "customer": "Acme"}]
    findings = [{"order_id": "MS-1", "sku": "SKU-1"}]
    assert not AuditOrchestrator._valid_summary([{"customer": "Acme", "findings": []}], findings, orders)
    assert not AuditOrchestrator._valid_summary([{"customer": "Other", "findings": findings}], findings, orders)
    assert AuditOrchestrator._valid_summary([{"customer": "Acme", "findings": findings}], findings, orders)
    assert AuditOrchestrator._valid_summary([], [], orders)


def test_summary_semantic_validation_accepts_normalized_gemini_findings():
    orders = [{"order_id": "MS-1", "customer": "Acme"}, {"order_id": "MS-2", "customer": "Beta"}]
    findings = [{"order_id": "MS-1", "sku": "SKU-1", "difference": 2.0}, {"order_id": "MS-2", "sku": "SKU-2", "difference": -1.0}]
    response = [{"customer": "Acme", "findings": [{"order_id": "MS-1", "sku": "SKU-1", "difference": 2}]},
                {"customer": "Beta", "findings": [{"order_id": "MS-2", "sku": "SKU-2", "difference": -1}]}]
    assert AuditOrchestrator._valid_summary(response, findings, orders)


def test_acceptance_order_loader_covers_all_seed_orders():
    import importlib.util
    path = Path(__file__).parents[1] / "artifacts/ch12_acceptance/run_acceptance.py"
    spec = importlib.util.spec_from_file_location("ch12_acceptance_runner", path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    loaded = module.load_orders()
    assert len(loaded) == 500
    assert len({o["order_id"] for o in loaded}) == 500


def test_single_agent_baseline_includes_verification_and_summary(tmp_path):
    from desk.multi_agent.baseline import run_single_agent
    catalog, policy_dir = paths()
    report = run_single_agent(orders(), catalog, policy_dir, tmp_path)
    assert {"pricing_findings", "policy_findings", "verified", "summary"}.issubset(report)
    assert report["provider_calls"] == 0
    assert (tmp_path / "single-verifier_run.json").exists()


def test_artifact_store_missing_and_invalid_references(tmp_path):
    store = ArtifactStore(tmp_path)
    import pytest
    with pytest.raises(FileNotFoundError):
        store.read("missing", "run")
    (tmp_path / "bad_run.json").write_text("not-json", encoding="utf-8")
    with pytest.raises(ValueError):
        store.read("bad", "run")
