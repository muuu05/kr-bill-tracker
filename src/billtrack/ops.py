"""정기 실행 점검 (작업 D-09): sync_runs 실행 기록을 보고 수집이 멈췄는지 판단한다.

    billtrack health            # 문제 없으면 종료 코드 0, 경고·오류가 있으면 1

운영 방식(Windows 작업 스케줄러 / cron / `billtrack schedule`)과 상관없이 같은 기록을 본다.
기준(기본값)
  · 마지막 성공한 daily 가 36시간보다 오래됨 → 오류 (하루 한 번 + 여유 12시간)
  · 마지막 성공한 weekly 가 8일보다 오래됨 → 경고
  · 'running' 상태로 6시간 넘게 남은 실행 → 경고 (프로세스가 중간에 죽음)
  · 최근 7일 실패(error) 실행 → 경고, 같은 오류가 3번 이상 → 오류
시각은 DB 에 UTC(naive)로 저장된다(models.utcnow).
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol

OK_STATUSES = ("ok", "partial")


class RunLike(Protocol):
    id: int
    kind: str
    status: str
    started_at: datetime
    finished_at: datetime | None
    error: str | None


@dataclass(frozen=True)
class Finding:
    level: str  # "error" | "warning" | "info"
    message: str


def _ago(delta: timedelta) -> str:
    hours = delta.total_seconds() / 3600
    return f"{hours:.0f}시간 전" if hours < 48 else f"{hours / 24:.1f}일 전"


def check_runs(
    runs: Iterable[RunLike],
    now: datetime,
    *,
    daily_max: timedelta = timedelta(hours=36),
    weekly_max: timedelta = timedelta(days=8),
    stuck_after: timedelta = timedelta(hours=6),
    window: timedelta = timedelta(days=7),
) -> list[Finding]:
    runs = sorted(runs, key=lambda r: r.started_at, reverse=True)
    out: list[Finding] = []
    if not runs:
        return [
            Finding(
                "error",
                "실행 기록이 없습니다. `billtrack daily` 를 한 번 실행하거나 스케줄 등록을 확인하세요.",
            )
        ]

    def last_ok(kind: str) -> RunLike | None:
        return next((r for r in runs if r.kind == kind and r.status in OK_STATUSES), None)

    daily = last_ok("daily")
    if daily is None:
        out.append(Finding("error", "성공한 daily 실행이 없습니다."))
    elif now - daily.started_at > daily_max:
        out.append(
            Finding(
                "error",
                f"마지막 성공 daily 가 {_ago(now - daily.started_at)}입니다(기준 {daily_max}). 스케줄이 멈췄을 수 있습니다.",
            )
        )
    else:
        out.append(
            Finding("info", f"마지막 성공 daily #{daily.id}: {_ago(now - daily.started_at)}")
        )

    weekly = last_ok("weekly")
    if weekly is None:
        out.append(Finding("warning", "성공한 weekly(전체 새로고침) 실행이 없습니다."))
    elif now - weekly.started_at > weekly_max:
        out.append(
            Finding(
                "warning",
                f"마지막 성공 weekly 가 {_ago(now - weekly.started_at)}입니다(기준 {weekly_max}).",
            )
        )
    else:
        out.append(
            Finding("info", f"마지막 성공 weekly #{weekly.id}: {_ago(now - weekly.started_at)}")
        )

    for r in runs:
        if r.status == "running" and now - r.started_at > stuck_after:
            out.append(
                Finding(
                    "warning",
                    f"실행 #{r.id}({r.kind})가 {_ago(now - r.started_at)} 시작 후 끝나지 않았습니다(중간에 종료됐을 수 있음).",
                )
            )

    recent_errors = [r for r in runs if r.status == "error" and now - r.started_at <= window]
    if recent_errors:
        out.append(Finding("warning", f"최근 {window.days}일 실패 실행 {len(recent_errors)}건."))
        for msg, n in Counter((r.error or "(메시지 없음)")[:120] for r in recent_errors).items():
            if n >= 3:
                out.append(Finding("error", f"같은 오류가 {n}번 반복: {msg}"))
    return out


def exit_code(findings: Iterable[Finding]) -> int:
    return 1 if any(f.level in ("error", "warning") for f in findings) else 0
