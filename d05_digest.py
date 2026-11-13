
"""D-05: 입법예고 마감 알림을 기존 다이제스트와 결합한다."""

from __future__ import annotations

import argparse
import logging
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from sqlalchemy import (
    Column,
    Date,
    DateTime,
    MetaData,
    String,
    Table,
    insert,
    select,
)

from billtrack import alerts
from billtrack.alerts import evaluate
from billtrack.config import Settings
from billtrack.db import make_engine, make_session_factory
from billtrack.models import Watchlist

logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)

metadata = MetaData()

notices = Table(
    "legislative_notices",
    metadata,
    Column("bill_id", String(64), primary_key=True),
    Column("bill_no", String(32)),
    Column("title", String),
    Column("committee", String(120)),
    Column("end_date", Date),
    Column("link", String),
    Column("proposer", String),
    Column("created_at", DateTime),
    Column("updated_at", DateTime),
)

sent_alerts = Table(
    "d05_notice_alerts",
    metadata,
    Column("bill_id", String(64), primary_key=True),
    Column("end_date", Date, primary_key=True),
    Column("sent_at", DateTime, nullable=False),
)


def get_notice_alerts(
    engine,
    session_factory,
    *,
    mark_delivered: bool = False,
    now=None,
) -> str:
    """오늘부터 3일 이내 마감되는 관련 입법예고를 출력한다."""

    settings = Settings.from_env()
    today = now or datetime.now(ZoneInfo(settings.timezone)).date()
    deadline = today.fromordinal(today.toordinal() + 3)

    metadata.create_all(engine, tables=[sent_alerts])

    with session_factory() as session:
        watchlists = list(
            session.scalars(
                select(Watchlist).where(Watchlist.active.is_(True))
            )
        )

    if not watchlists:
        return ""

    with engine.begin() as conn:
        rows = conn.execute(
            select(notices)
            .where(notices.c.end_date == deadline)
            .order_by(notices.c.end_date)
        ).mappings().all()

        already_sent = {
            (row.bill_id, row.end_date)
            for row in conn.execute(
                select(sent_alerts.c.bill_id, sent_alerts.c.end_date)
                .where(
                    sent_alerts.c.end_date >= today,
                    sent_alerts.c.end_date <= deadline,
                )
            )
        }

        lines = [
            "## 🚨 입법예고 의견제출 마감 임박",
            "",
        ]

        count = 0

        for row in rows:
            identity = (row["bill_id"], row["end_date"])

            if identity in already_sent:
                continue

                        # 기존 Watchlist 매칭 규칙 재사용
            bill = SimpleNamespace(
                name=row["title"],
                summary_text=None,
                committee=row["committee"],
            )

            reasons = []

            for watchlist in watchlists:
                matched = evaluate(bill, watchlist)
                if matched:
                    reasons.extend(matched)

            if not reasons:
                continue

            count += 1

            days_left = (row["end_date"] - today).days

            lines.append(
                f"- **[{row['bill_no'] or row['bill_id']}] "
                f"{row['title']}**"
            )
            lines.append(
                f"  - 소관위원회: {row['committee'] or '미정'}"
            )
            lines.append(
                f"  - 의견제출 마감: {row['end_date']} "
                f"(D-{days_left})"
            )
            lines.append(
                f"  - 매칭 사유: {' / '.join(dict.fromkeys(reasons))}"
            )

            if row["link"]:
                lines.append(f"  - 상세 링크: {row['link']}")

            lines.append("")

            if mark_delivered:
                conn.execute(
                    insert(sent_alerts).values(
                        bill_id=row["bill_id"],
                        end_date=row["end_date"],
                        sent_at=datetime.now(ZoneInfo("UTC")).replace(
                            tzinfo=None
                        ),
                    )
                )

        if count == 0:
            return ""

        lines.insert(1, f"({count}건)")
        return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--mark-delivered",
        action="store_true",
        help="알림을 전달한 것으로 기록한다.",
    )
    args = parser.parse_args()

    settings = Settings.from_env()
    engine = make_engine(settings.database_url)

    try:
        session_factory = make_session_factory(engine)

        # 기존 알림 다이제스트
        normal_digest = alerts.render_digest(
            session_factory,
            mark_delivered=args.mark_delivered,
        )

        # D-05 입법예고 다이제스트
        notice_digest = get_notice_alerts(
            engine,
            session_factory,
            mark_delivered=args.mark_delivered,
        )

        result = "\n\n".join(
            part for part in (normal_digest, notice_digest) if part
        )

        print(result or "미전달 알림이 없습니다.")

    except Exception as exc:
        log.error("D-05 다이제스트 실패: %s", type(exc).__name__)
        raise

    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
