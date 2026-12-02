
import json
from pathlib import Path

SESSION_DIR = Path("sessions")


def save_session(name, messages):

    SESSION_DIR.mkdir(exist_ok=True)

    file_path = SESSION_DIR / f"{name}.json"

    with file_path.open("w", encoding="utf-8") as file:
        json.dump(
            {"name": name, "messages": messages},
            file,
            indent=4
        )

    print(f"Session '{name}' saved successfully.")


def load_session(name):

    file_path = SESSION_DIR / f"{name}.json"

    if not file_path.exists():
        raise FileNotFoundError(
            f"Session '{name}' does not exist."
        )

    with file_path.open("r", encoding="utf-8") as file:
        data = json.load(file)

    print(f"Session '{name}' loaded successfully.")

    return data["messages"]
