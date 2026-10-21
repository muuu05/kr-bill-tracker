"""APScheduler 3.x 기반 정기 실행.

매일 SCHEDULE_HOUR:SCHEDULE_MINUTE(Asia/Seoul)에 run_daily, 매주 WEEKLY_FULL_WEEKDAY
WEEKLY_FULL_HOUR 시에 run_weekly. 이전 실행이 끝나지 않았으면 겹쳐 실행하지 않는다.

운영 팁: 프로세스를 계속 띄워 두는 대신 OS 의 cron 이나 GitHub Actions 의 schedule 로
`billtrack daily` 를 부르는 방법도 있다(README 참고). 이 모듈은 '한 프로세스가 스스로 돈다'는 형태.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from .config import Settings

log = logging.getLogger(__name__)


def _guarded(name: str, job: Callable[[], object]) -> Callable[[], None]:
    """작업이 예외로 죽어도 스케줄러는 계속 돌도록 감싼다."""

    def run() -> None:
        log.info("작업 시작: %s", name)
        try:
            job()
        except Exception:
            log.exception("작업 실패: %s (다음 일정에 다시 시도)", name)
        else:
            log.info("작업 완료: %s", name)

    return run


def build_scheduler(
    settings: Settings,
    daily_job: Callable[[], object],
    weekly_job: Callable[[], object],
) -> BlockingScheduler:
    scheduler = BlockingScheduler(timezone=settings.timezone)
    common = {"max_instances": 1, "coalesce": True, "misfire_grace_time": 3600}
    scheduler.add_job(
        _guarded("daily", daily_job),
        CronTrigger(
            hour=settings.schedule_hour,
            minute=settings.schedule_minute,
            timezone=settings.timezone,
        ),
        id="daily",
        name="daily sync",
        **common,
    )
    scheduler.add_job(
        _guarded("weekly", weekly_job),
        CronTrigger(
            day_of_week=settings.weekly_full_weekday,
            hour=settings.weekly_full_hour,
            minute=settings.schedule_minute,
            timezone=settings.timezone,
        ),
        id="weekly",
        name="weekly full refresh",
        **common,
    )
    return scheduler
