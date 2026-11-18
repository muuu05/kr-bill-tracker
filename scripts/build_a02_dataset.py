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

SPECIAL_COMMITTEE = "\uD2B9\uBCC4\uC704\uC6D0\uD68C"
PLENARY = "\uBCF8\uD68C\uC758"

COMMITTEE_RENAMES = {
    "\uAE30\uD68D\uC7AC\uC815\uC704\uC6D0\uD68C": "\uC7AC\uC815\uACBD\uC81C\uAE30\uD68D\uC704\uC6D0\uD68C",
    "\uD658\uACBD\uB178\uB3D9\uC704\uC6D0\uD68C": "\uAE30\uD6C4\uC5D0\uB108\uC9C0\uD658\uACBD\uB178\uB3D9\uC704\uC6D0\uD68C",
    "\uC5EC\uC131\uAC00\uC871\uC704\uC6D0\uD68C": "\uC131\uD3C9\uB4F1\uAC00\uC871\uC704\uC6D0\uD68C",
}


def normalize_committee(name):
    return COMMITTEE_RENAMES.get(name or "", name or "UNASSIGNED")


def is_eligible_committee(name):
    return (
        not name
        or (
            SPECIAL_COMMITTEE not in name
            and name != PLENARY
        )
    )


def select_candidates(rows, sample_size=SAMPLE_SIZE, tech_min=TECH_MIN):
    rng = random.Random(SEED)
    groups = defaultdict(list)

    for row in rows:
        bill_id, bill_no, name, committee, summary_text = row

        if not is_eligible_committee(committee):
            continue

        committee = normalize_committee(committee)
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
