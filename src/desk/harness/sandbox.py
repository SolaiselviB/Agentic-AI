"""Fail-closed sandbox adapter.

Challenge 10 requires a genuine container or microVM. This module refuses to
pretend that a subprocess is isolated. A backend can be added when one is
available on the host.
"""

from dataclasses import dataclass
from pathlib import Path


class SandboxUnavailable(RuntimeError):
    pass


@dataclass
class Sandbox:
    workdir: Path
    network: bool = False

    def run(self, command: list[str]) -> str:
        raise SandboxUnavailable(
            "No genuine container or microVM backend is available. "
            "Refusing to execute code outside an isolated sandbox."
        )
