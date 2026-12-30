from pathlib import Path
from unittest.mock import Mock, patch
import subprocess
import pytest

from desk.harness.sandbox import Sandbox, SandboxExecutionError, SandboxUnavailable


def test_sandbox_builds_isolated_docker_command(tmp_path: Path):
    with patch("desk.harness.sandbox.subprocess.run") as run:
        run.side_effect = [Mock(returncode=0, stdout="ok", stderr=""), Mock(returncode=0, stdout="", stderr="")]
        sandbox = Sandbox(tmp_path, docker_command=("docker",))
        assert sandbox.run(["python", "-c", "print('ok')"]) == "ok"
        command = run.call_args_list[0].args[0]
        assert command[command.index("--network") + 1] == "none"
        assert "--read-only" in command and command[command.index("--cap-drop") + 1] == "ALL"
        assert "no-new-privileges:true" in command
        assert str(tmp_path.resolve()) in command[command.index("--mount") + 1]
        assert "--cpus" in command and "--memory" in command and "--pids-limit" in command


def test_sandbox_never_falls_back_when_docker_is_unavailable(tmp_path: Path):
    with patch("desk.harness.sandbox.shutil.which", return_value=None):
        with pytest.raises(SandboxUnavailable):
            Sandbox(tmp_path)


def test_sandbox_timeout_cleans_up_container(tmp_path: Path):
    with patch("desk.harness.sandbox.subprocess.run") as run:
        run.side_effect = [subprocess.TimeoutExpired("docker", 1), Mock(returncode=0, stdout="", stderr="")]
        sandbox = Sandbox(tmp_path, docker_command=("docker",), timeout_seconds=1)
        with pytest.raises(TimeoutError):
            sandbox.run(["python", "-c", "import time; time.sleep(10)"])
        assert any("rm" in call.args[0] and "-f" in call.args[0] for call in run.call_args_list)


def test_sandbox_reports_container_failure(tmp_path: Path):
    with patch("desk.harness.sandbox.subprocess.run") as run:
        run.side_effect = [Mock(returncode=1, stdout="", stderr="blocked"), Mock(returncode=0, stdout="", stderr="")]
        sandbox = Sandbox(tmp_path, docker_command=("docker",))
        with pytest.raises(SandboxExecutionError, match="blocked"):
            sandbox.run(["python", "-c", "raise SystemExit(1)"])


def test_wsl_execution_preserves_argument_boundaries(tmp_path: Path):
    with patch("desk.harness.sandbox.subprocess.run") as run:
        run.side_effect = [
            Mock(returncode=0, stdout="/mnt/c/work space\n", stderr=""),
            Mock(returncode=0, stdout="ok", stderr=""),
            Mock(returncode=0, stdout="", stderr=""),
        ]
        sandbox = Sandbox(tmp_path, docker_command=("wsl", "docker"))
        value = sandbox.run(["python", "-c", "print('a b (c)')", "argument with spaces"])
        assert value == "ok"
        docker_call = run.call_args_list[1].args[0]
        assert docker_call[:2] == ["wsl", "docker"]
        assert docker_call[-4:] == ["python", "-c", "print('a b (c)')", "argument with spaces"]
        assert "bash" not in docker_call and "-c" in docker_call
