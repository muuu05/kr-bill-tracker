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
