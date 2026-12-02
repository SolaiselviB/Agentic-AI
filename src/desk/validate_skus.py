import csv
import json
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]

CATALOG_FILE = PROJECT_ROOT / "seed_data" / "catalog.csv"
RESULTS_FILE = PROJECT_ROOT / "outputs" / "results.jsonl"


def load_catalog_skus():
    with CATALOG_FILE.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        return {row["sku"].strip() for row in reader}


def load_results():
    records = []

    with RESULTS_FILE.open("r", encoding="utf-8") as file:
        for line in file:
            if line.strip():
                records.append(json.loads(line))

    return records


def validate_skus():
    # catalog_skus = load_catalog_skus()
    
    catalog_skus = {
        sku.upper() for sku in load_catalog_skus()
    }
    
    
    records = load_results()

    total_skus = 0
    valid_skus = 0
    invalid_skus = []

    print("\n===== SKU VALIDATION =====")

    for record in records:
        filename = record["source_file"]
        extraction = record["extraction"]

        for item in extraction.get("line_items", []):
            sku = item.get("sku")

            if not sku:
                continue

            total_skus += 1

            # if sku in catalog_skus:
            if sku.upper() in catalog_skus:
                valid_skus += 1
                print(f"VALID   | {filename} | {sku}")
            else:
                invalid_skus.append((filename, sku))
                print(f"INVALID | {filename} | {sku}")

    print("\n===== SUMMARY =====")
    print(f"Catalog products: {len(catalog_skus)}")
    print(f"Extracted SKUs: {total_skus}")
    print(f"Valid SKUs: {valid_skus}")
    print(f"Invalid SKUs: {len(invalid_skus)}")

    if total_skus:
        accuracy = valid_skus / total_skus * 100
        print(f"SKU validity: {accuracy:.2f}%")

    if not invalid_skus:
        print("No invalid SKUs found.")


if __name__ == "__main__":
    validate_skus()