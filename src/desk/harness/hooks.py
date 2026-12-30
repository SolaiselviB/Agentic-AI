"""Lifecycle hooks for the harness."""

from collections.abc import Callable
from typing import Any


class Hooks:
    def __init__(self):
        self.pre_tool: list[Callable[[str, dict[str, Any]], tuple[str, dict[str, Any]] | None]] = []
        self.post_tool: list[Callable[[str, dict[str, Any], Any], Any]] = []
        self.on_stop: list[Callable[[str, Any], Any]] = []

    def before_tool(self, tool: str, arguments: dict[str, Any]):
        current = (tool, arguments)
        for callback in self.pre_tool:
            result = callback(*current)
            if result is not None:
                current = result
        return current

    def after_tool(self, tool: str, arguments: dict[str, Any], result: Any):
        for callback in self.post_tool:
            result = callback(tool, arguments, result)
        return result

    def stopped(self, reason: str, state: Any):
        for callback in self.on_stop:
            callback(reason, state)
