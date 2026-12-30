from pathlib import Path
from threading import Lock
import time

from desk.workflows.refund import RefundWorkflow, WorkflowStatus


def make_workflow(tmp_path, total=1000, **kwargs):
    return RefundWorkflow(tmp_path, fetch_order=lambda oid: {"order_id": oid, "total": total, "customer": "Acme"}, **kwargs)


def test_auto_approved_refund_and_exactly_once(tmp_path):
    calls = []
    workflow = make_workflow(tmp_path, refund_effect=lambda state: calls.append("refund") or {"ok": True})
    state = workflow.start("Refund order MS-10001")
    assert state["reason"] == "completed"
    workflow.run(state["run_id"])
    assert calls == ["refund"]


def test_human_approval_rejection_and_edit_amount(tmp_path):
    workflow = make_workflow(tmp_path, total=6000)
    state = workflow.start("Refund order MS-10002")
    assert state["approval"]["status"] == "pending"
    rejected = workflow.approve(state["run_id"], "reject")
    assert rejected["reason"] == "human_rejected"

    workflow = make_workflow(tmp_path / "edit", total=6000)
    state = workflow.start("Refund order MS-10003")
    completed = workflow.approve(state["run_id"], "edit-amount", 4000)
    assert completed["reason"] == "completed"
    assert completed["amount"] == 4000


def test_fraud_or_policy_rejection(tmp_path):
    effects = []
    workflow = make_workflow(
        tmp_path,
        fraud_check=lambda order: {"passed": False},
        refund_effect=lambda state: effects.append("refund"),
        notify_effect=lambda state, draft: effects.append("notify"),
    )
    state = workflow.start("Refund order MS-10004")
    assert state["reason"] == "fraud_or_policy_rejection"
    assert state["status"] == WorkflowStatus.REJECTED.value
    assert effects == []
    policy_effects = []
    workflow = make_workflow(
        tmp_path / "policy",
        policy_check=lambda order: {"eligible": False},
        refund_effect=lambda state: policy_effects.append("refund"),
        notify_effect=lambda state, draft: policy_effects.append("notify"),
    )
    rejected = workflow.start("Refund order MS-10005")
    assert rejected["status"] == WorkflowStatus.REJECTED.value
    assert rejected["reason"] == "fraud_or_policy_rejection"
    assert rejected["checks"]["policy"]["eligible"] is False
    assert policy_effects == []


def test_parallel_checks_execute_concurrently(tmp_path):
    active = 0
    maximum = 0
    lock = Lock()

    def check(order):
        nonlocal active, maximum
        with lock:
            active += 1
            maximum = max(maximum, active)
        time.sleep(0.03)
        with lock:
            active -= 1
        return {"passed": True, "eligible": True, "amount": 1}

    workflow = make_workflow(tmp_path, fraud_check=check, policy_check=check)
    workflow.start("Refund order MS-10006")
    assert maximum == 2


def test_resume_waiting_approval_and_duplicate_approval(tmp_path):
    calls = []
    workflow = make_workflow(tmp_path, total=6000, refund_effect=lambda state: calls.append(1) or {"ok": True})
    state = workflow.start("Refund order MS-10007")
    restarted = RefundWorkflow(tmp_path, fetch_order=workflow.fetch_order, refund_effect=workflow.refund_effect)
    done = restarted.approve(state["run_id"], "approve")
    restarted.approve(state["run_id"], "approve")
    assert done["reason"] == "completed"
    assert calls == [1]


def test_retry_and_two_round_optimizer(tmp_path):
    attempts = []

    def flaky(order):
        attempts.append(1)
        if len(attempts) < 3:
            raise RuntimeError("temporary")
        return {"passed": True}

    rounds = []
    workflow = make_workflow(tmp_path, fraud_check=flaky, draft_notification=lambda state, n: rounds.append(n) or f"draft-{n}")
    state = workflow.start("Refund order MS-10008")
    assert state["reason"] == "completed"
    assert len(attempts) == 3
    assert rounds == [1, 2]


def test_deterministic_step_order_and_timeline(tmp_path):
    first_workflow = make_workflow(tmp_path / "a")
    second_workflow = make_workflow(tmp_path / "b")
    first = first_workflow.start("Refund order MS-10009")
    second = second_workflow.start("Refund order MS-10009")
    assert first["step_order"] == second["step_order"]
    assert any(item["step"] == "finish" for item in first_workflow.timeline(first["run_id"]))
    workflow = make_workflow(tmp_path / "c")
    state = workflow.start("Refund order MS-10010")
    assert any(item["step"] == "finish" for item in workflow.timeline(state["run_id"]))
