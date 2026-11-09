"""D-07 조회 API 테스트. 실제 응답 표본(tests/fixtures/real)을 수집기 경로로 넣고 API 로 읽는다."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from billtrack import alerts  # noqa: E402
from billtrack.api import SOURCE, create_app  # noqa: E402
from billtrack.config import Settings  # noqa: E402
from billtrack.crawler import Crawler, SyncStats  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures" / "real"
BILL_21 = "PRC_J2W3C1T2O2K7R1B6H5N9Y1R6B4Z3Q0"  # 농수산물 …(대안), 소관위 처리·본회의 의결 날짜가 있음
BILL_22 = "PRC_60498D6AA0024FF9A442C311BD8AED"  # 조세특례제한법, 접수 단계


def ingest(sf, name: str) -> None:
    rows = json.loads((FIXTURES / name).read_text(encoding="utf-8"))["ALLBILLV2"][1]["row"]
    crawler = Crawler(Settings(database_url="sqlite://", era=rows[0]["ERACO"]), None, sf)
    crawler._ingest_page(rows, SyncStats())


@pytest.fixture
def client(sf):
    ingest(sf, "ALLBILLV2_a949353f.json")  # 제22대 5건
    ingest(sf, "ALLBILLV2_e2d4437d.json")  # 제21대 5건
    return TestClient(create_app(sf))


def test_health_counts_bills(client):
    assert client.get("/health").json() == {"status": "ok", "bills": 10}


def test_list_filters_and_source(client):
    page = client.get("/bills", params={"era": "제21대", "limit": 3}).json()
    assert page["total"] == 5 and len(page["items"]) == 3
    assert page["source"] == SOURCE
    assert all(item["era"] == "제21대" for item in page["items"])

    hits = client.get("/bills", params={"q": "농수산물"}).json()
    assert hits["total"] == 2  # 제21대 대안 1건 + 제22대 1건

    by_committee = client.get("/bills", params={"committee": "문화체육"}).json()
    assert [b["bill_no"] for b in by_committee["items"]] == ["2126707"]


def test_list_orders_newest_first(client):
    items = client.get("/bills", params={"limit": 10}).json()["items"]
    dates = [i["proposed_on"] for i in items]
    assert dates == sorted(dates, reverse=True)


def test_detail_timeline_from_raw_stage_dates(client):
    detail = client.get(f"/bills/{BILL_21}").json()
    steps = {s["label"]: s for s in detail["steps"]}
    assert steps["소관위 처리"]["on"] == "2024-02-01"
    assert steps["소관위 처리"]["result"] == "대안가결"
    assert steps["본회의 의결"]["result"] == "임기만료폐기"
    assert steps["공포"]["done"] is False
    assert detail["link_url"].endswith(BILL_21)
    assert [h["kind"] for h in detail["history"]] == ["NEW_BILL"]


def test_detail_new_bill_has_only_first_step(client):
    steps = client.get(f"/bills/{BILL_22}").json()["steps"]
    assert [s["label"] for s in steps if s["done"]] == ["발의·제출"]
    assert client.get(f"/bills/{BILL_22}").json()["stage"] == "접수"


def test_detail_404(client):
    assert client.get("/bills/NOPE").status_code == 404


def test_preview_uses_alert_rules(client):
    body = {"keywords": ["농수산물"], "exclude_keywords": ["대안"]}
    res = client.post("/watchlists/preview", json=body).json()
    assert res["matched"] == 1  # 대안은 제외어로 빠짐
    assert res["items"][0]["bill"]["era"] == "제22대"
    assert res["items"][0]["reasons"] == ["키워드: 농수산물"]

    committee_only = client.post("/watchlists/preview", json={"committees": ["농림"]}).json()
    assert committee_only["matched"] == 2


def test_preview_requires_condition(client):
    assert client.post("/watchlists/preview", json={"exclude_keywords": ["x"]}).status_code == 422


def test_watchlist_crud_and_alerts(client, sf):
    created = client.post("/watchlists", json={"name": "농업", "keywords": [" 농수산물 ", ""]})
    assert created.status_code == 201
    wl = created.json()
    assert wl["keywords"] == ["농수산물"] and wl["alert_count"] == 0

    assert client.post("/watchlists", json={"name": "농업", "keywords": ["x"]}).status_code == 422

    assert alerts.process_events(sf) == 2  # 신규 접수 이벤트 2건이 이 워치리스트에 걸림
    listed = client.get("/watchlists").json()
    assert listed[0]["alert_count"] == 2
    got = client.get("/alerts", params={"watchlist_id": wl["id"]}).json()
    assert {a["event"] for a in got} == {"신규 접수"}

    assert client.delete(f"/watchlists/{wl['id']}").status_code == 204
    assert client.get("/watchlists").json() == []
    assert client.delete(f"/watchlists/{wl['id']}").status_code == 404
