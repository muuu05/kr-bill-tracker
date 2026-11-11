
"""Replace A-02 special-committee bills, preserving the other 89."""

import csv
import sqlite3
from collections import Counter
from pathlib import Path

SOURCE = Path("labels/a02_candidates.csv")
DB = Path("data/billtrack.db")

SPECIAL = "\uD2B9\uBCC4\uC704\uC6D0\uD68C"
PLENARY = "\uBCF8\uD68C\uC758"

RENAMES = {
    "\uAE30\uD68D\uC7AC\uC815\uC704\uC6D0\uD68C": "\uC7AC\uC815\uACBD\uC81C\uAE30\uD68D\uC704\uC6D0\uD68C",
    "\uD658\uACBD\uB178\uB3D9\uC704\uC6D0\uD68C": "\uAE30\uD6C4\uC5D0\uB108\uC9C0\uD658\uACBD\uB178\uB3D9\uC704\uC6D0\uD68C",
    "\uC5EC\uC131\uAC00\uC871\uC704\uC6D0\uD68C": "\uC131\uD3C9\uB4F1\uAC00\uC871\uC704\uC6D0\uD68C",
}


def normalized(name):
    return RENAMES.get(name or "", name or "UNASSIGNED")


with SOURCE.open(encoding="utf-8-sig", newline="") as f:
    original = list(csv.DictReader(f))

retained = [r for r in original if SPECIAL not in r["committee"]]
removed = [r for r in original if SPECIAL in r["committee"]]
assert len(original) == 100
assert len(retained) == 89
assert len(removed) == 11

used = {r["bill_id"] for r in original}

with sqlite3.connect(DB) as conn:
    conn.row_factory = sqlite3.Row
    available = [
        dict(row)
        for row in conn.execute(
            """
            SELECT bill_id, bill_no, name, committee, summary_text
            FROM bills
            WHERE era = ?
              AND summary_text IS NOT NULL
              AND TRIM(summary_text) != ''
            """,
            ("\uC81C22\uB300",),
        )
    ]

pool = [
    r for r in available
    if r["bill_id"] not in used
    and r["committee"]
    and SPECIAL not in r["committee"]
    and r["committee"] != PLENARY
]

counts = Counter(normalized(r["committee"]) for r in retained)
replacements = []

for _ in range(11):
    row = min(
        pool,
        key=lambda r: (
            counts[normalized(r["committee"])],
            str(r["bill_no"]),
            r["bill_id"],
        ),
    )
    replacements.append(row)
    counts[normalized(row["committee"])] += 1
    pool.remove(row)

print("Retained:", len(retained))
print("Removed:", len(removed))
print("Replacements:", len(replacements))
print("TECH retained:", sum(r["tech_candidate"] == "YES" for r in retained))
print("\nProposed replacements:")

for row in replacements:
    print(row["bill_id"], "|", row["committee"], "|", row["name"])


# Validate before writing.
final = retained + [
    {
        **row,
        "tech_candidate": (
            "YES" if any(
                word in (row["name"] or "")
                for word in __import__(
                    "scripts.build_a02_dataset",
                    fromlist=["TECH_KEYWORDS"],
                ).TECH_KEYWORDS
            ) else "NO"
        ),
    }
    for row in replacements
]

assert len(final) == 100
assert len({r["bill_id"] for r in final}) == 100
assert all(SPECIAL not in r["committee"] for r in final)
assert sum(r["tech_candidate"] == "YES" for r in final) >= 20

columns = [
    "bill_id", "bill_no", "name",
    "committee", "summary_text", "tech_candidate",
]

with SOURCE.open("w", encoding="utf-8-sig", newline="") as f:
    writer = csv.DictWriter(f, fieldnames=columns)
    writer.writeheader()
    writer.writerows(
        {column: row.get(column, "") for column in columns}
        for row in final
    )

print("\nUpdated:", SOURCE)
print("Final total:", len(final))
print("Final TECH:", sum(r["tech_candidate"] == "YES" for r in final))
print("Special committees remaining: 0")
