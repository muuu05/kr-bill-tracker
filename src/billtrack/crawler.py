"""수집 오케스트레이션: 법안 목록(ALLBILLV2) → 제안이유(BPMBILLSUMMARY) → 이벤트 → 알림.

수집 모드
  recent    최신 접수분만(앞쪽 RECENT_PAGES 페이지). 매일. 목록 기본 정렬이 BILL_NO 내림차순이라는
            관찰(2026-10-14)에 의존한다. 위원회가 아직 배정되지 않은 신규 법안도 잡는다.
  committee MVP 소관위원회(JRCMIT_NM 필터) 전체 새로고침. 이미 접수된 법안의 처리 상태 변화를 따라간다.
  full      해당 대수(ERACO) 전체. 주 1회. 위의 두 방식이 놓친 변화를 따라잡는다.

주의: 위원회 필터만으로 수집하면 접수 직후 JRCMIT_NM 이 비어 있는 신규 법안을 놓친다.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, sessionmaker

from . import alerts, normalize
from .client import (
    ApiError,
    ApiHttpError,
    ApiUnavailable,
    AssemblyClient,
    CallBudgetExceeded,
    MalformedResponse,
    TrafficLimitExceeded,
)
from .config import Settings
from .models import Bill, BillVersion, Event, SyncRun, utcnow

log = logging.getLogger(__name__)

SUMMARY_SERVICE = "BPMBILLSUMMARY"
LIST_SERVICE = "ALLBILLV2"
MAX_CONSECUTIVE_SUMMARY_ERRORS = 5
_IN_CHUNK = 500  # SQLite 의 바인딩 변수 한도를 넘지 않도록 IN 절을 나눠 조회


@dataclass
class SyncStats:
    pages: int = 0
    rows: int = 0
    new: int = 0
    changed: int = 0
    unchanged: int = 0
    bad_rows: int = 0
    stopped: str | None = None  # traffic | budget
    cap_hit_with_news: bool = False  # 페이지 상한에 닿았는데도 마지막 페이지에 신규·변경이 있었음


@dataclass
class SummaryStats:
    checked: int = 0
    filled: int = 0
    missing: int = 0
    errors: int = 0
    stopped: str | None = None  # traffic | budget | errors


@dataclass
class RunReport:
    run_id: int
    kind: str
    status: str
    syncs: dict[str, SyncStats] = field(default_factory=dict)
    summaries: SummaryStats | None = None
    alerts_created: int = 0
    calls: int = 0


class Crawler:
    def __init__(
        self,
        settings: Settings,
        client: AssemblyClient,
        session_factory: sessionmaker[Session],
        *,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self.settings = settings
        self.client = client
        self.sf = session_factory
        self._clock = clock

    # ------------------------------------------------------------------ 목록 수집
    def sync_bills(self, mode: str = "recent", max_pages: int | None = None) -> SyncStats:
        filters: dict[str, Any] = {"ERACO": self.settings.era}
        if mode == "recent":
            max_pages = max_pages or self.settings.recent_pages
        elif mode == "committee":
            if not self.settings.mvp_committee:
                raise ValueError("MVP_COMMITTEE 가 비어 있어 committee 모드를 쓸 수 없습니다")
            filters["JRCMIT_NM"] = self.settings.mvp_committee
        elif mode != "full":
            raise ValueError(f"알 수 없는 모드: {mode} (recent | committee | full)")

        stats = SyncStats()
        try:
            for page in self.client.iter_pages(LIST_SERVICE, max_pages=max_pages, **filters):
                before = (stats.new, stats.changed)
                self._ingest_page(page.rows, stats)
                stats.pages += 1
                news = (stats.new, stats.changed) != before
                if mode == "recent" and not news:
                    break  # 이미 아는 법안만 나오기 시작하면 따라잡은 것
                stats.cap_hit_with_news = bool(max_pages and stats.pages >= max_pages and news)
        except TrafficLimitExceeded:
            stats.stopped = "traffic"
            log.error("트래픽 제한(ERROR-337) — 수집을 멈춥니다")
        except CallBudgetExceeded as exc:
            stats.stopped = "budget"
            log.error("%s", exc)

        if stats.cap_hit_with_news:
            log.warning(
                "recent 모드가 페이지 상한(%s)에 닿았는데도 신규·변경이 계속됩니다. "
                "RECENT_PAGES 를 늘리거나 full 모드를 실행하세요.",
                max_pages,
            )
        log.info("sync[%s] %s", mode, stats)
        return stats

    def _ingest_page(self, rows: list[dict[str, Any]], stats: SyncStats) -> None:
        resolved: list[tuple[dict[str, Any], dict[str, Any]]] = []
        bad = 0
        for raw in rows:
            canon = normalize.canonicalize(raw)
            try:
                resolved.append((canon, normalize.resolve(canon)))
            except normalize.SchemaMismatch as exc:
                bad += 1
                log.warning("필수 필드가 없는 행을 건너뜁니다: %s", exc)
        stats.rows += len(rows)
        stats.bad_rows += bad
        if rows and bad == len(rows):
            raise normalize.SchemaMismatch(
                "페이지의 모든 행에서 BILL_ID/BILL_NO 를 찾지 못했습니다. "
                "`billtrack inspect ALLBILLV2` 로 실제 필드명을 확인하세요."
            )

        with self.sf.begin() as session:
            existing = self._load_existing(session, [core["bill_id"] for _, core in resolved])
            for canon, core in resolved:
                outcome = self._upsert(session, existing, canon, core)
                setattr(stats, outcome, getattr(stats, outcome) + 1)

    @staticmethod
    def _load_existing(session: Session, ids: list[str]) -> dict[str, Bill]:
        found: dict[str, Bill] = {}
        unique = list(dict.fromkeys(ids))
        for start in range(0, len(unique), _IN_CHUNK):
            chunk = unique[start : start + _IN_CHUNK]
            for bill in session.scalars(select(Bill).where(Bill.bill_id.in_(chunk))):
                found[bill.bill_id] = bill
        return found

    def _upsert(
        self,
        session: Session,
        existing: dict[str, Bill],
        canon: dict[str, Any],
        core: dict[str, Any],
    ) -> str:
        now = self._clock()
        digest = normalize.row_hash(canon)
        bill = existing.get(core["bill_id"])

        if bill is None:
            bill = Bill(
                bill_id=core["bill_id"],
                bill_no=core["bill_no"],
                id_prefix=normalize.id_prefix(core["bill_id"]),
                era=self.settings.era,
                raw=canon,
                row_hash=digest,
                summary_attempts=0,
                first_seen_at=now,
                last_seen_at=now,
                updated_at=now,
            )
            self._apply_core(bill, core)
            session.add(bill)
            existing[bill.bill_id] = bill
            session.add(BillVersion(bill_id=bill.bill_id, row_hash=digest, raw=canon, seen_at=now))
            self._emit(
                session,
                bill,
                "NEW_BILL",
                "new",
                {"bill_no": bill.bill_no, "name": bill.name, "committee": bill.committee},
            )
            return "new"

        bill.last_seen_at = now
        if bill.row_hash == digest:
            return "unchanged"

        changed = normalize.diff_fields(bill.raw, canon)
        bill.raw = canon
        bill.row_hash = digest
        bill.updated_at = now
        self._apply_core(bill, core)
        version = BillVersion(bill_id=bill.bill_id, row_hash=digest, raw=canon, seen_at=now)
        session.add(version)
        session.flush()  # version.id 가 필요
        self._emit(session, bill, "BILL_CHANGED", f"v{version.id}", {"changed": changed})
        return "changed"

    @staticmethod
    def _apply_core(bill: Bill, core: dict[str, Any]) -> None:
        bill.bill_no = core["bill_no"]
        bill.name = core["name"]
        bill.committee = core["committee"]
        bill.proposer_kind = core["proposer_kind"]
        bill.proposer = core["proposer"]
        bill.proposed_on = core["proposed_on"]
        bill.promulgated_on = core["promulgated_on"]
        bill.proc_result = core["proc_result"]

    def _emit(
        self, session: Session, bill: Bill, kind: str, key: str, payload: dict[str, Any]
    ) -> None:
        if bill.id_prefix in self.settings.exclude_id_prefixes:
            return  # 저장은 하되 알림 대상에서는 제외(config 참고)
        session.add(
            Event(
                bill_id=bill.bill_id,
                type=kind,
                key=key,
                payload=payload,
                created_at=self._clock(),
            )
        )

    # ------------------------------------------------------------------ 제안이유 수집
    def fetch_summaries(self, limit: int | None = None) -> SummaryStats:
        limit = limit or self.settings.summary_batch_limit
        cutoff = self._clock() - timedelta(days=self.settings.summary_retry_days)

        stmt = select(Bill.bill_id, Bill.bill_no).where(
            Bill.summary_text.is_(None),
            Bill.era == self.settings.era,
            or_(Bill.summary_checked_at.is_(None), Bill.summary_checked_at < cutoff),
        )
        if self.settings.exclude_id_prefixes:
            stmt = stmt.where(
                or_(
                    Bill.id_prefix.is_(None),
                    Bill.id_prefix.not_in(self.settings.exclude_id_prefixes),
                )
            )
        if self.settings.mvp_committee:
            # 접수 직후에는 소관위원회가 비어 있으므로 NULL 도 함께 대상으로 삼는다
            stmt = stmt.where(
                or_(Bill.committee == self.settings.mvp_committee, Bill.committee.is_(None))
            )
        stmt = stmt.order_by(Bill.bill_no.desc()).limit(limit)
        with self.sf() as session:
            targets = session.execute(stmt).all()

        stats = SummaryStats()
        consecutive_errors = 0
        for bill_id, bill_no in targets:
            stats.checked += 1
            try:
                page = self.client.fetch_page(SUMMARY_SERVICE, 1, 10, BILL_NO=bill_no)
            except TrafficLimitExceeded:
                stats.stopped = "traffic"
                break
            except CallBudgetExceeded:
                stats.stopped = "budget"
                break
            except (ApiError, ApiUnavailable, ApiHttpError, MalformedResponse) as exc:
                stats.errors += 1
                consecutive_errors += 1
                log.warning("제안이유 조회 실패 BILL_NO=%s: %s", bill_no, exc)
                if consecutive_errors >= MAX_CONSECUTIVE_SUMMARY_ERRORS:
                    stats.stopped = "errors"
                    break
                continue
            consecutive_errors = 0
            text = self._pick_summary(page.rows, bill_id)
            self._store_summary(bill_id, text)
            if text:
                stats.filled += 1
            else:
                stats.missing += 1
        log.info("summaries %s", stats)
        return stats

    @staticmethod
    def _pick_summary(rows: list[dict[str, Any]], bill_id: str) -> str | None:
        """같은 BILL_NO 로 BILL_ID 가 다른 행이 함께 올 수 있으므로 BILL_ID 가 같은 행만 쓴다."""
        for row in rows:
            if str(row.get("BILL_ID") or "").strip() == bill_id:
                return normalize.clean_summary(row.get("SUMMARY"))
        return None

    def _store_summary(self, bill_id: str, text: str | None) -> None:
        with self.sf.begin() as session:
            bill = session.get(Bill, bill_id)
            if bill is None:  # 조회 도중 사라질 일은 없지만 방어
                return
            bill.summary_checked_at = self._clock()
            bill.summary_attempts = (bill.summary_attempts or 0) + 1
            if text:
                digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
                bill.summary_text = text
                bill.summary_hash = digest
                self._emit(session, bill, "SUMMARY_READY", digest[:32], {"chars": len(text)})

    # ------------------------------------------------------------------ 하루 단위 실행
    def run_daily(self) -> RunReport:
        def body(report: RunReport) -> None:
            report.syncs["recent"] = self.sync_bills("recent")
            if self.settings.mvp_committee:
                report.syncs["committee"] = self.sync_bills("committee")
            report.summaries = self.fetch_summaries()

        return self._run("daily", body)

    def run_weekly(self) -> RunReport:
        def body(report: RunReport) -> None:
            report.syncs["full"] = self.sync_bills("full")
            report.summaries = self.fetch_summaries()

        return self._run("weekly", body)

    def _run(self, kind: str, body: Callable[[RunReport], None]) -> RunReport:
        calls_before = self.client.calls
        with self.sf.begin() as session:
            run = SyncRun(kind=kind, started_at=self._clock())
            session.add(run)
            session.flush()
            report = RunReport(run_id=run.id, kind=kind, status="running")

        error: str | None = None
        try:
            body(report)
            report.alerts_created = alerts.process_events(self.sf)
        except Exception as exc:  # 실행 기록을 남긴 뒤 그대로 다시 던진다
            error = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            report.calls = self.client.calls - calls_before
            stopped = any(s.stopped for s in report.syncs.values()) or bool(
                report.summaries and report.summaries.stopped
            )
            report.status = "error" if error else ("partial" if stopped else "ok")
            with self.sf.begin() as session:
                run = session.get(SyncRun, report.run_id)
                if run is not None:
                    run.finished_at = self._clock()
                    run.status = report.status
                    run.calls = report.calls
                    run.rows_seen = sum(s.rows for s in report.syncs.values())
                    run.new_bills = sum(s.new for s in report.syncs.values())
                    run.changed_bills = sum(s.changed for s in report.syncs.values())
                    run.summaries_filled = report.summaries.filled if report.summaries else 0
                    run.alerts_created = report.alerts_created
                    run.error = error
        return report
