from __future__ import annotations

import json

import pytest

from billtrack.cli import main
from billtrack.config import Settings
from billtrack.scheduler import _guarded, build_scheduler

from .fake_api import VALID_KEY, FakeAssembly, make_bill


# ---- config -------------------------------------------------------------------
@pytest.mark.parametrize(
    "kw",
    [
        {"page_size": 0},
        {"page_size": 1001},
        {"request_interval": -1},
        {"schedule_hour": 24},
        {"weekly_full_weekday": "xyz"},
        {"recent_pages": 0},
        {"weekly_full_hour": 99},
    ],
)
def test_settings_validation(kw):
    with pytest.raises(ValueError):
        Settings(**kw)


def test_from_env(monkeypatch):
    monkeypatch.setenv("MVP_COMMITTEE", "")
    monkeypatch.setenv("EXCLUDE_ID_PREFIXES", "")
    monkeypatch.setenv("PAGE_SIZE", "50")
    monkeypatch.setenv("WEEKLY_FULL_WEEKDAY", "MON")
    s = Settings.from_env()
    assert s.mvp_committee is None and s.exclude_id_prefixes == () and s.page_size == 50
    assert s.weekly_full_weekday == "mon" and not s.has_key


def test_from_env_defaults():
    s = Settings.from_env()
    assert s.mvp_committee == "과학기술정보방송통신위원회" and s.exclude_id_prefixes == ("GOV",)


# ---- scheduler ------------------------------------------------------------------
def test_scheduler_jobs():
    s = Settings(schedule_hour=5, schedule_minute=30, weekly_full_weekday="sat", weekly_full_hour=6)
    sched = build_scheduler(s, lambda: None, lambda: None)
    jobs = {j.id: j for j in sched.get_jobs()}
    assert set(jobs) == {"daily", "weekly"}
    daily, weekly = str(jobs["daily"].trigger), str(jobs["weekly"].trigger)
    assert "hour='5'" in daily and "minute='30'" in daily
    assert "day_of_week='sat'" in weekly and "hour='6'" in weekly
    assert str(jobs["daily"].trigger.timezone) == "Asia/Seoul"
    assert jobs["daily"].max_instances == 1 and jobs["daily"].coalesce


def test_guarded_swallows_errors(caplog):
    def boom():
        raise RuntimeError("x")

    _guarded("t", boom)()
    assert "작업 실패" in caplog.text


# ---- cli -------------------------------------------------------------------------
@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/sub/t.db")
    monkeypatch.setenv("ASSEMBLY_API_KEY", VALID_KEY)
    monkeypatch.setenv("REQUEST_INTERVAL_SEC", "0")
    monkeypatch.setenv("PAGE_SIZE", "10")
    return tmp_path


def test_init_db_creates_file(env, capsys):
    assert main(["init-db"]) == 0
    assert (env / "sub" / "t.db").exists()


def test_watch_flow(env, capsys):
    assert main(["watch", "list"]) == 0
    assert (
        main(["watch", "add", "AI", "-k", "인공지능", "-k", "AI", "-x", "지원", "-c", "과학"]) == 0
    )
    assert main(["watch", "add", "AI", "-k", "x"]) == 1  # 중복
    assert main(["watch", "add", "빈"]) == 1  # 조건 없음
    out = capsys.readouterr().out
    assert "워치리스트 추가" in out
    assert main(["watch", "list"]) == 0 and "인공지능" in capsys.readouterr().out
    assert main(["watch", "remove", "AI"]) == 0
    assert main(["watch", "remove", "AI"]) == 1


def test_sync_requires_key(monkeypatch, env, capsys):
    monkeypatch.delenv("ASSEMBLY_API_KEY")
    assert main(["sync"]) == 2
    assert "ASSEMBLY_API_KEY" in capsys.readouterr().err


def test_sync_stats_digest(env, capsys):
    fake = FakeAssembly([make_bill(i, BILL_NAME=f"인공지능 {i}") for i in range(1, 6)])
    assert main(["watch", "add", "AI", "-k", "인공지능"]) == 0
    assert main(["sync", "--mode", "full"], transport=fake.transport()) == 0
    assert main(["stats"]) == 0
    assert main(["digest", "--mark-delivered"]) == 0
    assert main(["digest"]) == 0
    out = capsys.readouterr().out
    assert "신규 5" in out and "알림 5건 생성" in out and "미전달 알림이 없습니다" in out


def test_inspect_saves_raw_without_key(env, capsys):
    fake = FakeAssembly([make_bill(i) for i in range(1, 4)])
    save = env / "fx"
    assert (
        main(["inspect", "-f", "BILL_NO=2200002", "--save", str(save)], transport=fake.transport())
        == 0
    )
    out = capsys.readouterr().out
    assert "핵심 컬럼 매핑 점검" in out and "BILL_ID" in out
    saved = list(save.glob("ALLBILLV2_*.json"))
    assert len(saved) == 1
    text = saved[0].read_text(encoding="utf-8")
    assert (
        VALID_KEY not in text and json.loads(text)["ALLBILLV2"][1]["row"][0]["BILL_NO"] == "2200002"
    )


def test_bad_filter_is_reported(env, capsys):
    assert main(["inspect", "-f", "oops"], transport=FakeAssembly().transport()) == 1
    assert "KEY=VALUE" in capsys.readouterr().err
