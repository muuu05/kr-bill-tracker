"""Finalize A-02 candidates while preserving collected summaries."""

import csv
import random
import sqlite3
from collections import Counter
from pathlib import Path

from scripts.build_a02_dataset import (
    TECH_KEYWORDS,
    is_eligible_committee,
    normalize_committee,
)

SOURCE = Path("labels/a02_collection_candidates.csv")
OUTPUT = Path("labels/a02_candidates.csv")
SIZE = 100
TECH_MIN = 20
SEED = 42


def is_tech(row):
    return any(word in (row["name"] or "") for word in TECH_KEYWORDS)


def main():
    with SOURCE.open(encoding="utf-8-sig", newline="") as file:
        original = list(csv.DictReader(file))

    with sqlite3.connect("data/billtrack.db") as conn:
        conn.row_factory = sqlite3.Row
        available = [
            dict(row)
            for row in conn.execute(
                """
                SELECT bill_id, bill_no, name, committee, summary_text
                FROM bills
                WHERE era = '제22대'
                  AND summary_text IS NOT NULL
                  AND TRIM(summary_text) != ''
                """
            )
        ]

    available = [
        row for row in available
        if is_eligible_committee(row["committee"])
    ]

    for row in available:
        row["committee"] = normalize_committee(row["committee"])
    by_id = {row["bill_id"]: row for row in available}

    retained = [
        by_id[row["bill_id"]]
        for row in original
        if row["bill_id"] in by_id
    ]

    if len(retained) > SIZE:
        raise RuntimeError("Too many retained candidates")

    selected = list(retained)
    selected_ids = {row["bill_id"] for row in selected}
    remaining = [
        row for row in available
        if row["bill_id"] not in selected_ids
    ]

    rng = random.Random(SEED)
    rng.shuffle(remaining)

    tech_count = sum(is_tech(row) for row in selected)

    while tech_count < TECH_MIN:
        match = next((row for row in remaining if is_tech(row)), None)
        if match is None:
            raise RuntimeError("Not enough TECH candidates")

        selected.append(match)
        selected_ids.add(match["bill_id"])
        remaining.remove(match)
        tech_count += 1

    while len(selected) < SIZE:
        if not remaining:
            raise RuntimeError("Not enough eligible bills")

        counts = Counter(
            row["committee"] or "UNASSIGNED" for row in selected
        )

        row = min(
            remaining,
            key=lambda item: (
                counts[item["committee"] or "UNASSIGNED"],
                item["bill_no"],
            ),
        )

        selected.append(row)
        selected_ids.add(row["bill_id"])
        remaining.remove(row)

    if len(selected) != SIZE or len(selected_ids) != SIZE:
        raise RuntimeError("Invalid final sample")

    if sum(is_tech(row) for row in selected) < TECH_MIN:
        raise RuntimeError("TECH quota not satisfied")
    if any(not is_eligible_committee(row["committee"]) for row in selected):
        raise RuntimeError("Ineligible committee found")

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)

    with OUTPUT.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=[
                "bill_id",
                "bill_no",
                "name",
                "committee",
                "summary_text",
                "tech_candidate",
            ],
        )
        writer.writeheader()

        for row in selected:
            writer.writerow({
                **row,
                "tech_candidate": "YES" if is_tech(row) else "NO",
            })

    print(f"Final candidates: {len(selected)}")
    print(f"Retained from original: {len(retained)}")
    print(f"TECH keyword candidates: {sum(is_tech(row) for row in selected)}")
    print(f"Committees: {len(set(row['committee'] for row in selected))}")
    print(f"Saved: {OUTPUT}")


if __name__ == "__main__":
    main()