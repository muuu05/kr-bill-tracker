"""DB 스키마 (SQLAlchemy 2.x).

계층 구조(메달리온 방식의 단순화)
  1) 원본  : bills.raw / bill_versions.raw  — 응답 행을 그대로 보존(공백 정리만 적용)
  2) 정규화: bills 의 핵심 컬럼             — normalize.py 의 매핑으로 채움
  3) 활용  : events / watchlists / alerts   — 변화 감지와 B2B 워치리스트 알림
             companies                   — 기업 프로필(업종·키워드)과 영향 분석
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utcnow() -> datetime:
    """UTC 기준 시각(tzinfo 없음). SQLite 는 tzinfo 를 보존하지 않으므로 전부 naive UTC 로 통일."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class Bill(Base):
    __tablename__ = "bills"

    bill_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    # BILL_NO 는 유일하지 않다(같은 번호에 BILL_ID 접두어만 다른 레코드가 관찰됨) → 기본키 아님
    bill_no: Mapped[str] = mapped_column(String(32), index=True)
    id_prefix: Mapped[str | None] = mapped_column(String(16), index=True)
    era: Mapped[str] = mapped_column(String(16), index=True)

    name: Mapped[str | None] = mapped_column(Text)
    committee: Mapped[str | None] = mapped_column(String(120), index=True)
    proposer_kind: Mapped[str | None] = mapped_column(String(32))
    proposer: Mapped[str | None] = mapped_column(Text)
    proposed_on: Mapped[date | None] = mapped_column(Date)
    promulgated_on: Mapped[date | None] = mapped_column(Date)
    proc_result: Mapped[str | None] = mapped_column(String(120))

    raw: Mapped[dict[str, Any]] = mapped_column(JSON)
    row_hash: Mapped[str] = mapped_column(String(64))

    summary_text: Mapped[str | None] = mapped_column(Text)
    summary_hash: Mapped[str | None] = mapped_column(String(64))
    summary_attempts: Mapped[int] = mapped_column(Integer, default=0)
    summary_checked_at: Mapped[datetime | None] = mapped_column(DateTime)

    first_seen_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class BillVersion(Base):
    """원본 행의 변경 이력(추가만 한다)."""

    __tablename__ = "bill_versions"
    __table_args__ = (Index("ix_bill_versions_bill_seen", "bill_id", "seen_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bill_id: Mapped[str] = mapped_column(ForeignKey("bills.bill_id"))
    row_hash: Mapped[str] = mapped_column(String(64))
    raw: Mapped[dict[str, Any]] = mapped_column(JSON)
    seen_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Event(Base):
    """'무슨 일이 있었는가' 기록. 알림은 이 이벤트를 소비해서 만든다."""

    __tablename__ = "events"
    __table_args__ = (UniqueConstraint("bill_id", "type", "key", name="uq_event_identity"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bill_id: Mapped[str] = mapped_column(ForeignKey("bills.bill_id"), index=True)
    type: Mapped[str] = mapped_column(String(32))  # NEW_BILL | BILL_CHANGED | SUMMARY_READY
    key: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    alerts_done: Mapped[bool] = mapped_column(Boolean, default=False, index=True)


class Watchlist(Base):
    """B2B 사용자가 '이런 법안이 나오면 알려 달라'고 등록한 조건."""

    __tablename__ = "watchlists"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    keywords: Mapped[list[str]] = mapped_column(JSON, default=list)
    exclude_keywords: Mapped[list[str]] = mapped_column(JSON, default=list)
    committees: Mapped[list[str]] = mapped_column(JSON, default=list)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Company(Base):
    """기업 프로필(작업 D-12): 업종 코드 + 관심 키워드 + 제외어. 영향 보드(V-07)의 기준."""

    __tablename__ = "companies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    sectors: Mapped[list[str]] = mapped_column(JSON, default=list)  # sectors.SECTOR_CODES
    keywords: Mapped[list[str]] = mapped_column(JSON, default=list)
    exclude_keywords: Mapped[list[str]] = mapped_column(JSON, default=list)
    note: Mapped[str | None] = mapped_column(Text)  # 예: "가상 기업(시연용)"
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Alert(Base):
    __tablename__ = "alerts"
    __table_args__ = (UniqueConstraint("watchlist_id", "event_id", name="uq_alert_identity"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    watchlist_id: Mapped[int] = mapped_column(ForeignKey("watchlists.id"), index=True)
    bill_id: Mapped[str] = mapped_column(ForeignKey("bills.bill_id"), index=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id"))
    reason: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime)


class SyncRun(Base):
    """수집 실행 기록(운영 모니터링용: 마지막 성공 시각, 호출 수, 오류)."""

    __tablename__ = "sync_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(32))
    started_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(16), default="running")  # running|ok|partial|error
    calls: Mapped[int] = mapped_column(Integer, default=0)
    rows_seen: Mapped[int] = mapped_column(Integer, default=0)
    new_bills: Mapped[int] = mapped_column(Integer, default=0)
    changed_bills: Mapped[int] = mapped_column(Integer, default=0)
    summaries_filled: Mapped[int] = mapped_column(Integer, default=0)
    alerts_created: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text)


class BillImpact(Base):
    """영향 분석 결과 저장(작업 D-11). 매일 수집 뒤 바뀐 법안만 다시 계산한다.

    input_key 는 (법안 원본 해시, 제안이유 해시, 사전 지문, 분석기 버전)의 해시라서,
    셋 중 하나라도 바뀌면 다시 계산되고 그대로면 건너뛴다.
    """

    __tablename__ = "bill_impacts"

    bill_id: Mapped[str] = mapped_column(ForeignKey("bills.bill_id"), primary_key=True)
    input_key: Mapped[str] = mapped_column(String(64))
    top_sector: Mapped[str | None] = mapped_column(String(32), index=True)
    common_law: Mapped[str | None] = mapped_column(String(16), index=True)
    direction: Mapped[str | None] = mapped_column(String(16))
    urgency: Mapped[float] = mapped_column(default=0.0)
    ended: Mapped[bool] = mapped_column(Boolean, default=False)
    data: Mapped[dict[str, Any]] = mapped_column(JSON)  # Impact.to_dict()
    computed_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class BillImpactSector(Base):
    """법안 × 업종 점수(한 법안이 여러 업종). /bills?sector= 와 /sectors 를 SQL 로 빠르게 세려고 둔다."""

    __tablename__ = "bill_impact_sectors"
    __table_args__ = (Index("ix_impact_sector_code_score", "code", "score"),)

    bill_id: Mapped[str] = mapped_column(ForeignKey("bills.bill_id"), primary_key=True)
    code: Mapped[str] = mapped_column(String(32), primary_key=True)
    score: Mapped[float] = mapped_column(default=0.0)


class BillAiOutput(Base):
    """로컬 요약·영향 대상 추출 결과(A-04 대체, 외부 AI API 사용 안 함). 제안이유가 바뀌면 다시 계산."""

    __tablename__ = "bill_ai_outputs"

    bill_id: Mapped[str] = mapped_column(ForeignKey("bills.bill_id"), primary_key=True)
    input_key: Mapped[str] = mapped_column(String(64))
    method: Mapped[str] = mapped_column(String(32))
    data: Mapped[dict[str, Any]] = mapped_column(JSON)
    computed_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
