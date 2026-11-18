"""Create independent human annotation sheets for A-02."""

import csv
from pathlib import Path

SOURCE = Path("labels/a02_candidates.csv")

COLUMNS = [
    "bill_id",
    "bill_no",
    "name",
    "committee",
    "summary_text",
    "annotator",
    "industry_labels",
    "direction",
    "affected_groups",
    "summary_quality_1to5",
    "notes",
]


def main():
    with SOURCE.open(encoding="utf-8-sig", newline="") as file:
        candidates = list(csv.DictReader(file))

    if len(candidates) != 100:
        raise RuntimeError("Expected exactly 100 candidates")

    if len({row["bill_id"] for row in candidates}) != 100:
        raise RuntimeError("Duplicate bill IDs found")

    for annotator in ("A", "B"):
        output = Path(f"labels/a02_annotator_{annotator}.csv")

        with output.open("w", newline="", encoding="utf-8-sig") as file:
            writer = csv.DictWriter(file, fieldnames=COLUMNS)
            writer.writeheader()

            for row in candidates:
                writer.writerow({
                    "bill_id": row["bill_id"],
                    "bill_no": row["bill_no"],
                    "name": row["name"],
                    "committee": row["committee"],
                    "summary_text": row["summary_text"],
                    "annotator": annotator,
                    "industry_labels": "",
                    "direction": "",
                    "affected_groups": "",
                    "summary_quality_1to5": "",
                    "notes": "",
                })

        print(f"Created: {output} ({len(candidates)} rows)")


if __name__ == "__main__":
    main()