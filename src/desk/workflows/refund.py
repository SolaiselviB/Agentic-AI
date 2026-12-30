"""Deterministic, durable refund workflow with asynchronous approval."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
import hashlib
import json
import sqlite3
import time
import uuid
from typing import Any, Callable


class WorkflowStatus(str, Enum):
    RUNNING = "running"
    WAITING_APPROVAL = "waiting_approval"
    COMPLETED = "completed"
    REJECTED = "rejected"
    FAILED = "failed"


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def default_classify(request: str) -> dict[str, Any]:
    return {"intent": "refund", "order_id": _find_order_id(request), "reason": request}


def _find_order_id(request: str) -> str | None:
    import re
    match = re.search(r"\bMS-\d+\b", request, re.I)
    return match.group(0).upper() if match else None


@dataclass
class RefundWorkflow:
    root: Path
    approval_threshold: float = 5000.0
    classify: Callable[[str], dict[str, Any]] = default_classify
    fetch_order: Callable[[str], dict[str, Any]] | None = None
    fraud_check: Callable[[dict[str, Any]], dict[str, Any]] | None = None
    policy_check: Callable[[dict[str, Any]], dict[str, Any]] | None = None
    draft_notification: Callable[[dict[str, Any], int], str] | None = None
    refund_effect: Callable[[dict[str, Any]], Any] | None = None
    notify_effect: Callable[[dict[str, Any], str], Any] | None = None
    max_retries: int = 3

    def __post_init__(self):
        self.root = Path(self.root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.db = self.root / "workflows.sqlite3"
        self._init_db()
        self.fetch_order = self.fetch_order or (lambda order_id: {"order_id": order_id, "total": 0, "customer": "Unknown"})
        self.fraud_check = self.fraud_check or (lambda order: {"passed": True})
        self.policy_check = self.policy_check or (lambda order: {"eligible": True, "amount": order.get("total", 0)})
        self.draft_notification = self.draft_notification or (lambda result, round_no: f"Refund update for {result['order']['order_id']}")
        self.refund_effect = self.refund_effect or (lambda result: {"mock_refund": True})
        self.notify_effect = self.notify_effect or (lambda result, draft: {"mock_notification": True, "draft": draft})

    def _connect(self):
        conn = sqlite3.connect(self.db)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        with self._connect() as conn:
            conn.executescript("""
            CREATE TABLE IF NOT EXISTS workflow_runs (
                run_id TEXT PRIMARY KEY, request TEXT NOT NULL, status TEXT NOT NULL,
                state_json TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS workflow_events (
                event_id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL,
                step TEXT NOT NULL, status TEXT NOT NULL, detail_json TEXT,
                timestamp TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS effects (
                idempotency_key TEXT PRIMARY KEY, kind TEXT NOT NULL,
                result_json TEXT NOT NULL, created_at TEXT NOT NULL
            );
            """)

    def _save(self, run_id: str, request: str, status: WorkflowStatus, state: dict[str, Any]):
        timestamp = now()
        with self._connect() as conn:
            conn.execute("""INSERT INTO workflow_runs(run_id,request,status,state_json,created_at,updated_at)
                VALUES(?,?,?,?,?,?) ON CONFLICT(run_id) DO UPDATE SET status=excluded.status,
                state_json=excluded.state_json,updated_at=excluded.updated_at""",
                (run_id, request, status.value, json.dumps(state), timestamp, timestamp))

    def _event(self, run_id: str, step: str, status: str, detail: Any = None):
        with self._connect() as conn:
            conn.execute("INSERT INTO workflow_events(run_id,step,status,detail_json,timestamp) VALUES(?,?,?,?,?)",
                         (run_id, step, status, json.dumps(detail or {}, default=str), now()))

    def start(self, request: str, run_id: str | None = None) -> dict[str, Any]:
        run_id = run_id or uuid.uuid4().hex
        state = {"run_id": run_id, "request": request, "step_order": [], "approval": None}
        self._save(run_id, request, WorkflowStatus.RUNNING, state)
        self._event(run_id, "created", "completed")
        return self.run(run_id)

    def run(self, run_id: str) -> dict[str, Any]:
        row = self._get(run_id)
        state = json.loads(row["state_json"])
        if row["status"] in {WorkflowStatus.WAITING_APPROVAL.value, WorkflowStatus.COMPLETED.value, WorkflowStatus.REJECTED.value}:
            return state
        request = row["request"]
        self._step(run_id, state, "classify", lambda: {"classification": self.classify(request)})
        order_id = state["classification"].get("order_id")
        if not order_id:
            return self._finish(run_id, request, state, WorkflowStatus.REJECTED, "missing_order_id")
        self._step(run_id, state, "fetch_order", lambda: {"order": self.fetch_order(order_id)})
        with ThreadPoolExecutor(max_workers=2) as pool:
            fraud_future = pool.submit(self._retry, self.fraud_check, state["order"])
            policy_future = pool.submit(self._retry, self.policy_check, state["order"])
            checks = {"fraud": fraud_future.result(), "policy": policy_future.result()}
        state["checks"] = checks
        self._event(run_id, "parallel_checks", "completed", checks)
        state["step_order"].append("parallel_checks")
        if not checks["fraud"].get("passed", False) or not checks["policy"].get("eligible", False):
            return self._finish(run_id, request, state, WorkflowStatus.REJECTED, "fraud_or_policy_rejection")
        amount = float(checks["policy"].get("amount", state["order"].get("total", 0)))
        state["amount"] = amount
        self._event(run_id, "calculate_refund", "completed", {"amount": amount})
        state["step_order"].append("calculate_refund")
        if amount > self.approval_threshold and not state.get("approval"):
            state["approval"] = {"status": "pending", "requested_amount": amount}
            self._save(run_id, request, WorkflowStatus.WAITING_APPROVAL, state)
            self._event(run_id, "approval", "waiting", state["approval"])
            return state
        return self._complete_effects(run_id, request, state)

    def approve(self, run_id: str, decision: str, amount: float | None = None) -> dict[str, Any]:
        row = self._get(run_id)
        state = json.loads(row["state_json"])
        if row["status"] != WorkflowStatus.WAITING_APPROVAL.value:
            return state
        if decision not in {"approve", "reject", "edit-amount"}:
            raise ValueError("decision must be approve, reject or edit-amount")
        if decision == "edit-amount":
            if amount is None or amount < 0 or amount > state["amount"]:
                raise ValueError("edited amount must be non-negative and no greater than requested amount")
            state["amount"] = float(amount)
        state["approval"] = {"status": decision, "amount": state["amount"]}
        self._event(run_id, "approval", decision, state["approval"])
        if decision == "reject":
            return self._finish(run_id, row["request"], state, WorkflowStatus.REJECTED, "human_rejected")
        self._save(run_id, row["request"], WorkflowStatus.RUNNING, state)
        return self._complete_effects(run_id, row["request"], state)

    def timeline(self, run_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT step,status,detail_json,timestamp FROM workflow_events WHERE run_id=? ORDER BY event_id", (run_id,)).fetchall()
        return [{"step": r[0], "status": r[1], "detail": json.loads(r[2] or "{}"), "timestamp": r[3]} for r in rows]

    def _complete_effects(self, run_id, request, state):
        refund_key = f"refund:{run_id}"
        refund = self._effect(refund_key, "refund", lambda: self.refund_effect(state))
        state["refund"] = refund
        self._event(run_id, "execute_refund", "completed", refund)
        draft = self.draft_notification(state, 1)
        critique = self.draft_notification(state, 2)
        state["notification_draft"] = critique or draft
        notify_key = f"notify:{run_id}"
        state["notification"] = self._effect(notify_key, "notification", lambda: self.notify_effect(state, state["notification_draft"]))
        self._event(run_id, "notify_customer", "completed", state["notification"])
        return self._finish(run_id, request, state, WorkflowStatus.COMPLETED, "completed")

    def _effect(self, key, kind, operation):
        with self._connect() as conn:
            row = conn.execute("SELECT result_json FROM effects WHERE idempotency_key=?", (key,)).fetchone()
            if row:
                return json.loads(row[0])
            result = operation()
            conn.execute("INSERT INTO effects VALUES(?,?,?,?)", (key, kind, json.dumps(result, default=str), now()))
            return result

    def _retry(self, operation, value):
        last = None
        for attempt in range(self.max_retries):
            try:
                return operation(value)
            except Exception as exc:
                last = exc
                if attempt + 1 < self.max_retries:
                    time.sleep(2 ** attempt * 0.01)
        raise last

    def _step(self, run_id, state, name, operation):
        state.update(operation())
        state["step_order"].append(name)
        self._event(run_id, name, "completed")
        self._save(run_id, state["request"], WorkflowStatus.RUNNING, state)

    def _finish(self, run_id, request, state, status, reason):
        state["status"] = status.value
        state["reason"] = reason
        self._save(run_id, request, status, state)
        self._event(run_id, "finish", status.value, {"reason": reason})
        return state

    def _get(self, run_id):
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM workflow_runs WHERE run_id=?", (run_id,)).fetchone()
        if not row:
            raise KeyError(f"Unknown workflow run: {run_id}")
        return row
