"""조회 API (작업 D-07): 대시보드(V-03 법안 타임라인, V-04 워치리스트)가 DB 대신 이 API 를 호출한다.

실행:
    pip install -e ".[api]"
    uvicorn --factory billtrack.api:create_app_from_env --port 8000
    # 문서(자동 생성): http://127.0.0.1:8000/docs

원칙
  * 읽기 위주. 쓰기는 워치리스트 추가·삭제뿐이다(수집은 CLI/스케줄러 담당).
  * 응답에는 출처(열린국회정보 Open API)를 함께 싣는다(이용약관 제7조, docs/R-06.md).
  * 인증키는 이 API 와 무관하다(수집 단계에서만 쓴다). 응답에 키·URL 원문을 싣지 않는다.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import case, func, inspect, or_, select
from sqlalchemy.orm import Session, sessionmaker

from . import alerts as alert_rules
from .config import Settings
from .d05_collector import notices as notice_table
from .db import init_db, make_engine, make_session_factory
from .impact import Impact, relevance
from .impact_store import ImpactCache, dictionary_fingerprint, input_key
from .impact_view import summary_metrics
from .local_ai import load_outputs
from .models import (
    Alert,
    Bill,
    BillImpact,
    BillImpactSector,
    BillVersion,
    Company,
    Event,
    Watchlist,
)
from .sectors import SECTOR_CODES, LawDictionary, load_dictionary

DICTIONARY_PATH = "dictionaries/law_sector.csv"  # A-10 에서 사람이 검토해 확정한 사전(없으면 시작값만 사용)

SOURCE = "열린국회정보 Open API (https://open.assembly.go.kr)"

# 법안 진행 단계: (원본 필드, 화면 라벨, 결과 필드)
# 필드 이름은 tests/fixtures/real 의 실제 ALLBILLV2 응답에서 확인했다.
# 라벨(회부·상정·처리·의결·이송)은 필드 이름(CMMT·PRSNT·PROC·RSLN·TRSF)과 제21대 표본 값으로 해석한 것으로,
# 공식 명세서의 필드 설명과 대조가 필요하다(docs/API_NOTES.md).
STAGES: tuple[tuple[str, str, str | None], ...] = (
    ("PPSL_DT", "발의·제출", None),
    ("JRCMIT_CMMT_DT", "소관위 회부", None),
    ("JRCMIT_PRSNT_DT", "소관위 상정", None),
    ("JRCMIT_PROC_DT", "소관위 처리", "JRCMIT_PROC_RSLT"),
    ("LAW_CMMT_DT", "법사위 회부", None),
    ("LAW_PRSNT_DT", "법사위 상정", None),
    ("LAW_PROC_DT", "법사위 처리", "LAW_PROC_RSLT"),
    ("RGS_PRSNT_DT", "본회의 상정", None),
    ("RGS_RSLN_DT", "본회의 의결", "RGS_CONF_RSLT"),
    ("GVRN_TRSF_DT", "정부 이송", None),
    ("PROM_DT", "공포", None),
)


# ----------------------------------------------------------------------------- 응답 모델
class BillSummary(BaseModel):
    bill_id: str
    bill_no: str
    era: str
    name: str | None
    committee: str | None
    proposer: str | None
    proposer_kind: str | None
    proposed_on: date | None
    proc_result: str | None
    stage: str | None = Field(description="원본 PROC_STAGE_CD 또는 PASSGUBN")
    has_summary: bool


class BillPage(BaseModel):
    total: int
    items: list[BillSummary]
    source: str = SOURCE


class TimelineStep(BaseModel):
    field: str
    label: str
    on: date | None
    result: str | None
    done: bool


class HistoryItem(BaseModel):
    at: datetime
    kind: str
    label: str
    changed: dict[str, list[Any]] = Field(default_factory=dict)


class BillDetail(BillSummary):
    link_url: str | None
    summary_text: str | None
    steps: list[TimelineStep]
    history: list[HistoryItem]
    raw: dict[str, Any]
    source: str = SOURCE


class WatchlistIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    keywords: list[str] = Field(default_factory=list)
    exclude_keywords: list[str] = Field(default_factory=list)
    committees: list[str] = Field(default_factory=list)


class WatchlistOut(WatchlistIn):
    id: int
    active: bool
    alert_count: int


class PreviewIn(BaseModel):
    keywords: list[str] = Field(default_factory=list)
    exclude_keywords: list[str] = Field(default_factory=list)
    committees: list[str] = Field(default_factory=list)
    limit: int = Field(default=50, ge=1, le=500)


class Match(BaseModel):
    bill: BillSummary
    reasons: list[str]


class PreviewOut(BaseModel):
    scanned: int
    matched: int
    items: list[Match]
    source: str = SOURCE


class AlertOut(BaseModel):
    id: int
    watchlist: str
    bill: BillSummary
    reason: str
    event: str
    created_at: datetime
    delivered_at: datetime | None


class CompanyIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    sectors: list[str] = Field(default_factory=list, description="업종 코드(SECTOR_CODES)")
    keywords: list[str] = Field(default_factory=list)
    exclude_keywords: list[str] = Field(default_factory=list)
    note: str | None = None


class CompanyOut(CompanyIn):
    id: int


class SectorCount(BaseModel):
    code: str
    label: str
    bills: int
    urgent: int = Field(description="진행도 0.6 이상(소관위 처리 이후, 확정에 가까운 법안)")


class CompanyImpact(BaseModel):
    bill: BillSummary
    group: str = Field(description="우리 업종 | 모든 기업 공통")
    relevance: float
    priority: float = Field(description="관련도 × 진행도")
    reasons: list[str]
    keyword_hit: bool = Field(False, description="기업이 등록한 키워드가 법안명·제안이유에 있음(같은 우선순위면 먼저)")
    settled: bool = Field(False, description="공포돼 이미 확정된 법(의견을 낼 단계는 지남)")
    same_law_more: int = Field(0, description="per_law=true 일 때 같은 법률을 고치는 법안이 더 있는 수")
    impact: dict[str, Any]
    notice: dict[str, Any] | None = Field(
        None, description="입법예고 중이면 마감일·남은 일수·의견 제출 링크(D-05 수집 결과, BILL_ID로 연결)"
    )
    changed_this_week: bool = Field(False, description="최근 7일 안에 발의됐거나 진행 단계가 바뀜")
    ai: dict[str, Any] | None = Field(
        None, description="제안이유 3줄 요약·영향 대상(원문 문장 발췌, 외부 AI API 없이 계산). 제안이유가 없으면 null"
    )


class CompanyImpactPage(BaseModel):
    company: CompanyOut
    total: int = Field(description="목록 단위 전체 수(per_law=true 면 법률 수)")
    bills: int = Field(0, description="잘라 내기 전 법안 수(status 적용 후)")
    items: list[CompanyImpact]
    metrics: dict[str, int] = Field(
        default_factory=dict, description="보드 상단 숫자(잘라 내기 전 관련 법안 전체 기준)"
    )
    source: str = SOURCE
    disclaimer: str = Impact.__dataclass_fields__["disclaimer"].default


# ----------------------------------------------------------------------------- 변환 도우미
def _stage(bill: Bill) -> str | None:
    raw = bill.raw or {}
    return raw.get("PROC_STAGE_CD") or raw.get("PASSGUBN")


def to_summary(bill: Bill) -> BillSummary:
    return BillSummary(
        bill_id=bill.bill_id,
        bill_no=bill.bill_no,
        era=bill.era,
        name=bill.name,
        committee=bill.committee,
        proposer=bill.proposer,
        proposer_kind=bill.proposer_kind,
        proposed_on=bill.proposed_on,
        proc_result=bill.proc_result,
        stage=_stage(bill),
        has_summary=bool(bill.summary_text),
    )


def build_steps(raw: dict[str, Any]) -> list[TimelineStep]:
    """원본 행의 단계별 날짜를 순서대로. 날짜가 없는 단계도 '미도달'로 남겨 진행 위치를 보여 준다."""
    from .normalize import parse_date

    steps = []
    for field, label, result_field in STAGES:
        on = parse_date(raw.get(field))
        result = raw.get(result_field) if result_field else None
        steps.append(TimelineStep(field=field, label=label, on=on, result=result, done=on is not None))
    return steps


def build_history(session: Session, bill_id: str) -> list[HistoryItem]:
    """수집기가 남긴 이벤트(신규·변경·제안이유 확보)를 시간순으로."""
    events = session.scalars(
        select(Event).where(Event.bill_id == bill_id).order_by(Event.created_at, Event.id)
    ).all()
    items = [
        HistoryItem(
            at=e.created_at,
            kind=e.type,
            label=alert_rules.EVENT_LABELS.get(e.type, e.type),
            changed=(e.payload or {}).get("changed", {}) if e.type == "BILL_CHANGED" else {},
        )
        for e in events
    ]
    if not items:  # 알림 제외 대상(GOV_ 등)은 이벤트가 없으므로 버전 기록으로 대신 보여 준다
        versions = session.scalars(
            select(BillVersion).where(BillVersion.bill_id == bill_id).order_by(BillVersion.seen_at)
        ).all()
        items = [
            HistoryItem(at=v.seen_at, kind="VERSION", label="수집" if i == 0 else "내용·상태 변경")
            for i, v in enumerate(versions)
        ]
    return items


def _watchlist_out(session: Session, w: Watchlist) -> WatchlistOut:
    count = session.scalar(select(func.count()).select_from(Alert).where(Alert.watchlist_id == w.id))
    return WatchlistOut(
        id=w.id,
        name=w.name,
        keywords=w.keywords or [],
        exclude_keywords=w.exclude_keywords or [],
        committees=w.committees or [],
        active=w.active,
        alert_count=count or 0,
    )


# ----------------------------------------------------------------------------- 앱
def _company_out(c: Company) -> CompanyOut:
    return CompanyOut(
        id=c.id,
        name=c.name,
        sectors=c.sectors or [],
        keywords=c.keywords or [],
        exclude_keywords=c.exclude_keywords or [],
        note=c.note,
    )


def _today() -> date:
    """한국 시간 기준 오늘(테스트에서 바꿔 끼울 수 있게 함수로 둔다)."""
    return datetime.now(ZoneInfo("Asia/Seoul")).date()


def _chunks(ids: list[str], size: int = 900) -> list[list[str]]:
    return [ids[i : i + size] for i in range(0, len(ids), size)]


def open_notices(session: Session, bill_ids: list[str], today: date) -> dict[str, dict[str, Any]]:
    """의견 제출 기간이 남은 입법예고(D-05 legislative_notices)를 BILL_ID 로 찾는다.

    입법예고를 아직 한 번도 수집하지 않았으면(테이블 없음) 빈 결과를 돌려준다.
    """
    if not bill_ids or not inspect(session.get_bind()).has_table(notice_table.name):
        return {}
    out: dict[str, dict[str, Any]] = {}
    for part in _chunks(bill_ids):
        rows = session.execute(
            select(notice_table.c.bill_id, notice_table.c.end_date, notice_table.c.link).where(
                notice_table.c.bill_id.in_(part), notice_table.c.end_date >= today
            )
        )
        for bill_id, end, link in rows:
            out[bill_id] = {"end_date": end.isoformat(), "days_left": (end - today).days, "link": link}
    return out


NOTICE_MIN_RELEVANCE = 0.5  # 관련도 '중간' 이상일 때만 입법예고 마감으로 순위를 올린다


def notice_urgency(days_left: int) -> float:
    """입법예고 의견 제출 마감까지 남은 날로 정한 시급도(진행 단계 시급도보다 높으면 이것을 쓴다)."""
    return 0.95 if days_left <= 3 else 0.85 if days_left <= 7 else 0.7


def changed_recently(session: Session, bills: list[Bill], today: date, days: int = 7) -> set[str]:
    """최근 days 일 안에 발의됐거나 진행 단계가 바뀐(BILL_CHANGED 이벤트) 법안."""
    since = today - timedelta(days=days)
    out = {b.bill_id for b in bills if b.proposed_on and b.proposed_on >= since}
    ids = [b.bill_id for b in bills]
    start = datetime.combine(since, datetime.min.time())
    for part in _chunks(ids):
        out.update(
            session.scalars(
                select(Event.bill_id).where(
                    Event.bill_id.in_(part), Event.type == "BILL_CHANGED", Event.created_at >= start
                )
            )
        )
    return out


def _store_fresh(session: Session, era: str | None, fingerprint: str) -> bool:
    """모든 법안에 저장된 영향 결과가 있고 그 결과가 최신이면 True(그때만 SQL 집계를 쓴다).

    최신 여부는 저장할 때와 같은 입력 키(법안 원본·제안이유 해시, 업종 사전, 분석기 버전)로 확인한다.
    법안이나 사전이 바뀐 뒤 `billtrack impacts` 를 아직 돌리지 않았으면 False → 요청 때 계산(같은 답).
    """
    stmt = select(Bill.row_hash, Bill.summary_hash, BillImpact.input_key).outerjoin(
        BillImpact, BillImpact.bill_id == Bill.bill_id
    )
    if era:
        stmt = stmt.where(Bill.era == era)
    rows = session.execute(stmt).all()
    if not rows:
        return False
    for row_hash, summary_hash, stored in rows:
        if stored is None or stored != input_key(
            _HashOnly(row_hash, summary_hash), fingerprint
        ):
            return False
    return True


class _HashOnly:
    """input_key 가 쓰는 두 필드만 가진 가벼운 객체(Bill 전체를 읽지 않으려고)."""

    __slots__ = ("row_hash", "summary_hash")

    def __init__(self, row_hash: str | None, summary_hash: str | None) -> None:
        self.row_hash, self.summary_hash = row_hash, summary_hash


def create_app(
    session_factory: sessionmaker[Session], dictionary: LawDictionary | None = None
) -> FastAPI:
    dictionary = dictionary if dictionary is not None else load_dictionary()
    fingerprint = dictionary_fingerprint(dictionary)
    app = FastAPI(
        title="kr-bill-tracker API",
        version="0.1.0",
        description=f"법안 조회·워치리스트 API. 데이터 출처: {SOURCE}",
    )

    @app.get("/health")
    def health() -> dict[str, Any]:
        with session_factory() as session:
            bills = session.scalar(select(func.count()).select_from(Bill)) or 0
        return {"status": "ok", "bills": bills}

    @app.get("/bills", response_model=BillPage)
    def list_bills(
        q: str | None = Query(None, description="법안명 부분 일치"),
        committee: str | None = Query(None, description="소관위원회 부분 일치"),
        era: str | None = Query(None, description="예: 제22대"),
        sector: str | None = Query(None, description="업종 코드(예: TECH). 영향 분석 결과로 거른다"),
        min_score: float = Query(0.25, ge=0, le=1, description="sector 와 함께: 최소 업종 점수"),
        limit: int = Query(20, ge=1, le=200),
        offset: int = Query(0, ge=0),
    ) -> BillPage:
        if sector and sector not in SECTOR_CODES:
            raise HTTPException(422, f"알 수 없는 업종 코드: {sector}")
        stmt = select(Bill)
        if q:
            stmt = stmt.where(Bill.name.contains(q.strip()))
        if committee:
            stmt = stmt.where(Bill.committee.contains(committee.strip()))
        if era:
            stmt = stmt.where(Bill.era == era)
        order = (Bill.proposed_on.desc().nulls_last(), Bill.bill_no.desc())
        with session_factory() as session:
            if sector and not _store_fresh(session, era, fingerprint):
                # 저장된 결과가 없거나 일부만 있으면 그 자리에서 계산(작은 DB·베타용)
                cache = ImpactCache(session, dictionary)
                hits = [
                    b
                    for b in session.scalars(stmt.order_by(*order))
                    if any(x.code == sector and x.score >= min_score for x in cache.get(b).sectors)
                ]
                return BillPage(
                    total=len(hits), items=[to_summary(b) for b in hits[offset : offset + limit]]
                )
            if sector:
                stmt = stmt.join(BillImpactSector, BillImpactSector.bill_id == Bill.bill_id).where(
                    BillImpactSector.code == sector, BillImpactSector.score >= min_score
                )
            total = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
            rows = session.scalars(stmt.order_by(*order).limit(limit).offset(offset)).all()
            return BillPage(total=total, items=[to_summary(b) for b in rows])

    @app.get("/bills/{bill_id}", response_model=BillDetail)
    def get_bill(bill_id: str) -> BillDetail:
        with session_factory() as session:
            bill = session.get(Bill, bill_id)
            if bill is None:
                raise HTTPException(404, "법안을 찾을 수 없습니다")
            raw = bill.raw or {}
            return BillDetail(
                **to_summary(bill).model_dump(),
                link_url=raw.get("LINK_URL"),
                summary_text=bill.summary_text,
                steps=build_steps(raw),
                history=build_history(session, bill.bill_id),
                raw=raw,
            )

    @app.get("/watchlists", response_model=list[WatchlistOut])
    def list_watchlists() -> list[WatchlistOut]:
        with session_factory() as session:
            rows = session.scalars(select(Watchlist).order_by(Watchlist.id)).all()
            return [_watchlist_out(session, w) for w in rows]

    @app.post("/watchlists", response_model=WatchlistOut, status_code=201)
    def create_watchlist(body: WatchlistIn) -> WatchlistOut:
        try:
            created = alert_rules.add_watchlist(
                session_factory,
                body.name.strip(),
                keywords=_clean(body.keywords),
                exclude_keywords=_clean(body.exclude_keywords),
                committees=_clean(body.committees),
            )
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        with session_factory() as session:
            return _watchlist_out(session, session.get(Watchlist, created.id))

    @app.delete("/watchlists/{watchlist_id}", status_code=204)
    def delete_watchlist(watchlist_id: int) -> None:
        with session_factory.begin() as session:
            w = session.get(Watchlist, watchlist_id)
            if w is None:
                raise HTTPException(404, "워치리스트를 찾을 수 없습니다")
            for a in session.scalars(select(Alert).where(Alert.watchlist_id == watchlist_id)):
                session.delete(a)
            session.delete(w)

    @app.post("/watchlists/preview", response_model=PreviewOut)
    def preview(body: PreviewIn) -> PreviewOut:
        """저장하지 않고 '이 조건이면 어떤 법안이 걸리는지' 미리 본다(V-04)."""
        probe = Watchlist(
            name="(미리보기)",
            keywords=_clean(body.keywords),
            exclude_keywords=_clean(body.exclude_keywords),
            committees=_clean(body.committees),
        )
        if not probe.keywords and not probe.committees:
            raise HTTPException(422, "키워드 또는 소관위원회 중 하나는 있어야 합니다")
        stmt = select(Bill)
        # DB 에서 후보를 먼저 좁힌다(부분 일치). 최종 판정은 알림과 같은 규칙(alerts.evaluate)으로.
        terms = [*probe.keywords, *probe.committees]
        stmt = stmt.where(
            or_(
                *[Bill.name.contains(t) for t in terms],
                *[Bill.summary_text.contains(t) for t in terms],
                *[Bill.committee.contains(t) for t in terms],
                # 영문 키워드는 대소문자를 가리지 않으므로 후보 단계에서는 넓게 잡는다
                *[func.lower(Bill.name).contains(t.lower()) for t in probe.keywords],
            )
        )
        items: list[Match] = []
        scanned = 0
        with session_factory() as session:
            for bill in session.scalars(
                stmt.order_by(Bill.proposed_on.desc().nulls_last(), Bill.bill_no.desc())
            ):
                scanned += 1
                reasons = alert_rules.evaluate(bill, probe)
                if reasons:
                    items.append(Match(bill=to_summary(bill), reasons=reasons))
        return PreviewOut(scanned=scanned, matched=len(items), items=items[: body.limit])

    @app.get("/alerts", response_model=list[AlertOut])
    def list_alerts(
        watchlist_id: int | None = None,
        undelivered: bool = False,
        limit: int = Query(50, ge=1, le=500),
    ) -> list[AlertOut]:
        stmt = (
            select(Alert, Watchlist, Bill, Event)
            .join(Watchlist, Alert.watchlist_id == Watchlist.id)
            .join(Bill, Alert.bill_id == Bill.bill_id)
            .join(Event, Alert.event_id == Event.id)
        )
        if watchlist_id is not None:
            stmt = stmt.where(Alert.watchlist_id == watchlist_id)
        if undelivered:
            stmt = stmt.where(Alert.delivered_at.is_(None))
        with session_factory() as session:
            rows = session.execute(stmt.order_by(Alert.created_at.desc(), Alert.id.desc()).limit(limit))
            return [
                AlertOut(
                    id=a.id,
                    watchlist=w.name,
                    bill=to_summary(b),
                    reason=a.reason,
                    event=alert_rules.EVENT_LABELS.get(e.type, e.type),
                    created_at=a.created_at,
                    delivered_at=a.delivered_at,
                )
                for a, w, b, e in rows
            ]


    # ------------------------------------------------------------- 영향 분석 v0 (A-11 초안 · D-11 · D-12)
    # D-11: 저장된 결과(bill_impacts)가 최신이면 쓰고, 아니면 요청 때 계산한다.
    @app.get("/bills/{bill_id}/impact")
    def bill_impact(bill_id: str) -> dict[str, Any]:
        with session_factory() as session:
            bill = session.get(Bill, bill_id)
            if bill is None:
                raise HTTPException(404, "법안을 찾을 수 없습니다")
            notice = open_notices(session, [bill_id], _today()).get(bill_id)
            return {
                **ImpactCache(session, dictionary).get(bill).to_dict(),
                "notice": notice,
                "ai": load_outputs(session, [bill_id]).get(bill_id),
                "source": SOURCE,
            }

    @app.get("/sectors", response_model=list[SectorCount])
    def sectors(era: str | None = Query(None, description="예: 제22대")) -> list[SectorCount]:
        counts: dict[str, list[int]] = {code: [0, 0] for code in SECTOR_CODES}
        stmt = select(Bill)
        if era:
            stmt = stmt.where(Bill.era == era)
        with session_factory() as session:
            if _store_fresh(session, era, fingerprint):
                q = (
                    select(
                        BillImpactSector.code,
                        func.count(),
                        func.sum(case((BillImpact.urgency >= 0.6, 1), else_=0)),
                    )
                    .join(BillImpact, BillImpact.bill_id == BillImpactSector.bill_id)
                    .join(Bill, Bill.bill_id == BillImpactSector.bill_id)
                    .group_by(BillImpactSector.code)
                )
                if era:
                    q = q.where(Bill.era == era)
                for code, n, urgent in session.execute(q):
                    if code in counts:
                        counts[code] = [n, int(urgent or 0)]
                # 업종을 판단 못 한 법안(UNKNOWN)은 업종 표에 없으므로 따로 센다
                unknown = (
                    select(func.count(), func.sum(case((BillImpact.urgency >= 0.6, 1), else_=0)))
                    .select_from(BillImpact)
                    .join(Bill, Bill.bill_id == BillImpact.bill_id)
                    .where(BillImpact.top_sector == "UNKNOWN")
                )
                if era:
                    unknown = unknown.where(Bill.era == era)
                n_unknown, urgent_unknown = session.execute(unknown).one()
                counts["UNKNOWN"] = [n_unknown or 0, int(urgent_unknown or 0)]
            else:
                bills = session.scalars(stmt).all()
                cache = ImpactCache(session, dictionary, bills)
                for bill in bills:
                    imp = cache.get(bill)
                    for s in imp.sectors:
                        counts[s.code][0] += 1
                        counts[s.code][1] += imp.urgency["score"] >= 0.6
        return [
            SectorCount(code=c, label=SECTOR_CODES[c], bills=n, urgent=u)
            for c, (n, u) in counts.items()
            if n
        ]

    @app.get("/companies", response_model=list[CompanyOut])
    def list_companies() -> list[CompanyOut]:
        with session_factory() as session:
            return [_company_out(c) for c in session.scalars(select(Company).order_by(Company.id))]

    @app.post("/companies", response_model=CompanyOut, status_code=201)
    def create_company(body: CompanyIn) -> CompanyOut:
        bad = [c for c in body.sectors if c not in SECTOR_CODES]
        if bad:
            raise HTTPException(422, f"알 수 없는 업종 코드: {bad}")
        with session_factory.begin() as session:
            if session.scalar(select(Company).where(Company.name == body.name.strip())):
                raise HTTPException(422, "같은 이름의 기업 프로필이 있습니다")
            c = Company(
                name=body.name.strip(),
                sectors=body.sectors,
                keywords=_clean(body.keywords),
                exclude_keywords=_clean(body.exclude_keywords),
                note=body.note,
            )
            session.add(c)
            session.flush()
            return _company_out(c)

    @app.delete("/companies/{company_id}", status_code=204)
    def delete_company(company_id: int) -> None:
        with session_factory.begin() as session:
            c = session.get(Company, company_id)
            if c is None:
                raise HTTPException(404, "기업 프로필을 찾을 수 없습니다")
            session.delete(c)

    @app.get("/companies/{company_id}/impacts", response_model=CompanyImpactPage)
    def company_impacts(
        company_id: int,
        era: str | None = Query(None, description="예: 제22대"),
        include_ended: bool = Query(False, description="폐기·철회·부결된 법안도 포함"),
        limit: int = Query(30, ge=1, le=200),
        status: Literal["pending", "settled"] | None = Query(
            None, description="pending=공포 전(아직 바뀔 수 있음), settled=공포된 법만. 없으면 전부"
        ),
        per_law: bool = Query(
            False, description="같은 법률을 고치는 법안은 우선순위가 가장 높은 하나만(나머지는 same_law_more)"
        ),
    ) -> CompanyImpactPage:
        with session_factory() as session:
            c = session.get(Company, company_id)
            if c is None:
                raise HTTPException(404, "기업 프로필을 찾을 수 없습니다")
            company = _company_out(c)
            stmt = select(Bill)
            if era:
                stmt = stmt.where(Bill.era == era)
            found: list[CompanyImpact] = []
            bills = session.scalars(stmt).all()
            cache = ImpactCache(session, dictionary, bills)
            for bill in bills:
                text = f"{bill.name or ''} {bill.summary_text or ''}"
                if any(x in (bill.name or "") for x in company.exclude_keywords):
                    continue
                imp = cache.get(bill)
                if not include_ended and imp.urgency["stage"].startswith("종료"):
                    continue
                rel, reasons = relevance(imp, company.sectors, company.keywords, text)
                if rel < 0.3:
                    continue
                found.append(
                    CompanyImpact(
                        bill=to_summary(bill),
                        group="모든 기업 공통" if imp.common_law and not imp.score_for(company.sectors) else "우리 업종",
                        relevance=rel,
                        priority=round(rel * imp.urgency["score"], 3),
                        reasons=reasons,
                        keyword_hit=any(r.startswith("키워드:") for r in reasons),
                        settled=imp.urgency["stage"] == "공포",
                        impact=imp.to_dict(),
                    )
                )
            today = _today()
            ids = [x.bill.bill_id for x in found]
            notices = open_notices(session, ids, today)
            by_id = {b.bill_id: b for b in bills}
            changed = changed_recently(session, [by_id[i] for i in ids], today)
            ai = load_outputs(session, ids)
            for x in found:
                x.notice = notices.get(x.bill.bill_id)
                x.changed_this_week = x.bill.bill_id in changed
                x.ai = ai.get(x.bill.bill_id)
                # 의견 제출 마감이 다가오면 지금 할 수 있는 일이 있으므로 순위를 올린다.
                # 키워드 하나나 위원회 기본값만으로 걸린 법안(관련도 0.3)까지 올리면
                # 관련 낮은 법안이 위를 차지하므로 관련도 '중간' 이상만 올린다(11/23 시연 점검)
                if x.notice and x.relevance >= NOTICE_MIN_RELEVANCE:
                    boost = notice_urgency(x.notice["days_left"])
                    if boost > x.impact["urgency"]["score"]:
                        x.priority = round(x.relevance * boost, 3)
                        x.reasons = [*x.reasons, f"입법예고 의견 제출 마감 D-{x.notice['days_left']}"]
        # 우선순위가 같으면(업종 점수가 비슷한 법안이 많다) 회사가 등록한 키워드가 걸린 법안을 먼저
        found.sort(
            key=lambda x: (x.priority, x.keyword_hit, x.bill.proposed_on or date.min), reverse=True
        )
        metrics = summary_metrics(
            [
                {"impact": x.impact, "notice": x.notice, "changed_this_week": x.changed_this_week}
                for x in found
            ]
        )
        if status:  # 상단 숫자(metrics)는 나누기 전 전체 기준 그대로
            found = [x for x in found if x.settled == (status == "settled")]
        bills = len(found)
        if per_law:  # 잘라 내기(limit) 전에 묶어야 상위 목록이 한 법률로 채워지지 않는다
            first: dict[str, CompanyImpact] = {}
            for x in found:
                key = x.impact.get("law_name") or x.bill.bill_id
                if key in first:
                    first[key].same_law_more += 1
                else:
                    first[key] = x
            found = list(first.values())
        return CompanyImpactPage(
            company=company, total=len(found), bills=bills, items=found[:limit], metrics=metrics
        )

    return app


def _clean(items: list[str]) -> list[str]:
    return [s.strip() for s in items if s and s.strip()]


def create_app_from_env() -> FastAPI:
    """uvicorn --factory 용: .env 의 DATABASE_URL 을 쓴다."""
    settings = Settings.from_env()
    engine = make_engine(settings.database_url)
    init_db(engine)
    return create_app(make_session_factory(engine), load_dictionary(DICTIONARY_PATH))
