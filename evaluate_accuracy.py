"""
Evaluate Classifier Accuracy
==============================
Sends every row in data/support_tickets.csv to the running FastAPI app's
/route_ticket endpoint, compares the predicted ticket_type and priority
against the labeled values already in the CSV, and prints an accuracy report.

IMPORTANT: Make sure your FastAPI app is already running in another terminal
before you run this script:
    uvicorn app.main:app --reload

Run this script from the project root with:
    python evaluate_accuracy.py
"""

import csv
import requests

# The URL where your FastAPI app is running locally
API_URL = "http://127.0.0.1:8000/route_ticket"

# Path to the labeled dataset
CSV_PATH = "data/support_tickets.csv"


def main():
    total = 0
    correct_type = 0
    correct_priority = 0
    correct_both = 0

    mismatches = []  # keep track of rows the classifier got wrong

    with open(CSV_PATH, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)

        for row in reader:
            total += 1

            # Send the subject + description to the running API
            response = requests.post(
                API_URL,
                json={
                    "subject": row["subject"],
                    "description": row["description"],
                },
            )
            response.raise_for_status()  # crash loudly if the API errors out
            result = response.json()

            predicted_type = result["ticket_type"]
            predicted_priority = result["priority"]

            actual_type = row["ticket_type"]
            actual_priority = row["priority"]

            type_match = predicted_type == actual_type
            priority_match = predicted_priority == actual_priority

            if type_match:
                correct_type += 1
            if priority_match:
                correct_priority += 1
            if type_match and priority_match:
                correct_both += 1

            if not (type_match and priority_match):
                mismatches.append({
                    "ticket_id": row["ticket_id"],
                    "subject": row["subject"],
                    "predicted_type": predicted_type,
                    "actual_type": actual_type,
                    "predicted_priority": predicted_priority,
                    "actual_priority": actual_priority,
                })

    # --- Print the report ---
    print("=" * 60)
    print("CLASSIFIER ACCURACY REPORT")
    print("=" * 60)
    print(f"Total tickets evaluated: {total}")
    print(f"Ticket type accuracy:    {correct_type}/{total} "
          f"({correct_type / total * 100:.1f}%)")
    print(f"Priority accuracy:       {correct_priority}/{total} "
          f"({correct_priority / total * 100:.1f}%)")
    print(f"Both correct:            {correct_both}/{total} "
          f"({correct_both / total * 100:.1f}%)")
    print()

    if mismatches:
        print("-" * 60)
        print(f"MISMATCHES ({len(mismatches)} tickets got at least one field wrong):")
        print("-" * 60)
        for m in mismatches:
            print(f"Ticket #{m['ticket_id']}: \"{m['subject']}\"")
            print(f"  type:     predicted='{m['predicted_type']}'  actual='{m['actual_type']}'")
            print(f"  priority: predicted='{m['predicted_priority']}'  actual='{m['actual_priority']}'")
            print()
    else:
        print("No mismatches! The classifier matched every labeled ticket perfectly.")


if __name__ == "__main__":
    main()
