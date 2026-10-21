from __future__ import annotations

import pytest
from sqlalchemy import func, select

from billtrack.client import PaginationAnomaly
from billtrack.config import Settings
from billtrack.models import Bill, BillVersion, Event, SyncRun
from billtrack.normalize import SchemaMismatch

from .fake_api import LAW, SCI, FakeAssembly, make_bill, summary_row


def count(sf, model, *where):
    with sf() as s:
        return s.scalar(select(func.count()).select_from(model).where(*where))


def mixed(n: int) -> list[dict]:
    return [make_bill(i, committee=SCI if i % 2 == 0 else LAW) for i in range(1, n + 1)]


def test_full_sync_inserts_and_emits(make_crawler, settings, sf):
    fake = FakeAssembly(mixed(25))
    stats = make_crawler(settings, fake).sync_bills("full")
    assert (stats.pages, stats.rows, stats.new) == (3, 25, 25)
    assert count(sf, Bill) == 25 and count(sf, BillVersion) == 25
    assert count(sf, Event, Event.type == "NEW_BILL") == 25


def test_second_sync_is_idempotent(make_crawler, settings, sf):
    fake = FakeAssembly(mixed(25))
    crawler = make_crawler(settings, fake)
    crawler.sync_bills("full")
    stats = crawler.sync_bills("full")
    assert (stats.new, stats.changed, stats.unchanged) == (0, 0, 25)
    assert count(sf, Event) == 25 and count(sf, BillVersion) == 25


def test_change_is_detected_with_field_diff(make_crawler, settings, sf):
    fake = FakeAssembly(mixed(12))
    crawler = make_crawler(settings, fake)
    crawler.sync_bills("full")
    fake.bills[3]["SYNTH_STATUS"] = "본회의 의결"
    stats = crawler.sync_bills("full")
    assert stats.changed == 1
    with sf() as s:
        ev = s.scalars(select(Event).where(Event.type == "BILL_CHANGED")).one()
        assert ev.payload["changed"] == {"SYNTH_STATUS": ["접수", "본회의 의결"]}
        assert s.get(Bill, ev.bill_id).raw["SYNTH_STATUS"] == "본회의 의결"
    assert count(sf, BillVersion) == 13


def test_blank_string_is_not_a_change(make_crawler, settings):
    fake = FakeAssembly([make_bill(1, RGS_CONF_NM=None)])
    crawler = make_crawler(settings, fake)
    crawler.sync_bills("full")
    fake.bills[0]["RGS_CONF_NM"] = " "
    assert crawler.sync_bills("full").changed == 0


def test_gov_prefix_stored_without_events(make_crawler, settings, sf):
    prc = make_bill(1, bill_no=2126700)
    gov = make_bill(1, prefix="GOV", bill_no=2126700, JRCMIT_NM="본회의")
    make_crawler(settings, FakeAssembly([prc, gov])).sync_bills("full")
    with sf() as s:
        rows = s.scalars(select(Bill).order_by(Bill.bill_id)).all()
        assert [(b.id_prefix, b.bill_no) for b in rows] == [("GOV", "2126700"), ("PRC", "2126700")]
        assert [e.bill_id for e in s.scalars(select(Event))] == [prc["BILL_ID"]]


def test_prefix_exclusion_is_configurable(make_crawler, sf):
    s = Settings(
        api_key="TESTKEY-0123456789", request_interval=0, page_size=10, exclude_id_prefixes=()
    )
    gov = make_bill(1, prefix="GOV")
    make_crawler(s, FakeAssembly([gov])).sync_bills("full")
    assert count(sf, Event) == 1


def test_committee_mode_filters(make_crawler, settings, sf):
    fake = FakeAssembly(mixed(20))
    stats = make_crawler(settings, fake).sync_bills("committee")
    assert stats.rows == 10 and fake.params(0)["JRCMIT_NM"] == SCI
    assert count(sf, Bill, Bill.committee == LAW) == 0


def test_committee_mode_needs_setting(make_crawler):
    s = Settings(api_key="TESTKEY-0123456789", request_interval=0, mvp_committee=None)
    with pytest.raises(ValueError):
        make_crawler(s, FakeAssembly()).sync_bills("committee")


