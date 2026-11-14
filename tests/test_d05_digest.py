from datetime import date, timedelta

from billtrack.d05_digest import (
    get_notice_alerts,
    metadata,
    notices,
    sent_alerts,
)
from sqlalchemy import create_engine, insert, select
from sqlalchemy.orm import sessionmaker

from billtrack.models import Base, Watchlist


def setup():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    return engine, Session


def add_notice(engine, bill_id, title, end_date):
    with engine.begin() as conn:
        conn.execute(insert(notices).values(
            bill_id=bill_id,
            bill_no="2200001",
            title=title,
            committee="과학기술정보방송통신위원회",
            end_date=end_date,
            link="https://example.com",
            proposer="테스트",
        ))


def setup_watchlist(Session):
    with Session.begin() as session:
        session.add(Watchlist(
            name="AI",
            keywords=["인공지능"],
            exclude_keywords=[],
            committees=[],
            active=True,
        ))


def test_deadline_range():
    engine, Session = setup()
    setup_watchlist(Session)
    today = date(2026, 11, 13)

    for days in range(4):
        add_notice(
            engine, f"TEST_{days}",
            f"인공지능 법률안 {days}",
            today + timedelta(days=days),
        )

    result = get_notice_alerts(engine, Session, now=today)

    assert "4건" in result
    assert "D-0" in result
    assert "D-3" in result
    engine.dispose()


def test_outside_deadline_range():
    engine, Session = setup()
    setup_watchlist(Session)
    today = date(2026, 11, 13)

    add_notice(engine, "OLD", "인공지능 이전 법률안",
               today - timedelta(days=1))
    add_notice(engine, "FUTURE", "인공지능 미래 법률안",
               today + timedelta(days=4))

    result = get_notice_alerts(engine, Session, now=today)
    assert result == ""
    engine.dispose()


def test_unrelated_notice():
    engine, Session = setup()
    setup_watchlist(Session)
    today = date(2026, 11, 13)

    add_notice(engine, "OTHER", "도로교통법 개정안",
               today + timedelta(days=2))

    result = get_notice_alerts(engine, Session, now=today)
    assert result == ""
    engine.dispose()


def test_no_duplicate_alert():
    engine, Session = setup()
    setup_watchlist(Session)
    today = date(2026, 11, 13)

    add_notice(engine, "SENT", "인공지능 관련 법률안",
               today + timedelta(days=2))

    first = get_notice_alerts(
        engine, Session, mark_delivered=True, now=today
    )
    second = get_notice_alerts(
        engine, Session, now=today
    )

    assert "인공지능 관련 법률안" in first
    assert second == ""

    with engine.connect() as conn:
        records = conn.execute(select(sent_alerts)).all()

    assert len(records) == 1
    engine.dispose()


def test_preview_does_not_mark_delivered():
    engine, Session = setup()
    setup_watchlist(Session)
    today = date(2026, 11, 13)

    add_notice(engine, "PREVIEW", "인공지능 미리보기",
               today + timedelta(days=1))

    result = get_notice_alerts(engine, Session, now=today)

    assert "인공지능 미리보기" in result

    with engine.connect() as conn:
        records = conn.execute(select(sent_alerts)).all()

    assert len(records) == 0
    engine.dispose()
