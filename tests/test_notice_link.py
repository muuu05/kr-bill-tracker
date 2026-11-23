"""D-11 ③④·D-09: 입법예고(D-05) 연결, '이번 주 변동', 정기 실행에 입법예고 수집 붙이기."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import insert

from billtrack import api as api_mod
from billtrack import cli
from billtrack.d05_collector import metadata as notice_metadata
from billtrack.d05_collector import notices
from billtrack.models import Event

from .test_api import ingest

TODAY = date(2026, 11, 18)
TAX_BILL = "PRC_60498D6AA0024FF9A442C311BD8AED"  # 조세특례제한법 일부개정법률안(공통 법률)
COMPANY = {"name": "가상 기업", "sectors": ["TECH"], "keywords": [], "exclude_keywords": []}


@pytest.fixture
def client(sf, monkeypatch):
    ingest(sf, "ALLBILLV2_a949353f.json")
    monkeypatch.setattr(api_mod, "_today", lambda: TODAY)
    c = TestClient(api_mod.create_app(sf))
    c.post("/companies", json=COMPANY)
    return c


def add_notice(sf, bill_id, end):
    with sf() as s:
        engine = s.get_bind()
    notice_metadata.create_all(engine, tables=[notices])
    now = datetime(2026, 11, 1)
    with engine.begin() as conn:
        conn.execute(
            insert(notices).values(
                bill_id=bill_id, title="t", end_date=end, link="https://example.com/opinion",
                created_at=now, updated_at=now,
            )
        )


def tax_item(client):
    page = client.get("/companies/1/impacts").json()
    return next(x for x in page["items"] if x["bill"]["bill_id"] == TAX_BILL)


def test_no_notice_table_means_no_notice(client):
    item = tax_item(client)
    assert item["notice"] is None
    assert item["changed_this_week"] is False


def test_open_notice_is_attached_with_days_left(sf, client):
    add_notice(sf, TAX_BILL, TODAY + timedelta(days=2))
    assert tax_item(client)["notice"] == {
        "end_date": "2026-11-20",
        "days_left": 2,
        "link": "https://example.com/opinion",
    }
    assert client.get(f"/bills/{TAX_BILL}/impact").json()["notice"]["days_left"] == 2
    page = client.get("/companies/1/impacts", params={"limit": 1}).json()
    assert page["metrics"]["관련 법안"] == page["total"]  # 잘라 낸 목록이 아니라 전체 기준
    assert page["metrics"]["의견 제출 가능"] == 1


def test_expired_notice_is_ignored(sf, client):
    add_notice(sf, TAX_BILL, TODAY - timedelta(days=1))
    assert tax_item(client)["notice"] is None


def test_stage_change_this_week(sf, client, monkeypatch):
    with sf.begin() as s:
        s.execute(
            insert(Event).values(
                bill_id=TAX_BILL, type="BILL_CHANGED", key="k1", payload={},
                created_at=datetime(2026, 11, 16), alerts_done=False,
            )
        )
    assert tax_item(client)["changed_this_week"] is True
    monkeypatch.setattr(api_mod, "_today", lambda: TODAY + timedelta(days=30))
    assert tax_item(client)["changed_this_week"] is False


def test_notice_collection_failure_does_not_stop_job(monkeypatch, capsys):
    import billtrack.d05_collector as d05

    def boom():
        raise RuntimeError("network")

    monkeypatch.setattr(d05, "fetch_and_save", boom)
    cli._collect_notices()
    assert "입법예고 수집 실패(RuntimeError)" in capsys.readouterr().out
    monkeypatch.setattr(d05, "fetch_and_save", lambda: 7)
    cli._collect_notices()
    assert "입법예고: 7건" in capsys.readouterr().out


def test_open_notice_raises_priority(sf, client):
    before = tax_item(client)
    add_notice(sf, TAX_BILL, TODAY + timedelta(days=2))
    after = tax_item(client)
    assert after["priority"] == round(after["relevance"] * 0.95, 3) > before["priority"]
    assert "입법예고 의견 제출 마감 D-2" in after["reasons"]


def test_notice_does_not_raise_low_relevance(sf, client, monkeypatch):
    monkeypatch.setattr(api_mod, "NOTICE_MIN_RELEVANCE", 0.99)  # 공통 법률(관련도 0.5)을 '낮음'으로 취급
    before = tax_item(client)
    add_notice(sf, TAX_BILL, TODAY + timedelta(days=2))
    after = tax_item(client)
    assert after["notice"]["days_left"] == 2  # 마감 정보는 그대로 보여 준다
    assert after["priority"] == before["priority"]
    assert not any(r.startswith("입법예고 의견 제출 마감") for r in after["reasons"])
