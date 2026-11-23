"""A-10·A-12: 확정 사전 파일 내보내기와 22대 전체 법안 기준 사전 커버리지 측정.

    python scripts/a10_dictionary.py --export   # dictionaries/law_sector.csv, committee_sector.csv 쓰기
    python scripts/a10_dictionary.py            # DATABASE_URL 의 DB 에서 era(기본 제22대) 커버리지 출력

커버리지는 정답이 필요 없는 지표라 A-02 정답 50건이 아니라 전체 법안으로 잰다(docs/A12_EVAL_RESULT.md).
법안 한 건은 아래 중 하나로만 센다(앞의 것이 우선).
  dictionary  법안명에서 뽑은 법률명이 사전(law_sector.csv + 시작값)에 있음
  committee   사전에는 없지만 소관위원회 기본값(committee_sector.csv)이 있음
  special     특별위원회 소관(기본값을 두지 않음)
  unassigned  소관위원회가 아직 없거나 기본값이 없는 위원회
  not_a_law   결의안·동의안 등 법률안이 아님
"""

from __future__ import annotations

import argparse
import csv
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from billtrack.lawname import parse_bill_name
from billtrack.sectors import (
    COMMITTEE_DEFAULTS,
    COMMON_LAWS,
    SEED_DICTIONARY,
    LawDictionary,
    is_special_committee,
    load_dictionary,
    normalize_committee,
)

LAW_CSV = Path("dictionaries/law_sector.csv")
COMMITTEE_CSV = Path("dictionaries/committee_sector.csv")
SOURCES = ("dictionary", "committee", "special", "unassigned", "not_a_law")


def export(law_path: Path = LAW_CSV, committee_path: Path = COMMITTEE_CSV) -> tuple[int, int]:
    """코드에 있는 시작값을 사람이 검토·수정할 CSV 로 내보낸다. (법률 줄 수, 위원회 줄 수)."""
    law_path.parent.mkdir(parents=True, exist_ok=True)
    n_law = n_com = 0
    with law_path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["law_name", "sector", "weight", "common_law"])
        for law, pairs in SEED_DICTIONARY.items():
            for code, weight in pairs:
                w.writerow([law, code, weight, COMMON_LAWS.get(law, ("", ""))[0]])
                n_law += 1
    with committee_path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["committee", "sector", "weight"])
        for committee, pairs in COMMITTEE_DEFAULTS.items():
            for code, weight in pairs:
                w.writerow([committee, code, weight])
                n_com += 1
    return n_law, n_com


@dataclass
class Coverage:
    total: int = 0
    by_source: Counter[str] = field(default_factory=Counter)
    common_law_bills: int = 0
    tech_dictionary: int = 0  # 사전으로 TECH 가 붙는 법안
    tech_any: int = 0  # 사전 또는 위원회 기본값 어느 쪽으로든 TECH 가 붙는 법안
    laws_in_data: int = 0
    dictionary_laws_seen: int = 0

    def share(self, source: str) -> float:
        return self.by_source[source] / self.total if self.total else 0.0


def measure(
    rows: Iterable[tuple[str | None, str | None]], dictionary: LawDictionary | None = None
) -> Coverage:
    """(법안명, 소관위원회) 목록 → 출처별 건수."""
    dictionary = SEED_DICTIONARY if dictionary is None else dictionary
    cov = Coverage()
    laws: set[str] = set()
    for name, committee in rows:
        cov.total += 1
        law = parse_bill_name(name).law
        c = normalize_committee(committee)
        # TECH 건수는 분석기와 같게 센다: 사전 점수와 위원회 점수를 더하므로 둘 중 하나라도 TECH 면 붙는다
        tech_dict = bool(law) and any(code == "TECH" for code, _ in dictionary.get(law, ()))
        tech_com = any(code == "TECH" for code, _ in COMMITTEE_DEFAULTS.get(c or "", ()))
        cov.tech_dictionary += tech_dict
        cov.tech_any += tech_dict or tech_com
        if not law:
            cov.by_source["not_a_law"] += 1
            continue
        laws.add(law)
        if law in COMMON_LAWS:
            cov.common_law_bills += 1
        if law in dictionary:
            cov.by_source["dictionary"] += 1
        elif c in COMMITTEE_DEFAULTS:
            cov.by_source["committee"] += 1
        elif is_special_committee(c):
            cov.by_source["special"] += 1
        else:
            cov.by_source["unassigned"] += 1
    cov.laws_in_data = len(laws)
    cov.dictionary_laws_seen = len(laws & set(dictionary))
    return cov


def report(cov: Coverage) -> str:
    lines = [
        f"법안 {cov.total}건 (법률 {cov.laws_in_data}개, 그중 사전에 있는 법률 {cov.dictionary_laws_seen}개)"
    ]
    for s in SOURCES:
        lines.append(f"  {s:<11} {cov.by_source[s]:>6}건  {cov.share(s):6.1%}")
    lines.append(f"  공통 법률 법안 {cov.common_law_bills}건")
    lines.append(f"  TECH: 사전으로 {cov.tech_dictionary}건 / 사전+위원회 {cov.tech_any}건")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--export", action="store_true", help="확정 사전 CSV 두 개를 쓴다")
    args = parser.parse_args()
    if args.export:
        n_law, n_com = export()
        print(f"{LAW_CSV} {n_law}줄, {COMMITTEE_CSV} {n_com}줄")
        return

    from sqlalchemy import select

    from billtrack.config import Settings
    from billtrack.db import make_engine
    from billtrack.models import Bill

    settings = Settings.from_env()
    engine = make_engine(settings.database_url)
    with engine.connect() as conn:
        rows = conn.execute(select(Bill.name, Bill.committee).where(Bill.era == settings.era)).all()
    print(f"{settings.era} · 사전 {LAW_CSV}")
    print(report(measure(rows, load_dictionary(LAW_CSV))))


if __name__ == "__main__":
    main()
