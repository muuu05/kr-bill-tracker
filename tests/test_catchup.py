"""D-09 노트북용 따라잡기 실행: 무엇을 언제 돌릴지 판단 규칙."""

import importlib.util
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("catchup", ROOT / "scripts" / "catchup.py")
catchup = importlib.util.module_from_spec(_spec)
sys.modules["catchup"] = catchup
_spec.loader.exec_module(catchup)

NOW = datetime(2026, 11, 23, 12, 0)


def test_nothing_due_when_recent():
    last = {"daily": NOW - timedelta(hours=1), "weekly": NOW - timedelta(days=5)}
    assert catchup.due_jobs(last, NOW) == []


def test_daily_due_after_20_hours():
    last = {"daily": NOW - timedelta(hours=21), "weekly": NOW - timedelta(days=1)}
    assert catchup.due_jobs(last, NOW) == ["daily"]


def test_missing_records_run_weekly_first():
    assert catchup.due_jobs({}, NOW) == ["weekly", "daily"]
    last = {"daily": None, "weekly": NOW - timedelta(days=8)}
    assert catchup.due_jobs(last, NOW) == ["weekly", "daily"]


def test_thresholds_are_earlier_than_health():
    # health 는 daily 36시간 · weekly 8일에 오류/경고를 낸다(OPERATIONS.md 3절)
    assert catchup.DUE["daily"] < timedelta(hours=36)
    assert catchup.DUE["weekly"] < timedelta(days=8)


def test_job_error_is_logged_and_next_job_runs(monkeypatch, caplog):
    monkeypatch.setattr(catchup, "last_success", lambda url: {})  # 둘 다 밀림 → weekly, daily
    ran = []

    def fake_run(kind):
        ran.append(kind)
        if kind == "weekly":
            raise OSError("로그 파일을 열 수 없음")
        return 0

    monkeypatch.setattr(catchup, "run_job", fake_run)
    settings = type("S", (), {"database_url": "sqlite://"})()
    assert catchup.check_once(settings) == 1
    assert ran == ["weekly", "daily"]
    assert "weekly 실행 중 오류" in caplog.text


def test_loop_survives_unexpected_error(monkeypatch):
    calls = []

    def boom(settings):
        calls.append(1)
        raise RuntimeError("예상 못 한 오류")

    monkeypatch.setattr(catchup, "check_once", boom)
    monkeypatch.setattr(catchup.time, "sleep", lambda s: None)
    catchup.run_loop(object(), interval=3600, rounds=3)  # 예외가 밖으로 나오지 않고 3번 모두 확인
    assert len(calls) == 3
