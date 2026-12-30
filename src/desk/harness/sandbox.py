"""Docker-backed, fail-closed code execution for Challenge 10."""

from dataclasses import dataclass
from pathlib import Path
import shutil
import subprocess
import uuid


class SandboxUnavailable(RuntimeError):
    pass


class SandboxExecutionError(RuntimeError):
    pass


@dataclass
class Sandbox:
    workdir: Path
    image: str = "python:3.12-slim"
    network: bool = False
    timeout_seconds: int = 30
    cpus: str = "1.0"
    memory: str = "256m"
    pids_limit: int = 128
    docker_command: tuple[str, ...] | None = None

    def __post_init__(self):
        self.workdir = self.workdir.resolve()
        if not self.workdir.is_dir():
            raise ValueError("Sandbox working directory must already exist")
        if self.network:
            raise ValueError("Network access is disabled for Challenge 10 sandbox execution")
        self._docker = self.docker_command or self._detect_docker()
        self._mount_source = self._convert_mount_path(self.workdir)

    def _convert_mount_path(self, path: Path) -> str:
        """Return a path understood by the Docker daemon's environment."""
        if self._docker[:1] != ("wsl",):
            return str(path)
        try:
            result = subprocess.run(
                ["wsl", "wslpath", "-a", "-u", str(path)],
                capture_output=True, text=True, timeout=10, check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise SandboxUnavailable("Could not convert the Windows workspace path for WSL") from exc
        if result.returncode != 0 or not result.stdout.strip():
            raise SandboxUnavailable("Could not convert the Windows workspace path for WSL")
        return result.stdout.strip()

    @staticmethod
    def _detect_docker() -> tuple[str, ...]:
        command = ("docker",) if shutil.which("docker") else (("wsl", "docker") if shutil.which("wsl") else None)
        if command is None:
            raise SandboxUnavailable("Docker CLI is unavailable")
        try:
            result = subprocess.run([*command, "info", "--format", "{{.ServerVersion}}"], capture_output=True, text=True, timeout=10, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise SandboxUnavailable("Docker Engine could not be reached") from exc
        if result.returncode != 0 or not result.stdout.strip():
            raise SandboxUnavailable("Docker Engine could not be reached")
        return command

    def _docker_base(self, container_name: str) -> list[str]:
        return [*self._docker, "run", "--name", container_name, "--rm", "--network", "none", "--read-only", "--tmpfs", "/tmp:rw,noexec,nosuid,size=64m", "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true", "--cpus", self.cpus, "--memory", self.memory, "--pids-limit", str(self.pids_limit), "--mount", f"type=bind,src={self._mount_source},dst=/workspace", "--workdir", "/workspace", self.image]

    def run(self, command: list[str]) -> str:
        if not command or any(not isinstance(part, str) or not part for part in command):
            raise ValueError("Sandbox command must be a non-empty argument list")
        container_name = f"desk-sandbox-{uuid.uuid4().hex}"
        try:
            result = subprocess.run(self._docker_base(container_name) + command, capture_output=True, text=True, timeout=self.timeout_seconds, check=False)
        except subprocess.TimeoutExpired as exc:
            raise TimeoutError(f"Sandbox exceeded {self.timeout_seconds}s timeout") from exc
        except OSError as exc:
            raise SandboxUnavailable("Docker execution could not be started") from exc
        finally:
            self._cleanup(container_name)
        if result.returncode != 0:
            raise SandboxExecutionError(result.stderr.strip() or "Sandbox command failed")
        return result.stdout

    def _cleanup(self, container_name: str) -> None:
        try:
            subprocess.run([*self._docker, "rm", "-f", container_name], capture_output=True, text=True, timeout=10, check=False)
        except (OSError, subprocess.TimeoutExpired):
            pass
