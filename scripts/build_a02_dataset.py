"""A-02: Build a committee-diverse candidate pool for human annotation."""

import csv
import random
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path

from sqlalchemy.engine import make_url

from billtrack.config import Settings

OUTPUT_PATH = Path("labels/a02_collection_candidates.csv")
SAMPLE_SIZE = 100
TECH_MIN = 20
SEED = 42

TECH_KEYWORDS = (
    "인공지능", "정보통신", "개인정보", "데이터",
    "소프트웨어", "디지털", "사이버", "정보보호",
    "반도체", "플랫폼", "인터넷", "방송통신",
)


def select_candidates(rows, sample_size=SAMPLE_SIZE, tech_min=TECH_MIN):
    rng = random.Random(SEED)
    groups = defaultdict(list)

    for row in rows:
        bill_id, bill_no, name, committee, summary_text = row
        committee = committee or "UNASSIGNED"
        tech_candidate = any(word in (name or "") for word in TECH_KEYWORDS)
        groups[committee].append(
            (bill_id, bill_no, name, committee, summary_text, tech_candidate)
        )

    for group in groups.values():
        rng.shuffle(group)

    tech_pool = [
        row for group in groups.values()
        for row in group if row[5]
    ]

    rng.shuffle(tech_pool)

    if len(tech_pool) < tech_min:
        raise RuntimeError(
            f"Only {len(tech_pool)} TECH candidates; need {tech_min}"
        )

    selected = tech_pool[:tech_min]
    selected_ids = {row[0] for row in selected}

    for committee in sorted(groups):
        groups[committee] = [
            row for row in groups[committee] if row[0] not in selected_ids
        ]

    while len(selected) < sample_size:
        added = False

        for committee in sorted(groups):
            if groups[committee]:
                row = groups[committee].pop()
                selected.append(row)
                selected_ids.add(row[0])
                added = True

                if len(selected) == sample_size:
                    break

        if not added:
            break

    if len(selected) < sample_size:
        raise RuntimeError(
            f"Only {len(selected)} candidates; need {sample_size}"
        )

    return selected


def main():
    settings = Settings.from_env()
    url = make_url(settings.database_url)

    if url.get_backend_name() != "sqlite" or not url.database:
        raise RuntimeError("A-02 currently requires a file-based SQLite database")

    db_path = Path(url.database)

    if not db_path.is_file():
        raise FileNotFoundError(db_path)

    with sqlite3.connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT bill_id, bill_no, name, committee, summary_text
            FROM bills
            WHERE era = ?
            ORDER BY bill_no, bill_id
            """,
            (settings.era,),
        ).fetchall()

    selected = select_candidates(rows)
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)

    with OUTPUT_PATH.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.writer(file)
        writer.writerow([
            "bill_id", "bill_no", "name", "committee",
            "summary_text", "tech_candidate", "collection_needed",
        ])

        for row in selected:
            writer.writerow([
                *row,
                "YES" if not (row[4] and row[4].strip()) else "NO",
            ])

    counts = Counter(row[3] for row in selected)
    tech_count = sum(row[5] for row in selected)
    missing = sum(not (row[4] and row[4].strip()) for row in selected)

    print(f"Selected candidates: {len(selected)}")
    print(f"TECH keyword candidates: {tech_count}")
    print(f"Committees: {len(counts)}")
    print(f"Summaries requiring collection: {missing}")
    print(f"Saved: {OUTPUT_PATH}")
    print("NOTE: TECH candidates are not verified human labels.")


if __name__ == "__main__":
    main()