"""환경변수 기반 설정. 현재 폴더에 .env 파일이 있으면 python-dotenv 로 읽는다."""

from __future__ import annotations

import os
from dataclasses import dataclass

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # pragma: no cover - dotenv 는 필수 의존성이지만 방어적으로 처리
    pass

MAX_PAGE_SIZE = 1000  # 명세의 오류코드 ERROR-336: 한 번에 최대 1,000건
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def _get(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name)
    if value is None or value.strip() == "":
        return default
    return value.strip()


def _int(name: str, default: int) -> int:
    raw = _get(name)
    return default if raw is None else int(raw)


def _float(name: str, default: float) -> float:
    raw = _get(name)
    return default if raw is None else float(raw)


def _csv(name: str, default: tuple[str, ...]) -> tuple[str, ...]:
    """쉼표 구분 목록. 변수가 아예 없으면 기본값, 비어 있으면 빈 튜플."""
    if name not in os.environ:
        return default
    return tuple(part.strip() for part in os.environ[name].split(",") if part.strip())


@dataclass(frozen=True)
class Settings:
    api_key: str | None = None
    base_url: str = "https://open.assembly.go.kr/portal/openapi"
    database_url: str = "sqlite:///data/billtrack.db"
    era: str = "제22대"
    mvp_committee: str | None = "과학기술정보방송통신위원회"
    page_size: int = 100
    request_interval: float = 0.3
    timeout: float = 20.0
    max_retries: int = 4
    daily_call_budget: int = 20000
    recent_pages: int = 3
    summary_retry_days: int = 3
    summary_batch_limit: int = 200
    # 같은 BILL_NO 로 BILL_ID 접두어(PRC_/GOV_)만 다른 레코드가 관찰됨. 의미는 미확인이라
    # 저장은 하되 이벤트·요약·알림 대상에서는 기본 제외한다(필요하면 환경변수로 변경).
    exclude_id_prefixes: tuple[str, ...] = ("GOV",)
    schedule_hour: int = 3
    schedule_minute: int = 0
    weekly_full_weekday: str = "sun"
    weekly_full_hour: int = 4
    timezone: str = "Asia/Seoul"
    log_level: str = "INFO"

    def __post_init__(self) -> None:
        if not 1 <= self.page_size <= MAX_PAGE_SIZE:
            raise ValueError(f"PAGE_SIZE 는 1~{MAX_PAGE_SIZE} 사이여야 합니다: {self.page_size}")
        if self.request_interval < 0:
            raise ValueError("REQUEST_INTERVAL_SEC 는 0 이상이어야 합니다")
        if self.max_retries < 0 or self.daily_call_budget < 1 or self.recent_pages < 1:
            raise ValueError("MAX_RETRIES/DAILY_CALL_BUDGET/RECENT_PAGES 값이 올바르지 않습니다")
        if not (0 <= self.schedule_hour <= 23 and 0 <= self.schedule_minute <= 59):
            raise ValueError("SCHEDULE_HOUR/MINUTE 범위가 올바르지 않습니다")
        if not 0 <= self.weekly_full_hour <= 23:
            raise ValueError("WEEKLY_FULL_HOUR 범위가 올바르지 않습니다")
        if self.weekly_full_weekday not in WEEKDAYS:
            raise ValueError(f"WEEKLY_FULL_WEEKDAY 는 {WEEKDAYS} 중 하나여야 합니다")

    @property
    def has_key(self) -> bool:
        return bool(self.api_key)

    @classmethod
    def from_env(cls) -> Settings:
        # MVP_COMMITTEE 를 '빈 값'으로 두면 None(위원회 단계 생략). 환경변수가 아예 없으면 기본값.
        committee_set = "MVP_COMMITTEE" in os.environ
        committee = _get("MVP_COMMITTEE")
        return cls(
            api_key=_get("ASSEMBLY_API_KEY"),
            database_url=_get("DATABASE_URL", cls.database_url),
            era=_get("ERACO", cls.era),
            mvp_committee=committee if committee_set else cls.mvp_committee,
            page_size=_int("PAGE_SIZE", cls.page_size),
            request_interval=_float("REQUEST_INTERVAL_SEC", cls.request_interval),
            daily_call_budget=_int("DAILY_CALL_BUDGET", cls.daily_call_budget),
            recent_pages=_int("RECENT_PAGES", cls.recent_pages),
            summary_retry_days=_int("SUMMARY_RETRY_DAYS", cls.summary_retry_days),
            summary_batch_limit=_int("SUMMARY_BATCH_LIMIT", cls.summary_batch_limit),
            exclude_id_prefixes=_csv("EXCLUDE_ID_PREFIXES", cls.exclude_id_prefixes),
            schedule_hour=_int("SCHEDULE_HOUR", cls.schedule_hour),
            schedule_minute=_int("SCHEDULE_MINUTE", cls.schedule_minute),
            weekly_full_weekday=(
                _get("WEEKLY_FULL_WEEKDAY", cls.weekly_full_weekday) or ""
            ).lower(),
            weekly_full_hour=_int("WEEKLY_FULL_HOUR", cls.weekly_full_hour),
            log_level=(_get("LOG_LEVEL", cls.log_level) or "INFO").upper(),
        )
