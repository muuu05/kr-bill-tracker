from __future__ import annotations

import pytest
from sqlalchemy import func, select

from billtrack import alerts
from billtrack.models import Alert, Bill, Event, Watchlist

from .fake_api import LAW, SCI, FakeAssembly, make_bill, summary_row


def bill(name="일반 법률안", committee=SCI, summary=None) -> Bill:
    return Bill(
        bill_id="PRC_X",
        bill_no="1",
        era="제22대",
        name=name,
        committee=committee,
        summary_text=summary,
        raw={},
        row_hash="h",
    )


def wl(**kw) -> Watchlist:
    return Watchlist(
        name="w",
        keywords=kw.get("k", []),
        exclude_keywords=kw.get("x", []),
        committees=kw.get("c", []),
    )


def test_keyword_in_name_or_summary():
    assert alerts.evaluate(bill("인공지능 기본법"), wl(k=["인공지능"])) == ["키워드: 인공지능"]
    assert alerts.evaluate(bill("가"), wl(k=["개인정보"])) is None
    assert alerts.evaluate(bill("가", summary="개인정보 보호 강화"), wl(k=["개인정보"]))


def test_exclude_wins():
    assert alerts.evaluate(bill("인공지능 지원"), wl(k=["인공지능"], x=["지원"])) is None


def test_committee_only_and_and_semantics():
    assert alerts.evaluate(bill(), wl(c=["과학기술"])) == [f"소관위: {SCI}"]
    assert alerts.evaluate(bill(committee=LAW), wl(c=["과학기술"])) is None
    assert alerts.evaluate(bill("AI 법", committee=LAW), wl(k=["AI"], c=["과학기술"])) is None
    both = alerts.evaluate(bill("AI 법"), wl(k=["AI"], c=["과학기술"]))
    assert both == ["키워드: AI", f"소관위: {SCI}"]


def test_empty_watchlist_matches_nothing():
    assert alerts.evaluate(bill(), wl()) is None
    assert alerts.evaluate(bill(), wl(k=["  "])) is None


def test_ascii_keywords_respect_word_boundary():
    assert alerts.evaluate(bill("maintain act"), wl(k=["AI"])) is None
    assert alerts.evaluate(bill("AI 기본법"), wl(k=["ai"]))
    assert alerts.evaluate(bill("생성형AI 규제"), wl(k=["AI"]))  # 한글에 붙은 AI 는 잡는다


def test_none_committee_is_safe():
    assert alerts.evaluate(bill(committee=None), wl(c=["과학"])) is None


def seeded(make_crawler, settings, sf, **watch):
    bills = [
        make_bill(1, BILL_NAME="인공지능 산업 진흥법"),
        make_bill(2, BILL_NAME="도로교통법 개정"),
    ]
    fake = FakeAssembly(
        bills, {b["BILL_NO"]: [summary_row(b, "개인정보 처리 규정")] for b in bills}
    )
    crawler = make_crawler(settings, fake)
    alerts.add_watchlist(sf, "AI", **watch)
    return crawler


def test_process_events_creates_alerts_once(make_crawler, settings, sf):
    crawler = seeded(make_crawler, settings, sf, keywords=["인공지능"])
    crawler.sync_bills("full")
    assert alerts.process_events(sf) == 1
    assert alerts.process_events(sf) == 0
    with sf() as s:
        assert (
            s.scalar(select(func.count()).select_from(Event).where(Event.alerts_done.is_(False)))
            == 0
        )


def test_summary_event_can_trigger_new_alert(make_crawler, settings, sf):
    crawler = seeded(make_crawler, settings, sf, keywords=["개인정보"])
    crawler.sync_bills("full")
    assert alerts.process_events(sf) == 0  # 법안명에는 없음
    crawler.fetch_summaries()
    assert alerts.process_events(sf) == 2  # 제안이유가 생기자 두 건 모두 해당


def test_inactive_watchlist_ignored(make_crawler, settings, sf):
    crawler = seeded(make_crawler, settings, sf, keywords=["인공지능"])
    with sf.begin() as s:
        s.scalars(select(Watchlist)).one().active = False
    crawler.sync_bills("full")
    assert alerts.process_events(sf) == 0


def test_digest_and_mark_delivered(make_crawler, settings, sf):
    crawler = seeded(make_crawler, settings, sf, keywords=["인공지능"])
    crawler.sync_bills("full")
    alerts.process_events(sf)
    text = alerts.render_digest(sf)
    assert "## AI (1건)" in text and "인공지능 산업 진흥법" in text and "신규 접수" in text
    assert "open.assembly.go.kr" in text
    assert alerts.render_digest(sf, mark_delivered=True) == text
    assert alerts.render_digest(sf) == ""
    with sf() as s:
        assert (
            s.scalar(select(func.count()).select_from(Alert).where(Alert.delivered_at.is_not(None)))
            == 1
        )


def test_digest_describes_changes(make_crawler, settings, sf):
    fake = FakeAssembly([make_bill(1, BILL_NAME="인공지능 법")])
    crawler = make_crawler(settings, fake)
    alerts.add_watchlist(sf, "AI", keywords=["인공지능"])
    crawler.sync_bills("full")
    alerts.process_events(sf)
    fake.bills[0]["SYNTH_STATUS"] = "본회의 의결"
    crawler.sync_bills("full")
    alerts.process_events(sf)
    text = alerts.render_digest(sf)
    assert "SYNTH_STATUS: 접수 → 본회의 의결" in text


def test_add_watchlist_validation(sf):
    with pytest.raises(ValueError):
        alerts.add_watchlist(sf, "빈 조건")
    alerts.add_watchlist(sf, "a", keywords=["x"])
    with pytest.raises(ValueError):
        alerts.add_watchlist(sf, "a", keywords=["y"])
