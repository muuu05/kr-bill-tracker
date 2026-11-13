"""A-10: 법률명 → 업종 사전 **초안** 만들기. 사람이 검토해 dictionaries/law_sector.csv 로 확정한다.

    python scripts/build_sector_dict.py            # DATABASE_URL 의 DB 에서 era(기본 제22대) 법안을 읽음
    python scripts/build_sector_dict.py --top 300  # 법안이 많은 법률 300개만

출력: dictionaries/law_sector_draft.csv
  law_name, bills, top_committee, committee_share, suggested_sector, common_law, source, sector, weight
  - suggested_sector: 시작값 사전(seed) → 위원회 기본값(committee) → UNKNOWN 순서로 제안
  - sector·weight 칸은 검토자가 채운다(비우면 suggested_sector·1.0 을 쓴다는 뜻으로 확정 스크립트에서 처리)
법안이 많은 법률부터 검토하면 적은 수로 많은 법안을 덮을 수 있다(누적 커버리지 열 참고).
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

from sqlalchemy import select

from billtrack.config import Settings
from billtrack.db import make_engine
from billtrack.models import Bill
from billtrack.sectors import build_dictionary_draft

OUT = Path("dictionaries/law_sector_draft.csv")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--top", type=int, default=0, help="상위 N개 법률만(0=전체)")
    args = parser.parse_args()

    settings = Settings.from_env()
    engine = make_engine(settings.database_url)
    with engine.connect() as conn:
        rows = conn.execute(select(Bill.name, Bill.committee).where(Bill.era == settings.era)).all()
    draft = build_dictionary_draft(rows)
    if args.top:
        draft = draft[: args.top]

    total = sum(1 for name, _ in rows if name)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    covered = 0
    with OUT.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "law_name",
                "bills",
                "cumulative_coverage",
                "top_committee",
                "committee_share",
                "suggested_sector",
                "common_law",
                "source",
                "sector",
                "weight",
            ]
        )
        for d in draft:
            covered += d.bills
            w.writerow(
                [
                    d.law_name,
                    d.bills,
                    round(covered / total, 3) if total else 0,
                    d.top_committee or "",
                    d.committee_share,
                    d.suggested_sector,
                    d.common_law,
                    d.source,
                    "",
                    "",
                ]
            )
    print(f"{settings.era} 법안 {total}건 → 법률 {len(draft)}개 초안: {OUT}")


if __name__ == "__main__":
    main()
