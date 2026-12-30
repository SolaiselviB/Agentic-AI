import json
from pathlib import Path
from unittest.mock import patch

import pytest

from desk.harness import HarnessRunner, PermissionMode
from desk.harness.permissions import PermissionDecision, default_policy
from desk.harness.sandbox import Sandbox, SandboxUnavailable
from desk.harness.skills import discover_skills
from desk.harness.instructions import load_project_instructions


def test_argument_sensitive_policy_denies_large_refund():
    policy = default_policy(PermissionMode.AUTO)
    assert policy.decide("process_refund", {"amount": 10001}) == PermissionDecision.DENY


def test_runner_audits_and_resumes(tmp_path: Path):
    runner = HarnessRunner(tmp_path / "runs", PermissionMode.AUTO)
    state = runner.start("test goal")
    runner.set_executor(lambda name, args: {"ok": True, "name": name})
    assert runner.execute("get_order", {"order_id": "MS-1"})["ok"]
    runner.stop("interrupted")
    resumed = HarnessRunner(tmp_path / "runs", PermissionMode.AUTO).resume(state.run_id)
    assert resumed.step == 1
    events = (tmp_path / "runs" / state.run_id / "events.jsonl").read_text().splitlines()
    assert any(json.loads(line)["event"] == "tool_finished" for line in events)


def test_skills_are_discovered_from_skill_files():
    skills = discover_skills(Path("skills"))
    assert {skill.name for skill in skills} >= {"delay-apology", "monthly-order-report"}


def test_project_instructions_are_loaded():
    assert "approval" in load_project_instructions().lower()


def test_sandbox_fails_closed_without_backend(tmp_path: Path):
    with pytest.raises(SandboxUnavailable):
        with patch("desk.harness.sandbox.shutil.which", return_value=None):
            Sandbox(tmp_path)
