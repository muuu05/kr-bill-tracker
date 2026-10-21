"""B2B 워치리스트 매칭과 알림 다이제스트.

워치리스트 = 대관·법무·협회 담당자가 등록하는 감시 조건
  keywords          하나라도 법안명·제안이유·소관위원회 텍스트에 있으면 해당(OR)
  exclude_keywords  하나라도 있으면 제외(오탐 줄이기)
  committees        소관위원회 이름에 이 문자열이 포함되면 해당(부분 일치)

규칙: committees 와 keywords 를 둘 다 지정하면 AND, 둘 다 비어 있으면 아무것도 매칭하지 않는다.
한국어는 형태소 분석 없이 부분 문자열로 찾는다(예: '개인정보' ⊂ '개인정보 보호법').
영문·숫자만의 키워드(예: 'AI')는 단어 경계를 지켜 'MAIN' 같은 오탐을 막는다.
"""

from __future__ import annotations

import logging
import re
from collections import defaultdict
from collections.abc import Iterable
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from .models import Alert, Bill, Event, Watchlist, utcnow

log = logging.getLogger(__name__)

EVENT_LABELS = {
    "NEW_BILL": "신규 접수",
    "BILL_CHANGED": "내용·상태 변경",
    "SUMMARY_READY": "제안이유 확보",
}
_ASCII_TERM = re.compile(r"^[a-z0-9][a-z0-9 .\-]*$")


def term_in_text(text_lower: str, term: str) -> bool:
    needle = term.strip().lower()
    if not needle:
        return False
    if _ASCII_TERM.match(needle):
        pattern = r"(?<![a-z0-9])" + re.escape(needle) + r"(?![a-z0-9])"
        return re.search(pattern, text_lower) is not None
    return needle in text_lower


def evaluate(bill: Bill, watchlist: Watchlist) -> list[str] | None:
    """해당하면 사유 목록, 아니면 None."""
    keywords = [k for k in (watchlist.keywords or []) if k.strip()]
    excludes = [k for k in (watchlist.exclude_keywords or []) if k.strip()]
    committees = [c for c in (watchlist.committees or []) if c.strip()]
    if not keywords and not committees:
        return None

    text = " ".join(part for part in (bill.name, bill.summary_text, bill.committee) if part).lower()
    if any(term_in_text(text, word) for word in excludes):
        return None

    reasons: list[str] = []
    if committees:
        if not any(c.strip() in (bill.committee or "") for c in committees):
            return None
        reasons.append(f"소관위: {bill.committee}")
    if keywords:
        hits = [k.strip() for k in keywords if term_in_text(text, k)]
        if not hits:
            return None
        reasons.insert(0, "키워드: " + ", ".join(hits))
    return reasons


def process_events(session_factory: sessionmaker[Session], batch: int = 500) -> int:
    """아직 알림 평가를 받지 않은 이벤트를 워치리스트와 대조해 Alert 를 만든다. 만든 개수를 반환."""
    created = 0
    while True:
        with session_factory.begin() as session:
            events = list(
                session.scalars(
                    select(Event)
                    .where(Event.alerts_done.is_(False))
                    .order_by(Event.id)
                    .limit(batch)
                )
            )
            if not events:
                return created
            watchlists = list(session.scalars(select(Watchlist).where(Watchlist.active.is_(True))))
            for event in events:
                bill = session.get(Bill, event.bill_id)
                if bill is not None:
                    for watchlist in watchlists:
                        reasons = evaluate(bill, watchlist)
                        if reasons:
                            session.add(
                                Alert(
                                    watchlist_id=watchlist.id,
                                    bill_id=bill.bill_id,
                                    event_id=event.id,
                                    reason=" · ".join(reasons),
                                )
                            )
                            created += 1
                event.alerts_done = True


def _short(value: Any, limit: int = 40) -> str:
    text = "∅" if value is None else str(value)
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _describe_event(event: Event) -> str:
    label = EVENT_LABELS.get(event.type, event.type)
    if event.type == "BILL_CHANGED":
        changed: dict[str, list[Any]] = (event.payload or {}).get("changed", {})
        parts = [f"{name}: {_short(old)} → {_short(new)}" for name, (old, new) in changed.items()]
        shown = "; ".join(parts[:4]) + (" 외" if len(parts) > 4 else "")
        return f"{label} ({shown})" if shown else label
    return label


def render_digest(
    session_factory: sessionmaker[Session],
    *,
    mark_delivered: bool = False,
    now: datetime | None = None,
) -> str:
    """미전달 알림을 워치리스트별·법안별로 묶은 Markdown 다이제스트. 없으면 빈 문자열."""
    with session_factory.begin() as session:
        rows = session.execute(
            select(Alert, Watchlist, Bill, Event)
            .join(Watchlist, Alert.watchlist_id == Watchlist.id)
            .join(Bill, Alert.bill_id == Bill.bill_id)
            .join(Event, Alert.event_id == Event.id)
            .where(Alert.delivered_at.is_(None))
            .order_by(Watchlist.name, Bill.bill_no.desc(), Event.id)
        ).all()
        if not rows:
            return ""

        grouped: dict[str, dict[str, list[tuple[Alert, Bill, Event]]]] = defaultdict(
            lambda: defaultdict(list)
        )
        for alert, watchlist, bill, event in rows:
            grouped[watchlist.name][bill.bill_id].append((alert, bill, event))

        lines: list[str] = ["# 법안 알림 다이제스트", ""]
        for name, bills in grouped.items():
            lines.append(f"## {name} ({len(bills)}건)")
            for entries in bills.values():
                bill = entries[0][1]
                title = bill.name or "(법안명 필드 미확인)"
                lines.append(
                    f"- **[{bill.bill_no}] {title}**  · 소관위: {bill.committee or '미정'}"
                )
                reasons = dict.fromkeys(a.reason for a, _, _ in entries)
                lines.append(f"  - 매칭 사유: {' / '.join(reasons)}")
                for _, _, event in entries:
                    lines.append(f"  - {_describe_event(event)}")
            lines.append("")
        lines.append("_출처: 열린국회정보 Open API (https://open.assembly.go.kr)_")

        if mark_delivered:
            stamp = now or utcnow()
            for alert, *_ in rows:
                alert.delivered_at = stamp
        return "\n".join(lines)


def add_watchlist(
    session_factory: sessionmaker[Session],
    name: str,
    *,
    keywords: Iterable[str] = (),
    exclude_keywords: Iterable[str] = (),
    committees: Iterable[str] = (),
) -> Watchlist:
    kw, ex, cm = list(keywords), list(exclude_keywords), list(committees)
    if not kw and not cm:
        raise ValueError("키워드 또는 소관위원회 중 하나는 있어야 합니다")
    with session_factory.begin() as session:
        if session.scalar(select(Watchlist).where(Watchlist.name == name)) is not None:
            raise ValueError(f"이미 있는 워치리스트 이름입니다: {name}")
        watchlist = Watchlist(name=name, keywords=kw, exclude_keywords=ex, committees=cm)
        session.add(watchlist)
        session.flush()
        return watchlist
