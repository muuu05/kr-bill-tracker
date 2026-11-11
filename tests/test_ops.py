"""D-09 정기 실행 점검 테스트."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from billtrack.cli import main
from billtrack.db import init_db, make_engine, make_session_factory
from billtrack.models import SyncRun, utcnow
from billtrack.ops import check_runs, exit_code

NOW = datetime(2026, 11, 20, 12, 0)


@dataclass
class Run:
    id: int
    kind: str
    status: str
    started_at: datetime
    finished_at: datetime | None = None
    error: str | None = None


def levels(findings):
    return [f.level for f in findings]


def test_no_runs_is_error():
    f = check_runs([], NOW)
    assert levels(f) == ["error"] and exit_code(f) == 1


def test_healthy_when_recent_daily_and_weekly():
    runs = [
        Run(1, "weekly", "ok", NOW - timedelta(days=3)),
        Run(2, "daily", "partial", NOW - timedelta(hours=9)),
    ]
    f = check_runs(runs, NOW)
    assert levels(f) == ["info", "info"] and exit_code(f) == 0


def test_stale_daily_is_error_and_old_weekly_warning():
    runs = [
        Run(1, "weekly", "ok", NOW - timedelta(days=10)),
        Run(2, "daily", "ok", NOW - timedelta(hours=40)),
        Run(3, "daily", "error", NOW - timedelta(hours=10), error="ApiUnavailable"),
    ]
    f = check_runs(runs, NOW)
    msgs = " ".join(x.message for x in f)
    assert "error" in levels(f) and "마지막 성공 daily" in msgs
    assert "weekly" in msgs and "실패 실행 1건" in msgs


def test_stuck_run_and_repeated_error():
    runs = [
        Run(1, "daily", "ok", NOW - timedelta(hours=2)),
        Run(2, "weekly", "ok", NOW - timedelta(days=1)),
    ]
    runs += [
        Run(10 + i, "daily", "error", NOW - timedelta(days=i + 1), error="HTTP 500")
        for i in range(3)
    ]
    runs.append(Run(20, "daily", "running", NOW - timedelta(hours=7)))
    f = check_runs(runs, NOW)
    msgs = [x.message for x in f]
    assert any("끝나지 않았습니다" in m for m in msgs)
    assert any("같은 오류가 3번 반복: HTTP 500" in m for m in msgs)
    assert exit_code(f) == 1


def test_errors_outside_window_ignored():
    runs = [
        Run(1, "daily", "ok", NOW - timedelta(hours=1)),
        Run(2, "weekly", "ok", NOW - timedelta(days=2)),
        Run(3, "daily", "error", NOW - timedelta(days=9), error="old"),
    ]
    assert exit_code(check_runs(runs, NOW)) == 0


def test_cli_health(monkeypatch, tmp_path, capsys):
    url = f"sqlite:///{tmp_path}/h.db"
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.delenv("ASSEMBLY_API_KEY", raising=False)  # 점검에는 인증키가 필요 없다
    assert main(["health"]) == 1
    assert "실행 기록이 없습니다" in capsys.readouterr().out

    engine = make_engine(url)
    init_db(engine)
    sf = make_session_factory(engine)
    with sf.begin() as s:
        s.add(SyncRun(kind="weekly", status="ok", started_at=utcnow() - timedelta(days=1)))
        s.add(SyncRun(kind="daily", status="ok", started_at=utcnow() - timedelta(hours=1)))
    engine.dispose()
    assert main(["health"]) == 0
    assert "문제 없음" in capsys.readouterr().out