def test_unknown_mode(make_crawler, settings):
    with pytest.raises(ValueError):
        make_crawler(settings, FakeAssembly()).sync_bills("weird")


def test_recent_mode_caps_then_catches_up(make_crawler, settings):
    fake = FakeAssembly(mixed(35))
    crawler = make_crawler(settings, fake)
    first = crawler.sync_bills("recent")
    assert first.pages == 3 and first.rows == 30 and first.cap_hit_with_news
    # 이어서 full 로 나머지를 채운 뒤에는 첫 페이지만 보고 멈춘다
    crawler.sync_bills("full")
    before = len(fake.requests)
    again = crawler.sync_bills("recent")
    assert again.pages == 1 and len(fake.requests) - before == 1 and not again.cap_hit_with_news


def test_recent_mode_picks_up_new_bill(make_crawler, settings):
    fake = FakeAssembly(mixed(25))
    crawler = make_crawler(settings, fake)
    crawler.sync_bills("full")
    fake.bills.append(make_bill(99, committee=None))  # 접수 직후: 소관위 없음
    stats = crawler.sync_bills("recent")
    assert stats.new == 1 and stats.pages == 2


def test_new_bill_without_committee_is_kept(make_crawler, settings, sf):
    make_crawler(settings, FakeAssembly([make_bill(1, committee=None)])).sync_bills("recent")
    with sf() as s:
        assert s.scalars(select(Bill)).one().committee is None


def test_traffic_limit_keeps_committed_pages(make_crawler, settings, sf):
    fake = FakeAssembly(mixed(25))
    crawler = make_crawler(settings, fake)
    fake.fail_at(1, "error337")  # 첫 페이지 성공 후 두 번째 요청에서 트래픽 초과
    stats = crawler.sync_bills("full")
    assert stats.stopped == "traffic" and stats.new == 10
    assert count(sf, Bill) == 10


def test_budget_stops(make_crawler, sf):
    s = Settings(
        api_key="TESTKEY-0123456789", request_interval=0, page_size=10, daily_call_budget=2
    )
    stats = make_crawler(s, FakeAssembly(mixed(35))).sync_bills("full")
    assert stats.stopped == "budget" and stats.new == 20


def test_bad_rows_are_skipped(make_crawler, settings, sf):
    broken = {"BILL_NAME": "ID 없음", "ERACO": "제22대", "BILL_NO": "2299999"}
    fake = FakeAssembly([make_bill(1), make_bill(2), broken])
    stats = make_crawler(settings, fake).sync_bills("full")
    assert stats.bad_rows == 1 and stats.new == 2


def test_all_bad_page_raises(make_crawler, settings):
    broken = [{"ERACO": "제22대", "BILL_NO": str(2299000 + i)} for i in range(3)]
    with pytest.raises(SchemaMismatch):
        make_crawler(settings, FakeAssembly(broken)).sync_bills("full")


def test_sample_mode_fails_loudly_and_stores_nothing(make_crawler, sf):
    s = Settings(api_key=None, request_interval=0, page_size=10)
    with pytest.raises(PaginationAnomaly):
        make_crawler(s, FakeAssembly(mixed(30))).sync_bills("full")
    assert count(sf, Bill) == 0


# ---- 제안이유 ---------------------------------------------------------------------
def with_summaries(n: int):
    bills = mixed(n)
    return bills, {
        b["BILL_NO"]: [summary_row(b, f"제안이유 {b['BILL_NO']}  \r\n본문")] for b in bills
    }


def test_summary_picks_matching_bill_id(make_crawler, settings, sf):
    prc = make_bill(1)
    gov = make_bill(1, prefix="GOV", bill_no=int(prc["BILL_NO"]))
    summaries = {
        prc["BILL_NO"]: [summary_row(gov, None), summary_row(prc, "법안 제안이유  \r\n내용")]
    }
    crawler = make_crawler(settings, FakeAssembly([prc, gov], summaries))
    crawler.sync_bills("full")
    stats = crawler.fetch_summaries()
    assert (stats.checked, stats.filled) == (1, 1)  # GOV 는 대상이 아님
    with sf() as s:
        bill = s.get(Bill, prc["BILL_ID"])
        assert bill.summary_text == "법안 제안이유\n내용" and bill.summary_attempts == 1
        assert (
            s.scalars(select(Event).where(Event.type == "SUMMARY_READY")).one().bill_id
            == bill.bill_id
        )


