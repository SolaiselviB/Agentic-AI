"""Harness-controlled tool execution and resumable runs."""

import json
import uuid
from pathlib import Path
from typing import Any, Callable

from .audit import AuditLog
from .hooks import Hooks
from .permissions import PermissionDecision, PermissionMode, PermissionPolicy, default_policy
from .state import RunState
from .instructions import load_project_instructions


class HarnessRunner:
    def __init__(self, root: Path = Path("runs"), mode: PermissionMode = PermissionMode.ASK_ON_WRITE,
                 approve: Callable[[str, dict[str, Any]], bool] | None = None):
        self.root = root
        self.mode = mode
        self.approve = approve or (lambda tool, args: False)
        self.policy: PermissionPolicy = default_policy(mode)
        self.hooks = Hooks()
        self.state: RunState | None = None
        self.audit: AuditLog | None = None
        self._tool_executor: Callable[[str, dict[str, Any]], Any] | None = None
        self._verifier: Callable[[RunState], tuple[bool, str]] | None = None
        self.project_instructions = load_project_instructions()
        self.hooks.post_tool.append(self._audit_post)
        self.hooks.on_stop.append(self._audit_stop)

    def start(self, goal: str, run_id: str | None = None) -> RunState:
        run_id = run_id or uuid.uuid4().hex
        self.state = RunState(run_id=run_id, goal=goal, status="running")
        directory = self.root / run_id
        self.audit = AuditLog(directory / "events.jsonl")
        self.state.save(directory / "state.json")
        self.audit.append("run_started", run_id=run_id, goal=goal)
        self.audit.append("project_instructions_loaded", run_id=run_id,
                          characters=len(self.project_instructions))
        return self.state

    def resume(self, run_id: str) -> RunState:
        directory = self.root / run_id
        self.state = RunState.load(directory / "state.json")
        self.audit = AuditLog(directory / "events.jsonl")
        self.state.status = "running"
        self.audit.append("run_resumed", run_id=run_id, step=self.state.step)
        self.state.save(directory / "state.json")
        return self.state

    def set_executor(self, executor: Callable[[str, dict[str, Any]], Any]) -> None:
        self._tool_executor = executor

    def set_verifier(self, verifier: Callable[[RunState], tuple[bool, str]]) -> None:
        """Register the check that must pass before a completed run is reported."""
        self._verifier = verifier

    def execute(self, tool: str, arguments: dict[str, Any]) -> Any:
        if self.state is None or self.audit is None or self._tool_executor is None:
            raise RuntimeError("Harness run and tool executor must be initialized")
        tool, arguments = self.hooks.before_tool(tool, arguments)
        decision = self.policy.decide(tool, arguments)
        self.audit.append("permission_checked", run_id=self.state.run_id, step=self.state.step + 1,
                          tool=tool, arguments=arguments, decision=decision.value)
        if decision == PermissionDecision.DENY:
            self._record(tool, arguments, "denied", {"error": "permission denied"})
            raise PermissionError(f"Tool denied by policy: {tool}")
        if decision == PermissionDecision.ASK and not self.approve(tool, arguments):
            self._record(tool, arguments, "rejected", {"error": "approval rejected"})
            raise PermissionError(f"Approval rejected for tool: {tool}")
        self.state.step += 1
        self.audit.append("tool_started", run_id=self.state.run_id, step=self.state.step,
                          tool=tool, arguments=arguments)
        try:
            result = self._tool_executor(tool, arguments)
            result = self.hooks.after_tool(tool, arguments, result)
            self._record(tool, arguments, "completed", result)
            return result
        except Exception as exc:
            self._record(tool, arguments, "failed", {"error": str(exc)})
            raise

    def stop(self, reason: str = "completed") -> None:
        if not self.state or not self.audit:
            return
        if reason == "completed" and self._verifier is not None:
            ok, message = self.verify_before_finish(self._verifier)
            if not ok:
                reason = "verification_failed"
                self.audit.append("completion_blocked", run_id=self.state.run_id, message=message)
        self.state.status = reason
        self.hooks.stopped(reason, self.state)
        self.audit.append("run_stopped", run_id=self.state.run_id, reason=reason, step=self.state.step)
        self.state.save(self.root / self.state.run_id / "state.json")

    def verify_before_finish(self, validator: Callable[[RunState], tuple[bool, str]]) -> tuple[bool, str]:
        if not self.state or not self.audit:
            return False, "No active run"
        ok, message = validator(self.state)
        self.audit.append("self_verification", run_id=self.state.run_id, ok=ok, message=message)
        return ok, message

    def _record(self, tool: str, arguments: dict[str, Any], status: str, result: Any):
        assert self.state and self.audit
        action = {"step": self.state.step, "tool": tool, "arguments": arguments, "status": status}
        self.state.actions.append(action)
        self.state.findings.append({"step": self.state.step, "tool": tool, "result": result})
        self.audit.append("tool_finished", run_id=self.state.run_id, **action, result=result)
        self.state.save(self.root / self.state.run_id / "state.json")

    def _audit_post(self, tool: str, arguments: dict[str, Any], result: Any):
        return result

    def _audit_stop(self, reason: str, state: RunState):
        if self.audit:
            self.audit.append("on_stop_hook", run_id=state.run_id, reason=reason)
