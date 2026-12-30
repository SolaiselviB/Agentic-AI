"""Policy decisions for tool execution."""

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable


class PermissionMode(str, Enum):
    READ_ONLY = "read-only"
    ASK_ON_WRITE = "ask-on-write"
    AUTO = "auto"


class PermissionDecision(str, Enum):
    ALLOW = "allow"
    ASK = "ask"
    DENY = "deny"


Rule = Callable[[str, dict[str, Any]], PermissionDecision | str | None]


@dataclass
class PermissionPolicy:
    """A small, explicit policy engine with argument-sensitive rules."""

    mode: PermissionMode = PermissionMode.ASK_ON_WRITE
    read_tools: set[str] = field(default_factory=set)
    write_tools: set[str] = field(default_factory=set)
    denied_tools: set[str] = field(default_factory=set)
    rules: list[Rule] = field(default_factory=list)

    def decide(self, tool: str, arguments: dict[str, Any]) -> PermissionDecision:
        if tool in self.denied_tools:
            return PermissionDecision.DENY
        for rule in self.rules:
            result = rule(tool, arguments)
            if result is not None:
                return PermissionDecision(result)
        if self.mode == PermissionMode.READ_ONLY and tool not in self.read_tools:
            return PermissionDecision.DENY
        if self.mode == PermissionMode.AUTO:
            return PermissionDecision.ALLOW if tool in self.read_tools | self.write_tools else PermissionDecision.DENY
        if tool in self.read_tools:
            return PermissionDecision.ALLOW
        if tool in self.write_tools:
            return PermissionDecision.ASK if self.mode == PermissionMode.ASK_ON_WRITE else PermissionDecision.ALLOW
        return PermissionDecision.DENY


def default_policy(mode: PermissionMode = PermissionMode.ASK_ON_WRITE) -> PermissionPolicy:
    reads = {
        "get_order", "search_orders", "search_catalog", "check_stock",
        "check_stock_bulk", "search_policies", "search_customers",
        "read_customer_memory", "customer_orders", "read_tool_result",
        "search_tool_result", "inventory_check_stock", "inventory_check_stock_bulk",
    }
    writes = {"draft_email", "write_customer_memory", "update_customer_memory"}

    def sensitive_refund(tool: str, args: dict[str, Any]):
        if tool in {"refund", "process_refund"} and float(args.get("amount", 0) or 0) > 10000:
            return PermissionDecision.DENY
        return None

    return PermissionPolicy(mode=mode, read_tools=reads, write_tools=writes, rules=[sensitive_refund])
