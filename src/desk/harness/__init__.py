"""Challenge 10 runtime harness.

The harness is additive. Existing Desk commands and the Challenge 1-9 agent
remain unchanged.
"""

from .permissions import PermissionPolicy, PermissionMode, PermissionDecision
from .runner import HarnessRunner

__all__ = ["HarnessRunner", "PermissionPolicy", "PermissionMode", "PermissionDecision"]
