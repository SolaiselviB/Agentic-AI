"""Summarize newline-delimited JSON order rows supplied on stdin."""

import json
import sys


def main() -> int:
    rows = [json.loads(line) for line in sys.stdin if line.strip()]
    print(json.dumps({"rows": len(rows)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
