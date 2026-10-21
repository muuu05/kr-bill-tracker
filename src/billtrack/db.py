"""엔진·세션 생성 도우미."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from .models import Base

_MEMORY_URLS = {"sqlite://", "sqlite:///:memory:"}


def _dumps(obj: Any) -> str:
    # 한글이 \uXXXX 로 저장되면 DB 에서 직접 볼 때 읽을 수 없으므로 그대로 저장
    return json.dumps(obj, ensure_ascii=False)


def make_engine(url: str) -> Engine:
    kwargs: dict[str, Any] = {"json_serializer": _dumps}
    if url in _MEMORY_URLS:
        # 테스트용: 여러 세션이 같은 메모리 DB 를 보도록 연결을 하나로 공유
        kwargs.update(poolclass=StaticPool, connect_args={"check_same_thread": False})
    elif url.startswith("sqlite:///"):
        path = Path(url.removeprefix("sqlite:///"))
        path.parent.mkdir(parents=True, exist_ok=True)

    engine = create_engine(url, **kwargs)

    if url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def _enable_fk(dbapi_connection: Any, _record: Any) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return engine


def init_db(engine: Engine) -> None:
    Base.metadata.create_all(engine)


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(engine, expire_on_commit=False)
