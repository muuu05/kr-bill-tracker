
"""D-05: 진행 중 입법예고 수집기."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    JSON,
    Column,
    Date,
    DateTime,
    MetaData,
    String,
    Table,
    Text,
    insert,
    select,
    update,
)

from billtrack.client import AssemblyClient
from billtrack.config import Settings
from billtrack.db import make_engine
from billtrack.normalize import clean_value, parse_date

SERVICE = "nknalejkafmvgzmpt"

logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)

metadata = MetaData()

notices = Table(
    "legislative_notices",
    metadata,
    Column("bill_id", String(64), primary_key=True),
    Column("bill_no", String(32), index=True),
    Column("title", Text, nullable=False),
    Column("age", String(32)),
    Column("proposer_kind_cd", String(32)),
    Column("committee", String(120)),
    Column("committee_id", String(32)),
    Column("end_date", Date, index=True),
    Column("link", Text),
    Column("proposer", Text),
    Column("raw", JSON),
    Column("created_at", DateTime, nullable=False),
    Column("updated_at", DateTime, nullable=False),
)


def normalize_notice(row: dict[str, Any]) -> dict[str, Any] | None:
    """실제 API 응답을 DB 컬럼으로 변환한다."""

    row = {key: clean_value(value) for key, value in row.items()}

    bill_id = row.get("BILL_ID")
    title = row.get("BILL_NAME")

    if not bill_id or not title:
        return None

    now = datetime.now(timezone.utc).replace(tzinfo=None)

    return {
        "bill_id": str(bill_id),
        "bill_no": row.get("BILL_NO"),
        "title": str(title),
        "age": row.get("AGE"),
        "proposer_kind_cd": row.get("PROPOSER_KIND_CD"),
        "committee": row.get("CURR_COMMITTEE"),
        "committee_id": row.get("CURR_COMMITTEE_ID"),
        "end_date": parse_date(row.get("NOTI_ED_DT")),
        "link": row.get("LINK_URL"),
        "proposer": row.get("PROPOSER"),
        "raw": row,
        "created_at": now,
        "updated_at": now,
    }


def fetch_and_save() -> int:
    settings = Settings.from_env()

    if not settings.has_key:
        log.warning("ASSEMBLY_API_KEY가 없어 수집을 중단합니다.")
        return 0

    engine = make_engine(settings.database_url)
    inserted = 0
    updated = 0
    skipped = 0

    try:
        # 기존 프로젝트 DB에 D-05 전용 테이블만 생성
        metadata.create_all(engine, tables=[notices])

        with AssemblyClient(settings) as client:
            with engine.begin() as conn:
                for row in client.iter_rows(
                    SERVICE,
                    page_size=settings.page_size,
                ):
                    item = normalize_notice(row)

                    if item is None:
                        skipped += 1
                        continue

                    existing = conn.execute(
                        select(notices.c.bill_id).where(
                            notices.c.bill_id == item["bill_id"]
                        )
                    ).first()

                    if existing:
                        values = {
                            key: value
                            for key, value in item.items()
                            if key not in ("bill_id", "created_at")
                        }
                        conn.execute(
                            update(notices)
                            .where(notices.c.bill_id == item["bill_id"])
                            .values(**values)
                        )
                        updated += 1
                    else:
                        conn.execute(insert(notices).values(**item))
                        inserted += 1

        log.info(
            "D-05 수집 완료: 신규 %d건, 갱신 %d건, 제외 %d건",
            inserted,
            updated,
            skipped,
        )

        return inserted + updated

    except Exception as exc:
        # 예외 메시지나 요청 URL을 출력하지 않는다.
        log.error("D-05 수집 실패: %s", type(exc).__name__)
        raise

    finally:
        engine.dispose()


if __name__ == "__main__":
    fetch_and_save()
