"""D-11 영향 분석 결과 저장·재계산 테스트. 실제 응답 표본 10건을 수집기 경로로 넣어 쓴다."""

from __future__ import annotations

import pytest
from sqlalchemy import func, select

from billtrack.cli import main
from billtrack.db import init_db, make_engine, make_session_factory
from billtrack.impact_store import ImpactCache, impact_from_dict, recompute
from billtrack.models import Bill, BillImpact, BillImpactSector
from billtrack.sectors import load_dictionary

from .test_api import ingest


@pytest.fixture
def filled(sf):
    ingest(sf, "ALLBILLV2_a949353f.json")  # 제22대 5건
    ingest(sf, "ALLBILLV2_e2d4437d.json")  # 제21대 5건
    return sf


def count(sf, model):
    with sf() as s:
        return s.scalar(select(func.count()).select_from(model))


def test_recompute_stores_then_skips_unchanged(filled):
    d = load_dictionary()
    first = recompute(filled, d)
    assert (first.checked, first.updated, first.unchanged) == (10, 10, 0)
    assert count(filled, BillImpact) == 10
    second = recompute(filled, d)
    assert (second.updated, second.unchanged) == (0, 10)
    assert recompute(filled, d, force=True).updated == 10


def test_changed_bill_or_dictionary_is_recomputed(filled):
    d = load_dictionary()
    recompute(filled, d)
    with filled.begin() as s:
        bill = s.scalars(select(Bill).order_by(Bill.bill_id)).first()
        bill.row_hash = "changed"
    assert recompute(filled, d).updated == 1
    changed = {**d, "새 법률": (("TECH", 1.0),)}
    assert recompute(filled, changed).updated == 10  # 사전이 바뀌면 전부


def test_stored_impact_round_trips_and_cache_uses_it(filled):
    d = load_dictionary()
    recompute(filled, d)
    with filled() as s:
        bills = s.scalars(select(Bill)).all()
        cache = ImpactCache(s, d, bills)
        for b in bills:
            got = cache.get(b)
            row = s.get(BillImpact, b.bill_id)
            assert impact_from_dict(row.data).to_dict() == got.to_dict()
        assert cache.hits == 10
        # 사전이 다르면 저장본을 쓰지 않고 다시 계산한다
        other = ImpactCache(s, {**d, "새 법률": (("TECH", 1.0),)}, bills)
        for b in bills:
            other.get(b)
        assert other.hits == 0


def test_sector_rows_skip_unknown(filled):
    recompute(filled, load_dictionary())
    with filled() as s:
        codes = set(s.scalars(select(BillImpactSector.code)))
    assert "UNKNOWN" not in codes and codes


def test_cli_impacts_command(monkeypatch, tmp_path, capsys):
    url = f"sqlite:///{tmp_path}/cli.db"
    engine = make_engine(url)
    init_db(engine)
    sf = make_session_factory(engine)
    ingest(sf, "ALLBILLV2_a949353f.json")
    engine.dispose()
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.delenv("ASSEMBLY_API_KEY", raising=False)  # 인증키 없이 동작
    assert main(["impacts"]) == 0
    assert "다시 계산 5건" in capsys.readouterr().out
    assert main(["impacts"]) == 0
    assert "그대로 5건" in capsys.readouterr().out


def test_api_same_answers_with_and_without_store(filled):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from billtrack.api import create_app

    client = TestClient(create_app(filled))
    company = client.post(
        "/companies",
        json={"name": "가상 회사", "sectors": ["TECH", "OTHER"], "keywords": ["농수산물"]},
    ).json()

    def snapshot():
        return (
            sorted((s["code"], s["bills"], s["urgent"]) for s in client.get("/sectors").json()),
            [
                b["bill_id"]
                for b in client.get("/bills", params={"sector": "OTHER"}).json()["items"]
            ],
            [
                (i["bill"]["bill_id"], i["priority"], i["group"])
                for i in client.get(
                    f"/companies/{company['id']}/impacts", params={"include_ended": True}
                ).json()["items"]
            ],
        )

    before = snapshot()  # 저장본 없음 → 요청 때 계산
    recompute(filled, load_dictionary())
    after = snapshot()  # 저장본 사용(SQL 집계)
    assert before == after
    assert before[0], "업종 집계가 비어 있으면 안 됨"


def test_bills_sector_filter_validates_code(filled):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from billtrack.api import create_app

    client = TestClient(create_app(filled))
    assert client.get("/bills", params={"sector": "NOPE"}).status_code == 422
    recompute(filled, load_dictionary())
    page = client.get("/bills", params={"sector": "TECH", "min_score": 0.99}).json()
    assert page["total"] == len(page["items"])  # 높은 기준이면 적거나 0건


def test_stale_store_is_not_used_by_sql_paths(filled):
    """리뷰(#31): 저장 뒤 법안이 바뀌었는데 impacts 를 안 돌렸으면 SQL 집계 대신 요청 때 계산해야 한다."""
    from fastapi.testclient import TestClient
    from sqlalchemy import delete, update

    from billtrack.api import create_app

    recompute(filled, load_dictionary())
    client = TestClient(create_app(filled))
    with filled.begin() as s:
        bill_id = s.scalars(select(Bill.bill_id).order_by(Bill.bill_id)).first()
        s.execute(
            update(Bill)
            .where(Bill.bill_id == bill_id)
            .values(name="개인정보 보호법 일부개정법률안", row_hash="changed-after-store")
        )
    stale = (client.get("/sectors").json(), client.get("/bills", params={"sector": "TECH"}).json())
    with filled.begin() as s:  # 저장 결과를 모두 지우면 항상 요청 때 계산한다
        s.execute(delete(BillImpactSector))
        s.execute(delete(BillImpact))
    fresh = (client.get("/sectors").json(), client.get("/bills", params={"sector": "TECH"}).json())
    assert stale == fresh
    assert any(b["bill_id"] == bill_id for b in fresh[1]["items"])


def test_manual_impacts_command_reports_failure(tmp_path, monkeypatch):
    import billtrack.cli as cli_mod

    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'x.db'}")

    def boom(*a, **k):
        raise RuntimeError("x")

    monkeypatch.setattr(cli_mod, "recompute", boom)
    assert main(["init-db"]) == 0
    assert main(["impacts"]) == 1
