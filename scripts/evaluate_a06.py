"""Evaluate manually reviewed A-06 bill pairs."""

import argparse
import csv
from pathlib import Path


def evaluate(path: Path) -> None:
    with path.open("r", encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))

    labels = [
        row["same_legislative_purpose_1_or_0"].strip()
        for row in rows
    ]

    invalid = [value for value in labels if value not in ("", "0", "1")]

    if invalid:
        raise ValueError("Review labels must be 0, 1, or blank")

    reviewed = [value for value in labels if value in ("0", "1")]
    positive = reviewed.count("1")
    negative = reviewed.count("0")
    pending = len(labels) - len(reviewed)

    print(f"Total pairs: {len(labels)}")
    print(f"Reviewed pairs: {len(reviewed)}")
    print(f"Positive: {positive}")
    print(f"Negative: {negative}")
    print(f"Pending: {pending}")

    if reviewed:
        precision = positive / len(reviewed)
        print(f"Sample precision: {precision:.2%}")
    else:
        print("Sample precision: N/A (no reviews yet)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Evaluate A-06 human-reviewed pairs")
    parser.add_argument(
        "path",
        nargs="?",
        type=Path,
        default=Path("outputs/a06/human_review_final20.csv"),
        help="Path to the human review CSV file",
    )
    args = parser.parse_args()
    evaluate(args.path)
