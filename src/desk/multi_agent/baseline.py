import time
from .pricing_auditor import PricingAuditor
from .policy_auditor import PolicyAuditor
from .verifier import Verifier
from .summariser import Summariser
from .artifacts import ArtifactStore


def run_single_agent(orders, catalog_path, policy_dir, artifact_root=None):
    started=time.perf_counter(); pricing=PricingAuditor(catalog_path); policy=PolicyAuditor(policy_dir)
    p=pricing.audit("single", orders)["findings"]; q=policy.audit("single", orders)["findings"]
    verified = Verifier(catalog_path).verify(p, q)
    summary = Summariser().summarize(p + q, orders)
    if artifact_root:
        store = ArtifactStore(artifact_root)
        store.write("single-pricing", "run", {"findings": p})
        store.write("single-policy", "run", {"findings": q})
        store.write("single-verifier", "run", {"findings": verified})
        store.write("single-summariser", "run", summary)
    return {"pricing_findings":p,"policy_findings":q,"verified":verified,"summary":summary,
            "wall_clock_seconds":time.perf_counter()-started,"provider_calls":0,
            "partial":False,"token_usage":{"measured":False,"input_tokens":None,"output_tokens":None,"total_tokens":None}}
