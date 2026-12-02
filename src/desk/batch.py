
import json
from pathlib import Path

from desk.llm import extract_order_request


# Project directories
PROJECT_ROOT = Path(__file__).resolve().parents[2]

EMAIL_DIR = PROJECT_ROOT / "seed_data" / "emails"
OUTPUT_DIR = PROJECT_ROOT / "outputs"

RESULTS_FILE = OUTPUT_DIR / "results.jsonl"
REVIEW_FILE = OUTPUT_DIR / "needs_review.jsonl"


def process_emails():

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    email_files = sorted(EMAIL_DIR.glob("*.txt"))

    successful = 0
    needs_review = 0

    with (
        RESULTS_FILE.open("w", encoding="utf-8") as results,
        REVIEW_FILE.open("w", encoding="utf-8") as review
    ):

        for email_file in email_files:

            print(f"\nProcessing: {email_file.name}")

            email_text = email_file.read_text(encoding="utf-8")

            try:

                extracted = extract_order_request(email_text)

                record = {
                    "source_file": email_file.name,
                    "email_text": email_text,
                    "extraction": extracted.model_dump(mode="json")
                }

                results.write(
                    json.dumps(record, ensure_ascii=False) + "\n"
                )

                successful += 1

                print("Status: SUCCESS")

            except ValueError as error:

                review_record = {
                    "source_file": email_file.name,
                    "email_text": email_text,
                    "error": str(error)
                }

                review.write(
                    json.dumps(review_record, ensure_ascii=False) + "\n"
                )

                needs_review += 1

                print("Status: NEEDS REVIEW")

    print("\n===== BATCH SUMMARY =====")
    print(f"Total emails: {len(email_files)}")
    print(f"Successful: {successful}")
    print(f"Needs review: {needs_review}")
    print(f"Results file: {RESULTS_FILE}")
    print(f"Review file: {REVIEW_FILE}")


if __name__ == "__main__":
    process_emails()
