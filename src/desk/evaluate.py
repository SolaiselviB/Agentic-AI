import json
import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]

GOLD_FILE = PROJECT_ROOT / "outputs" / "gold_labels.jsonl"
RESULTS_FILE = PROJECT_ROOT / "outputs" / "results.jsonl"


def read_jsonl(file_path):
    records = []

    with file_path.open("r", encoding="utf-8") as file:
        for line in file:
            if line.strip():
                records.append(json.loads(line))

    return records


def normalize(value):
    """Normalize text for fair comparison."""
    if isinstance(value, str):
        return re.sub(r"\s+", " ", value.strip()).casefold()

    if isinstance(value, list):
        return [normalize(item) for item in value]

    return value


def get_line_item_values(items, field):
    """Collect one field from every line item."""
    return [item.get(field) for item in items]



def inspect_customer_mismatches():
    gold_records = read_jsonl(GOLD_FILE)
    result_records = read_jsonl(RESULTS_FILE)

    results_by_file = {
        record["source_file"]: record["extraction"]
        for record in result_records
    }

    print("\n===== CUSTOMER MISMATCHES =====")

    for record in gold_records:
        filename = record["source_file"]
        expected = record["expected"]["customer"]
        predicted = results_by_file.get(filename, {}).get("customer")

        if normalize(expected) != normalize(predicted):
            print(f"\nEmail: {filename}")
            print(f"Expected: {expected}")
            print(f"GPT predicted: {predicted}")
            
            
            
def evaluate():
    gold_records = read_jsonl(GOLD_FILE)
    result_records = read_jsonl(RESULTS_FILE)

    # Match GPT results to human labels using the email filename.
    results_by_file = {
        record["source_file"]: record["extraction"]
        for record in result_records
    }

    fields = [
        "customer",
        "intent",
        "additional_intents",
        "requested_date",
        "urgency",
        "line_items.sku",
        "line_items.description",
        "line_items.quantity",
        "line_items.unit",
    ]

    correct = {field: 0 for field in fields}
    total = {field: 0 for field in fields}

    for gold_record in gold_records:
        filename = gold_record["source_file"]
        expected = gold_record["expected"]
        predicted = results_by_file.get(filename, {})

        for field in fields:
            if field.startswith("line_items."):
                item_field = field.split(".", 1)[1]

                expected_value = get_line_item_values(
                    expected.get("line_items", []), item_field
                )
                predicted_value = get_line_item_values(
                    predicted.get("line_items", []), item_field
                )
            else:
                expected_value = expected.get(field)
                predicted_value = predicted.get(field)

                if field == "additional_intents":
                    expected_value = sorted(expected_value or [])
                    predicted_value = sorted(predicted_value or [])

            total[field] += 1

            if normalize(expected_value) == normalize(predicted_value):
                correct[field] += 1

    print("\n========== FIELD-LEVEL ACCURACY ==========")

    overall_correct = sum(correct.values())
    overall_total = sum(total.values())

    for field in fields:
        accuracy = (correct[field] / total[field]) * 100
        print(
            f"{field:28} "
            f"{correct[field]:2}/{total[field]:2} "
            f"({accuracy:.2f}%)"
        )

    overall_accuracy = (overall_correct / overall_total) * 100

    print("------------------------------------------")
    print(
        f"{'Overall accuracy':28} "
        f"{overall_correct:2}/{overall_total:2} "
        f"({overall_accuracy:.2f}%)"
    )
    print("==========================================")


if __name__ == "__main__":
    evaluate()
    
# if __name__ == "__main__":
#     inspect_customer_mismatches()