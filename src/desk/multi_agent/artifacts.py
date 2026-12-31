import json
from pathlib import Path
from typing import Any


class ArtifactStore:
    def __init__(self, root: Path):
        self.root = Path(root); self.root.mkdir(parents=True, exist_ok=True)

    def write(self, agent: str, batch_id: str, payload: Any) -> Path:
        path = self.root / f"{agent}_{batch_id}.json"
        path.write_text(json.dumps(payload, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
        return path

    def read(self, agent: str, batch_id: str) -> Any:
        path = self.root / f"{agent}_{batch_id}.json"
        if not path.exists():
            raise FileNotFoundError(f"artifact not found: {agent}/{batch_id}")
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError(f"invalid artifact JSON: {agent}/{batch_id}") from exc
