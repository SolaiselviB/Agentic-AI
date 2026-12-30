"""Validate that a draft contains a non-empty order reference."""

import re
import sys


def main() -> int:
    text = sys.stdin.read()
    return 0 if re.search(r"\bMS-\d{4,}\b", text) else 1


if __name__ == "__main__":
    raise SystemExit(main())
