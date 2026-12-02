
import json
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]

RESULTS_FILE = PROJECT_ROOT / "outputs" / "results.jsonl"
LABELS_FILE = PROJECT_ROOT / "outputs" / "gold_labels.jsonl"

if LABELS_FILE.exists():
    raise FileExistsError(
        "gold_labels.jsonl already exists. "
        "Do not overwrite your manual labels."
    )

records = []

with RESULTS_FILE.open(encoding="utf-8") as file:
    for line in file:
        records.append(json.loads(line))

# Select the first 15 emails in filename order.
records.sort(key=lambda record: record["source_file"])

template = []

for record in records[:15]:

    template.append({
        "source_file": record["source_file"],
        "email_text": record["email_text"],
        "expected": {
            "customer": None,
            "intent": None,
            "additional_intents": [],
            "line_items": [],
            "requested_date": None,
            "urgency": None
        }
    })

with LABELS_FILE.open("w", encoding="utf-8") as file:
    for item in template:
        file.write(json.dumps(item, ensure_ascii=False) + "\n")

print(f"Created manual labelling template: {LABELS_FILE}")
print(f"Emails selected: {len(template)}")