def test_summary_scope_is_mvp_plus_unassigned(make_crawler, settings):
    bills = [make_bill(1, committee=SCI), make_bill(2, committee=LAW), make_bill(3, committee=None)]
    summaries = {b["BILL_NO"]: [summary_row(b, "텍스트")] for b in bills}
    fake = FakeAssembly(bills, summaries)
    crawler = make_crawler(settings, fake)
    crawler.sync_bills("full")
    stats = crawler.fetch_summaries()
    asked = sorted(r.url.params["BILL_NO"] for r in fake.requests if "BILL_NO" in r.url.params)
    assert stats.filled == 2 and asked == [bills[0]["BILL_NO"], bills[2]["BILL_NO"]]


def test_summary_missing_retries_after_window(make_crawler, settings, ticker):
    bills = [make_bill(2)]
    fake = FakeAssembly(bills, {})
    crawler = make_crawler(settings, fake)
    crawler.sync_bills("full")
    assert crawler.fetch_summaries().missing == 1
    assert crawler.fetch_summaries().checked == 0  # 창이 지나기 전에는 다시 묻지 않는다
    ticker.advance(days=4)
    assert crawler.fetch_summaries().checked == 1


def test_summary_limit_newest_first(make_crawler, settings):
    bills, summaries = with_summaries(8)
    fake = FakeAssembly(
        [b for b in bills if b["JRCMIT_NM"] == SCI] + [make_bill(21, committee=SCI)], {}
    )
    fake.summaries = {b["BILL_NO"]: [summary_row(b, "x")] for b in fake.bills}
    crawler = make_crawler(settings, fake)
    crawler.sync_bills("full")
    crawler.fetch_summaries(limit=2)
    asked = [r.url.params["BILL_NO"] for r in fake.requests if "BILL_NO" in r.url.params]
    assert asked == sorted(asked, reverse=True) and len(asked) == 2 and asked[0] == "2200021"


def test_summary_stops_after_consecutive_errors(make_crawler, settings):
    bills = [make_bill(i) for i in range(1, 9)]
    fake = FakeAssembly(bills, {})
    crawler = make_crawler(settings, fake)
    crawler.sync_bills("full")
    fake.queue_failure("http404", 10)
    stats = crawler.fetch_summaries()
    assert stats.errors == 5 and stats.stopped == "errors"


# ---- 하루 실행 ----------------------------------------------------------------------
def test_run_daily_end_to_end(make_crawler, settings, sf):
    from billtrack import alerts

    bills, summaries = with_summaries(12)
    fake = FakeAssembly(bills, summaries)
    alerts.add_watchlist(sf, "테스트", keywords=["법률안 4"])
    report = make_crawler(settings, fake).run_daily()
    assert (
        report.status == "ok" and report.alerts_created >= 1 and report.calls == len(fake.requests)
    )
    with sf() as s:
        run = s.get(SyncRun, report.run_id)
        assert run.status == "ok" and run.new_bills > 0 and run.finished_at is not None


def test_run_daily_records_error(make_crawler, settings, sf):
    broken = [{"ERACO": "제22대", "BILL_NO": str(2299000 + i)} for i in range(3)]
    with pytest.raises(SchemaMismatch):
        make_crawler(settings, FakeAssembly(broken)).run_daily()
    with sf() as s:
        run = s.scalars(select(SyncRun)).one()
        assert run.status == "error" and "SchemaMismatch" in run.error


def test_run_weekly(make_crawler, settings, sf):
    bills, summaries = with_summaries(15)
    report = make_crawler(settings, FakeAssembly(bills, summaries)).run_weekly()
    assert report.status == "ok" and report.syncs["full"].new == 15
