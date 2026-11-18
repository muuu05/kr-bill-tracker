
from datetime import date, timedelta

import pytest
from sqlalchemy import create_engine, insert, select
from sqlalchemy.orm import sessionmaker

from billtrack.d05_digest import (
    get_notice_alerts,
    metadata,
    notices,
    sent_alerts,
)
from billtrack.models import Base, Watchlist


@pytest.fixture
def db():
    engine = create_engine("sqlite:///:memory:")

    Base.metadata.create_all(engine)
    metadata.create_all(engine)

    Session = sessionmaker(bind=engine)

    yield engine, Session

    engine.dispose()


@pytest.fixture
def watchlist(db):
    engine, Session = db

    with Session.begin() as session:
        session.add(
            Watchlist(
                name="AI",
                keywords=["인공지능"],
                exclude_keywords=[],
                committees=[],
                active=True,
            )
        )

    return engine, Session


def add_notice(engine, bill_id, title, end_date):
    with engine.begin() as conn:
        conn.execute(
            insert(notices).values(
                bill_id=bill_id,
                bill_no="2200001",
                title=title,
                committee="과학기술정보방송통신위원회",
                end_date=end_date,
                link="https://example.com",
                proposer="테스트",
            )
        )


def test_notice_within_three_days_is_included(watchlist):
    engine, Session = watchlist
    today = date(2026, 11, 13)

    for days in range(4):
        add_notice(
            engine,
            f"TEST_{days}",
            f"인공지능 법률안 {days}",
            today + timedelta(days=days),
        )

    result = get_notice_alerts(
        engine,
        Session,
        now=today,
    )

    assert "4건" in result
    assert "D-0" in result
    assert "D-3" in result


def test_notice_outside_range_is_excluded(watchlist):
    engine, Session = watchlist
    today = date(2026, 11, 13)

    add_notice(
        engine,
        "TEST_OLD",
        "인공지능 이전 법률안",
        today - timedelta(days=1),
    )

    add_notice(
        engine,
        "TEST_FUTURE",
        "인공지능 미래 법률안",
        today + timedelta(days=4),
    )

    result = get_notice_alerts(
        engine,
        Session,
        now=today,
    )

    assert result == ""


def test_unrelated_notice_is_excluded(watchlist):
    engine, Session = watchlist
    today = date(2026, 11, 13)

    add_notice(
        engine,
        "TEST_OTHER",
        "도로교통법 개정안",
        today + timedelta(days=2),
    )

    result = get_notice_alerts(
        engine,
        Session,
        now=today,
    )

    assert result == ""


def test_already_delivered_notice_is_not_repeated(watchlist):
    engine, Session = watchlist
    today = date(2026, 11, 13)
    end_date = today + timedelta(days=2)

    add_notice(
        engine,
        "TEST_SENT",
        "인공지능 관련 법률안",
        end_date,
    )

    get_notice_alerts(
        engine,
        Session,
        mark_delivered=True,
        now=today,
    )

    result = get_notice_alerts(
        engine,
        Session,
        now=today,
    )

    assert result == ""

    with engine.connect() as conn:
        records = conn.execute(
            select(sent_alerts)
        ).mappings().all()

    assert len(records) == 1


def test_preview_does_not_mark_delivered(watchlist):
    engine, Session = watchlist
    today = date(2026, 11, 13)

    add_notice(
        engine,
        "TEST_PREVIEW",
        "인공지능 미리보기 법률안",
        today + timedelta(days=1),
    )

    result = get_notice_alerts(
        engine,
        Session,
        now=today,
    )

    assert "인공지능 미리보기 법률안" in result

    with engine.connect() as conn:
        records = conn.execute(
            select(sent_alerts)
        ).mappings().all()

    assert len(records) == 0
