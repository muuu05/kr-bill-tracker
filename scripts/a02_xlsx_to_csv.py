"""A-02 엑셀 채점표('채점' 시트) → 정답 CSV (docs/A02_LABELING_GUIDE.md 5절 형식).

    pip install -e ".[eval]"
    python scripts/a02_xlsx_to_csv.py A02_채점_평가자A_완료.xlsx labels/a02_annotator_A.csv

엑셀의 '공통 법률' 칸(LABOR/FAIR_TRADE/TAX)은 가이드대로 notes 에 COMMON_LAW:<코드> 로 옮긴다.
'완료' 칸에 O 가 없는 행은 빈 정답으로 남긴다(평가에서 건너뜀).
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

FIELDS = [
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


def text(v: object) -> str:
    return "" if v is None else str(v).strip()


def convert(xlsx: Path, out: Path) -> tuple[int, int]:
    from openpyxl import load_workbook  # 선택 의존성(eval)

    ws = load_workbook(xlsx, data_only=True)["채점"]
    rows, done = [], 0
    for r in ws.iter_rows(min_row=4, values_only=True):
        if not text(r[1]):
            continue
        finished = text(r[15]).upper() == "O"
        done += finished
        sectors = [text(x).upper() for x in r[6:9] if text(x)]
        common = text(r[9])
        notes = text(r[12])
        if finished and common and common != "해당없음":
            notes = f"COMMON_LAW:{common}" + (f"; {notes}" if notes else "")
        committee = text(r[4])
        rows.append(
            {
                "bill_id": text(r[1]),
                "bill_no": text(r[2]),
                "name": text(r[3]),
                "committee": "" if committee == "(미회부)" else committee,
                "summary_text": text(r[5]),
                "annotator": text(r[14]),
                "industry_labels": ";".join(dict.fromkeys(sectors)) if finished else "",
                "direction": text(r[10]) if finished else "",
                "affected_groups": text(r[11]) if finished else "",
                "summary_quality_1to5": "",
                "notes": notes if finished else "",
            }
        )
    with out.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    return len(rows), done


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("xlsx", type=Path)
    ap.add_argument("out", type=Path)
    args = ap.parse_args()
    n, done = convert(args.xlsx, args.out)
    print(f"{args.out}: 법안 {n}건 중 완료 {done}건")


if __name__ == "__main__":
    main()
