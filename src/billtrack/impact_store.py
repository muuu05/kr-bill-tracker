"""영향 분석 결과 저장과 재계산 (작업 D-11).

    billtrack impacts            # 바뀐 법안만 다시 계산
    billtrack impacts --force    # 전부 다시 계산(사전·분석기를 고쳤을 때)

`billtrack daily` 가 끝나면 자동으로 한 번 돈다(cli._job_runner).
API(/sectors, /bills?sector=, /companies/{id}/impacts)는 저장된 결과를 우선 쓰고,
저장된 것이 없거나 오래됐으면 그 자리에서 계산한다.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from .impact import Impact, SectorScore, analyze
from .models import Bill, BillImpact, BillImpactSector, utcnow
from .sectors import LawDictionary

DEFAULT_DICTIONARY_PATH = "dictionaries/law_sector.csv"  # A-10 검토본(없으면 시작값만)
ANALYZER_VERSION = "impact-v0.1"  # 분석 규칙(impact.py)을 바꾸면 올린다 → 전부 다시 계산됨


def dictionary_fingerprint(dictionary: LawDictionary) -> str:
    canon = json.dumps(
        sorted((k, list(map(list, v))) for k, v in dictionary.items()), ensure_ascii=False
    )
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()[:16]


def input_key(bill: Bill, fingerprint: str) -> str:
    parts = (bill.row_hash or "", bill.summary_hash or "", fingerprint, ANALYZER_VERSION)
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


def analyze_bill(bill: Bill, dictionary: LawDictionary) -> Impact:
    return analyze(bill.bill_id, bill.name, bill.committee, bill.raw, bill.summary_text, dictionary)


def impact_from_dict(data: dict[str, Any]) -> Impact:
    d = {k: v for k, v in data.items() if k != "source"}
    d["sectors"] = [SectorScore(**s) for s in d.get("sectors", [])]
    return Impact(**d)


@dataclass
class RecomputeStats:
    checked: int = 0
    updated: int = 0
    unchanged: int = 0


def recompute(
    session_factory: sessionmaker[Session],
    dictionary: LawDictionary,
    *,
    era: str | None = None,
    force: bool = False,
    batch: int = 500,
) -> RecomputeStats:
    """바뀐 법안만 분석해서 bill_impacts / bill_impact_sectors 에 저장한다."""
    fp = dictionary_fingerprint(dictionary)
    stats = RecomputeStats()
    stmt = select(Bill.bill_id)
    if era:
        stmt = stmt.where(Bill.era == era)
    with session_factory() as s:
        ids = list(s.scalars(stmt))
    for start in range(0, len(ids), batch):
        chunk = ids[start : start + batch]
        with session_factory.begin() as s:
            bills = s.scalars(select(Bill).where(Bill.bill_id.in_(chunk))).all()
            stored = {
                r.bill_id: r
                for r in s.scalars(select(BillImpact).where(BillImpact.bill_id.in_(chunk)))
            }
            for bill in bills:
                stats.checked += 1
                key = input_key(bill, fp)
                row = stored.get(bill.bill_id)
                if row is not None and row.input_key == key and not force:
                    stats.unchanged += 1
                    continue
                _save(s, bill, analyze_bill(bill, dictionary), key, row)
                stats.updated += 1
    return stats


def _save(s: Session, bill: Bill, imp: Impact, key: str, row: BillImpact | None) -> None:
    top = next((x for x in imp.sectors if x.code != "UNKNOWN"), None)
    values = dict(
        input_key=key,
        top_sector=top.code if top else "UNKNOWN",
        common_law=imp.common_law,
        direction=imp.direction["value"],
        urgency=float(imp.urgency["score"]),
        ended=imp.urgency["stage"].startswith("종료"),
        data=imp.to_dict(),
        computed_at=utcnow(),
    )
    if row is None:
        s.add(BillImpact(bill_id=bill.bill_id, **values))
    else:
        for k, v in values.items():
            setattr(row, k, v)
    s.execute(delete(BillImpactSector).where(BillImpactSector.bill_id == bill.bill_id))
    for x in imp.sectors:
        if x.code != "UNKNOWN":
            s.add(BillImpactSector(bill_id=bill.bill_id, code=x.code, score=x.score))


class ImpactCache:
    """API 요청 하나 동안 쓰는 조회기: 저장된 결과가 최신이면 쓰고, 아니면 계산한다."""

    def __init__(self, session: Session, dictionary: LawDictionary, bills: Iterable[Bill] = ()):
        self.session = session
        self.dictionary = dictionary
        self.fp = dictionary_fingerprint(dictionary)
        ids = [b.bill_id for b in bills]
        self.rows: dict[str, BillImpact] = {}
        if ids:
            for i in range(0, len(ids), 900):  # SQLite IN 절 제한 대비
                q = select(BillImpact).where(BillImpact.bill_id.in_(ids[i : i + 900]))
                self.rows.update({r.bill_id: r for r in session.scalars(q)})
        self.hits = 0

    def get(self, bill: Bill) -> Impact:
        row = self.rows.get(bill.bill_id) or self.session.get(BillImpact, bill.bill_id)
        if row is not None and row.input_key == input_key(bill, self.fp):
            self.hits += 1
            return impact_from_dict(row.data)
        return analyze_bill(bill, self.dictionary)


def has_fresh_store(session: Session) -> bool:
    return session.scalar(select(BillImpact.bill_id).limit(1)) is not None
