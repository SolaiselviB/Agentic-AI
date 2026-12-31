from pathlib import Path
import re
from datetime import date
from .schemas import PolicyFinding


class PolicyAuditor:
    system_prompt = "You are a policy auditor. Apply dated Meridian policies and cite the applicable document."
    tools = ("search_policies", "read_order_batch")

    def __init__(self, policy_dir: Path): self.policy_dir = Path(policy_dir)

    def effective_documents(self, as_of: date | None = None):
        as_of = as_of or date.today(); documents = []
        for path in self.policy_dir.glob("*.md"):
            text = path.read_text(encoding="utf-8")
            match = re.search(r"Effective\s+date:\s*\**\s*(\d{4}-\d{2}-\d{2})", text, re.IGNORECASE)
            if not match:
                continue
            try:
                effective = date.fromisoformat(match.group(1))
            except ValueError:
                # Ignore malformed metadata. Do not silently choose an
                # undated policy as the effective document.
                continue
            if effective <= as_of:
                documents.append((effective, path.name, text))
        return sorted(documents, key=lambda item: (item[0], item[1]), reverse=True)

    def latest_returns_policy(self, as_of: date | None = None):
        candidates = [item for item in self.effective_documents(as_of) if "return" in item[1].lower()]
        return candidates[0] if candidates else None

    def policy_versions(self, topic: str | None = None):
        """Return dated versions, optionally restricted to one policy topic."""
        docs = self.effective_documents(date.max)
        if topic:
            key = topic.lower()
            docs = [item for item in docs if key in item[1].lower() or key in item[2].split("\n", 1)[0].lower()]
        return docs

    def applicable_policy(self, as_of: date, topic: str = "returns"):
        """Select the latest applicable version within a policy topic.

        Returns is the backward-compatible default because the original API
        was introduced for returns-policy version selection. Callers auditing
        another topic must provide its explicit topic/category.
        """
        docs = self.effective_documents(as_of)
        if topic:
            key = topic.lower()
            docs = [item for item in docs if key in item[1].lower() or key in item[2].split("\n", 1)[0].lower()]
        return docs[0] if docs else None

    def audit(self, batch_id: str, orders: list[dict]) -> dict:
        findings = []
        # Deterministic baseline checks. Model/RAG judgement can be injected by
        # the orchestrator without changing this worker contract.
        for order in orders:
            status = str(order.get("status", "")).lower()
            if status == "cancelled":
                raw_date = order.get("order_date") or order.get("date") or order.get("created_at")
                try:
                    as_of = date.fromisoformat(str(raw_date)[:10]) if raw_date else date.today()
                except ValueError:
                    as_of = date.today()
                applicable = self.effective_documents(as_of)
                if not applicable:
                    continue
                effective, policy_name, policy_text = applicable[0]
                # A cancelled status alone is not a policy violation. Only
                # report it when the effective policy actually defines a
                # cancellation rule; the current order-change policy does not.
                if "cancel" not in policy_text.lower():
                    continue
                findings.append(PolicyFinding(order["order_id"], policy_name, "Cancellation requires policy review", f"orders.db:{order['order_id']}; policy:{policy_name}; effective:{applicable[0][0].isoformat()}").to_dict())
        return {"agent": "policy-auditor", "batch_id": batch_id, "findings": findings}
