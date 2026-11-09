"""A-02: Create a reproducible 100-bill annotation dataset."""

import csv
import sqlite3
from collections import defaultdict
from pathlib import Path

DB_PATH = Path("data/billtrack.db")
OUTPUT_PATH = Path("data/labels/a02_candidates.csv")
SAMPLE_SIZE = 100


def select_bills(rows, sample_size):
    groups = defaultdict(list)

    for row in rows:
        committee = row[3] or "UNASSIGNED"
        groups[committee].append(row)

    for group in groups.values():
        group.sort(key=lambda row: (row[1], row[0]))

    selected = []

    while len(selected) < sample_size:
        added = False

        for committee in sorted(groups):
            if groups[committee]:
                selected.append(groups[committee].pop(0))
                added = True

                if len(selected) == sample_size:
                    break

        if not added:
            break

    return selected


def main():
    if not DB_PATH.is_file():
        raise FileNotFoundError(DB_PATH)

    with sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute(
            """
            SELECT bill_id, bill_no, name, committee, summary_text
            FROM bills
            WHERE summary_text IS NOT NULL
              AND TRIM(summary_text) != ''
            ORDER BY bill_no, bill_id
            """
        ).fetchall()

    selected = select_bills(rows, SAMPLE_SIZE)

    if len(selected) < SAMPLE_SIZE:
        raise RuntimeError(
            f"Only {len(selected)} eligible bills; need {SAMPLE_SIZE}"
        )

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)

    with OUTPUT_PATH.open(
        "w", newline="", encoding="utf-8-sig"
    ) as file:
        writer = csv.writer(file)
        writer.writerow([
            "bill_id",
            "bill_no",
            "name",
            "committee",
            "summary_text",
            "annotator",
            "industry_labels",
            "affected_groups",
            "summary_quality_1to5",
            "notes",
        ])

        for row in selected:
            writer.writerow([*row, "", "", "", "", ""])

    print(f"Selected: {len(selected)} bills")
    print(f"Committees: {len(set(row[3] for row in selected))}")
    print(f"Saved: {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
