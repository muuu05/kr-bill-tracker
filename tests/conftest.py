from __future__ import annotations

from collections.abc import Callable, Iterator
from datetime import datetime, timedelta

import pytest

from billtrack.client import AssemblyClient
from billtrack.config import Settings
from billtrack.crawler import Crawler
from billtrack.db import init_db, make_engine, make_session_factory

from .fake_api import SCI, VALID_KEY, FakeAssembly

ENV_VARS = [
    "ASSEMBLY_API_KEY",
    "DATABASE_URL",
    "ERACO",
    "MVP_COMMITTEE",
    "PAGE_SIZE",
    "REQUEST_INTERVAL_SEC",
    "DAILY_CALL_BUDGET",
    "RECENT_PAGES",
    "SUMMARY_RETRY_DAYS",
    "SUMMARY_BATCH_LIMIT",
    "EXCLUDE_ID_PREFIXES",
    "SCHEDULE_HOUR",
    "SCHEDULE_MINUTE",
    "WEEKLY_FULL_WEEKDAY",
    "WEEKLY_FULL_HOUR",
    "LOG_LEVEL",
]


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """개발자 PC 의 환경변수·.env 가 테스트에 새어 들어오지 않게 비운다."""
    for name in ENV_VARS:
        monkeypatch.delenv(name, raising=False)


class FakeTime:
    """sleep 이 시계를 앞당기는 가짜 시간. 실제로 잠들지 않는다."""

    def __init__(self) -> None:
        self.now = 1000.0
        self.sleeps: list[float] = []

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


class Ticker:
    """Crawler 용 가짜 UTC 시계."""

    def __init__(self) -> None:
        self.t = datetime(2026, 10, 14, 3, 0, 0)

    def __call__(self) -> datetime:
        return self.t

    def advance(self, **kwargs: float) -> None:
        self.t += timedelta(**kwargs)


@pytest.fixture
def settings() -> Settings:
    return Settings(
        api_key=VALID_KEY,
        database_url="sqlite://",
        mvp_committee=SCI,
        page_size=10,
        request_interval=0.0,
        max_retries=3,
        recent_pages=3,
        summary_retry_days=3,
        summary_batch_limit=50,
    )


@pytest.fixture
def fake_time() -> FakeTime:
    return FakeTime()


@pytest.fixture
def ticker() -> Ticker:
    return Ticker()


@pytest.fixture
def sf() -> Iterator:
    engine = make_engine("sqlite://")
    init_db(engine)
    yield make_session_factory(engine)
    engine.dispose()


@pytest.fixture
def make_client(fake_time: FakeTime) -> Callable[..., AssemblyClient]:
    def factory(settings: Settings, fake: FakeAssembly) -> AssemblyClient:
        return AssemblyClient(
            settings, transport=fake.transport(), sleep=fake_time.sleep, clock=fake_time.clock
        )

    return factory


@pytest.fixture
def make_crawler(sf, ticker: Ticker, make_client) -> Callable[..., Crawler]:
    def factory(settings: Settings, fake: FakeAssembly) -> Crawler:
        return Crawler(settings, make_client(settings, fake), sf, clock=ticker)

    return factory
