"""명령줄 진입점: `billtrack <명령>` 또는 `python -m billtrack <명령>`."""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import func, select

from . import alerts, normalize
from .client import (
    ApiError,
    ApiHttpError,
    ApiUnavailable,
    AssemblyClient,
    CallBudgetExceeded,
    MalformedResponse,
    PaginationAnomaly,
)
from .config import Settings
from .crawler import Crawler, RunReport
from .db import init_db, make_engine, make_session_factory
from .impact_store import DEFAULT_DICTIONARY_PATH, recompute
from .models import Alert, Bill, Event, SyncRun, Watchlist, utcnow
from .ops import check_runs, exit_code
from .scheduler import build_scheduler
from .sectors import load_dictionary

log = logging.getLogger("billtrack")

KNOWN_ERRORS = (
    ApiError,
    ApiUnavailable,
    ApiHttpError,
    MalformedResponse,
    PaginationAnomaly,
    CallBudgetExceeded,
    normalize.SchemaMismatch,
    ValueError,
)


def setup_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level, logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    # httpx 는 INFO 로그에 요청 URL(= 인증키 포함)을 남기므로 반드시 낮춘다
    for noisy in ("httpx", "httpcore"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="billtrack", description="국회 법안 수집·추적 파이프라인 (열린국회정보 Open API)"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init-db", help="DB 테이블 생성")

    p = sub.add_parser("inspect", help="실제 응답의 필드명 확인(인증키 필요, 없으면 5건 sample)")
    p.add_argument("service", nargs="?", default="ALLBILLV2")
    p.add_argument("-f", "--filter", action="append", default=[], metavar="KEY=VALUE")
    p.add_argument("--page-size", type=int, default=5)
    p.add_argument("--save", metavar="DIR", help="원본 응답 JSON 을 파일로 저장(테스트 샘플용)")

    p = sub.add_parser("sync", help="법안 목록 수집")
    p.add_argument("--mode", choices=["recent", "committee", "full"], default="recent")
    p.add_argument("--max-pages", type=int)

    p = sub.add_parser("summaries", help="제안이유(BPMBILLSUMMARY) 수집")
    p.add_argument("--limit", type=int)

    sub.add_parser("daily", help="하루치 작업을 한 번 실행(목록→제안이유→알림)")
    sub.add_parser("weekly", help="주간 전체 새로고침을 한 번 실행")
    sub.add_parser("schedule", help="스케줄러를 띄워 정기 실행(프로세스 상주)")

    watch = sub.add_parser("watch", help="워치리스트 관리")
    wsub = watch.add_subparsers(dest="watch_command", required=True)
    add = wsub.add_parser("add", help="워치리스트 추가")
    add.add_argument("name")
    add.add_argument("-k", "--keyword", action="append", default=[], help="포함 키워드(여러 번)")
    add.add_argument("-x", "--exclude", action="append", default=[], help="제외 키워드(여러 번)")
    add.add_argument("-c", "--committee", action="append", default=[], help="소관위(부분 일치)")
    wsub.add_parser("list", help="워치리스트 목록")
    rm = wsub.add_parser("remove", help="워치리스트 삭제")
    rm.add_argument("name")

    p = sub.add_parser("digest", help="미전달 알림을 Markdown 다이제스트로 출력")
    p.add_argument("--mark-delivered", action="store_true", help="출력한 알림을 전달 완료로 표시")

    sub.add_parser("stats", help="DB 현황")
    sub.add_parser("health", help="정기 실행 점검(멈춤·실패 감지, 문제 있으면 종료 코드 1)")
    p = sub.add_parser("impacts", help="영향 분석 결과 저장·재계산(바뀐 법안만, D-11)")
    p.add_argument("--force", action="store_true", help="전부 다시 계산(사전·분석기를 고쳤을 때)")
    p.add_argument("--era", default=None, help="예: 제22대 (기본: 전체)")
    p = sub.add_parser("local-ai", help="3줄 요약·영향 대상 추출(외부 AI API 없이, A-04 대체)")
    p.add_argument("--force", action="store_true", help="모든 법안 다시 계산")
    return parser


# --------------------------------------------------------------------------- 출력 도우미
def _print_report(report: RunReport) -> None:
    print(
        f"[{report.kind}] 상태={report.status} 호출={report.calls}회 알림생성={report.alerts_created}"
    )
    for mode, s in report.syncs.items():
        print(
            f"  목록({mode}): 페이지 {s.pages}, 행 {s.rows}, 신규 {s.new}, 변경 {s.changed}, "
            f"변화없음 {s.unchanged}, 불량 {s.bad_rows}"
            + (f", 중단={s.stopped}" if s.stopped else "")
        )
    if report.summaries:
        s = report.summaries
        print(
            f"  제안이유: 확인 {s.checked}, 확보 {s.filled}, 없음 {s.missing}, 오류 {s.errors}"
            + (f", 중단={s.stopped}" if s.stopped else "")
        )


def _parse_filters(items: Sequence[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for item in items:
        key, sep, value = item.partition("=")
        if not sep or not key.strip():
            raise ValueError(f"필터는 KEY=VALUE 형식이어야 합니다: {item!r}")
        out[key.strip()] = value.strip()
    return out


def _trim(value: Any, limit: int = 48) -> str:
    text = json.dumps(value, ensure_ascii=False) if not isinstance(value, str) else value
    text = text.replace("\n", " ")
    return text if len(text) <= limit else text[: limit - 1] + "…"


# --------------------------------------------------------------------------- 명령 구현
def cmd_inspect(settings: Settings, args: argparse.Namespace, client: AssemblyClient) -> int:
    filters = _parse_filters(args.filter)
    if args.service == "ALLBILLV2":
        filters.setdefault("ERACO", settings.era)
    page = client.fetch_page(args.service, 1, args.page_size, **filters)

    print(f"서비스: {args.service}  필터: {filters or '없음'}")
    print(f"전체 건수(list_total_count): {page.total}  /  이번 응답 행 수: {len(page.rows)}")
    if not settings.has_key:
        print("※ 인증키가 없어 sample 모드입니다(5건 고정). 필드명 확인용으로만 쓰세요.")
    if not page.rows:
        print("행이 없습니다.")
        return 0

    first = page.rows[0]
    print(f"\n필드 {len(first)}개 (첫 행 예시값):")
    for name, value in first.items():
        mark = " [검증됨]" if name in normalize.VERIFIED_FIELDS else ""
        print(f"  {name:<24}{_trim(value)}{mark}")

    if args.service == "ALLBILLV2":
        print("\n핵심 컬럼 매핑 점검 (normalize.FIELD_CANDIDATES):")
        for item in normalize.field_report(page.rows):
            if item["used"]:
                tag = (
                    "검증됨" if item["verified"] else "후보→확인됨(코드의 VERIFIED_FIELDS 에 추가)"
                )
                print(
                    f"  {item['column']:<15}← {item['used']:<12} {item['filled']}/{item['rows']} {tag}"
                )
            else:
                print(
                    f"  {item['column']:<15}← (없음)  후보 {item['candidates']} "
                    "→ 위 필드 목록을 보고 normalize.FIELD_CANDIDATES 를 고치세요"
                )

    if args.save:
        out_dir = Path(args.save)
        out_dir.mkdir(parents=True, exist_ok=True)
        tag = hashlib.sha256(
            json.dumps([args.service, filters], sort_keys=True).encode()
        ).hexdigest()
        path = out_dir / f"{args.service}_{tag[:8]}.json"
        path.write_text(json.dumps(page.raw, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\n원본 응답 저장: {path}  (인증키는 응답에 포함되지 않습니다)")
    return 0


def cmd_stats(sf: Any) -> int:
    with sf() as session:
        total = session.scalar(select(func.count()).select_from(Bill)) or 0
        with_summary = (
            session.scalar(
                select(func.count()).select_from(Bill).where(Bill.summary_text.is_not(None))
            )
            or 0
        )
        print(f"법안 레코드 {total}건 (제안이유 확보 {with_summary}건)")
        by_prefix = session.execute(
            select(Bill.id_prefix, func.count())
            .group_by(Bill.id_prefix)
            .order_by(func.count().desc())
        ).all()
        if by_prefix:
            print("  BILL_ID 접두어별: " + ", ".join(f"{p or '없음'}={n}" for p, n in by_prefix))
        for kind, n in session.execute(select(Event.type, func.count()).group_by(Event.type)).all():
            print(f"  이벤트 {kind}: {n}")
        pending = session.scalar(
            select(func.count()).select_from(Alert).where(Alert.delivered_at.is_(None))
        )
        done = session.scalar(
            select(func.count()).select_from(Alert).where(Alert.delivered_at.is_not(None))
        )
        print(f"알림: 미전달 {pending or 0}건 / 전달 {done or 0}건")
        runs = session.scalars(select(SyncRun).order_by(SyncRun.id.desc()).limit(3)).all()
        for run in runs:
            print(
                f"  최근 실행 #{run.id} {run.kind} {run.status} 시작 {run.started_at:%Y-%m-%d %H:%M} "
                f"호출 {run.calls} 신규 {run.new_bills} 변경 {run.changed_bills}"
                + (f" 오류: {run.error}" if run.error else "")
            )
    return 0


def cmd_health(sf: Any) -> int:
    with sf() as session:
        runs = session.scalars(select(SyncRun).order_by(SyncRun.id.desc()).limit(200)).all()
        findings = check_runs(runs, utcnow())
    mark = {"error": "[오류]", "warning": "[경고]", "info": "[정상]"}
    for f in findings:
        print(f"{mark[f.level]} {f.message}")
    code = exit_code(findings)
    print("점검 결과: " + ("문제 없음" if code == 0 else "확인 필요"))
    return code


def cmd_watch(args: argparse.Namespace, sf: Any) -> int:
    if args.watch_command == "add":
        watchlist = alerts.add_watchlist(
            sf,
            args.name,
            keywords=args.keyword,
            exclude_keywords=args.exclude,
            committees=args.committee,
        )
        print(f"워치리스트 추가: #{watchlist.id} {watchlist.name}")
        return 0
    if args.watch_command == "remove":
        with sf.begin() as session:
            target = session.scalar(select(Watchlist).where(Watchlist.name == args.name))
            if target is None:
                print(f"없는 워치리스트: {args.name}", file=sys.stderr)
                return 1
            for alert in session.scalars(select(Alert).where(Alert.watchlist_id == target.id)):
                session.delete(alert)
            session.delete(target)
        print(f"삭제: {args.name}")
        return 0
    with sf() as session:
        lists = session.scalars(select(Watchlist).order_by(Watchlist.id)).all()
        if not lists:
            print("등록된 워치리스트가 없습니다. 예: billtrack watch add AI규제 -k 인공지능 -k AI")
        for w in lists:
            state = "사용" if w.active else "중지"
            print(
                f"#{w.id} {w.name} [{state}] 키워드={w.keywords} 제외={w.exclude_keywords} "
                f"소관위={w.committees}"
            )
    return 0


def _refresh_impacts(sf: Any, *, force: bool = False, era: str | None = None) -> bool:
    """영향 분석 결과를 갱신한다. 실패하면 False(daily·weekly 에서는 수집 결과를 지키려고 계속 진행, D-11)."""
    try:
        st = recompute(sf, load_dictionary(DEFAULT_DICTIONARY_PATH), era=era, force=force)
        print(f"영향 분석: 확인 {st.checked}건, 다시 계산 {st.updated}건, 그대로 {st.unchanged}건")
        return True
    except Exception:
        log.exception("영향 분석 재계산 실패(수집 결과는 저장됨)")
        return False


def _refresh_local_ai(sf: Any, *, force: bool = False) -> bool:
    """제안이유가 있는 법안의 3줄 요약·영향 대상을 갱신한다(외부 AI API 호출 없음)."""
    from .local_ai import refresh

    try:
        st = refresh(sf, force=force)
        print(f"요약·영향 대상: 확인 {st.checked}건, 다시 계산 {st.updated}건, 그대로 {st.unchanged}건, 실패 {st.failed}건")
        return st.failed == 0
    except Exception:
        log.exception("요약·영향 대상 계산 실패(수집 결과는 저장됨)")
        return False


def _collect_notices() -> None:
    """D-05 입법예고 수집을 매일·매주 작업에 붙인다(D-09). 실패해도 법안 수집 결과는 그대로 둔다."""
    from .d05_collector import fetch_and_save

    try:
        print(f"입법예고: {fetch_and_save()}건 저장·갱신")
    except Exception as exc:  # 입법예고 실패가 정기 실행 전체를 멈추지 않게
        print(f"입법예고 수집 실패({type(exc).__name__}): 다음 실행 때 다시 시도합니다.")


def _job_runner(settings: Settings, kind: str, transport: httpx.BaseTransport | None) -> RunReport:
    engine = make_engine(settings.database_url)
    try:
        init_db(engine)
        sf = make_session_factory(engine)
        with AssemblyClient(settings, transport=transport) as client:
            crawler = Crawler(settings, client, sf)
            report = crawler.run_daily() if kind == "daily" else crawler.run_weekly()
        if transport is None:  # 실제 실행에서만(테스트의 가짜 API 에는 입법예고 응답이 없다)
            _collect_notices()
        _refresh_impacts(sf)
        _refresh_local_ai(sf)
        return report
    finally:
        engine.dispose()


def main(argv: Sequence[str] | None = None, *, transport: httpx.BaseTransport | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings = Settings.from_env()
    setup_logging(settings.log_level)

    needs_key = {"sync", "summaries", "daily", "weekly", "schedule"}
    if args.command in needs_key and not settings.has_key and transport is None:
        print(
            "ASSEMBLY_API_KEY 가 설정되지 않았습니다. https://open.assembly.go.kr 에서 인증키를 "
            "발급받아 .env 에 넣으세요(약관 제5조: 팀원마다 본인 키).",
            file=sys.stderr,
        )
        return 2

    try:
        if args.command == "schedule":
            scheduler = build_scheduler(
                settings,
                lambda: _print_report(_job_runner(settings, "daily", transport)),
                lambda: _print_report(_job_runner(settings, "weekly", transport)),
            )
            print(
                f"스케줄러 시작: 매일 {settings.schedule_hour:02d}:{settings.schedule_minute:02d}, "
                f"매주 {settings.weekly_full_weekday} {settings.weekly_full_hour:02d}:"
                f"{settings.schedule_minute:02d} ({settings.timezone}). 종료: Ctrl+C"
            )
            try:
                scheduler.start()
            except (KeyboardInterrupt, SystemExit):
                print("스케줄러 종료")
            return 0

        if args.command in ("daily", "weekly"):
            report = _job_runner(settings, args.command, transport)
            _print_report(report)
            return 0

        engine = make_engine(settings.database_url)
        try:
            init_db(engine)
            sf = make_session_factory(engine)

            if args.command == "init-db":
                print(f"DB 준비 완료: {settings.database_url}")
                return 0
            if args.command == "stats":
                return cmd_stats(sf)
            if args.command == "impacts":  # 직접 실행할 때는 실패를 종료 코드로 알린다
                return 0 if _refresh_impacts(sf, force=args.force, era=args.era) else 1
            if args.command == "local-ai":
                return 0 if _refresh_local_ai(sf, force=args.force) else 1
            if args.command == "health":
                return cmd_health(sf)
            if args.command == "watch":
                return cmd_watch(args, sf)
            if args.command == "digest":
                text = alerts.render_digest(sf, mark_delivered=args.mark_delivered)
                print(text or "미전달 알림이 없습니다.")
                return 0

            with AssemblyClient(settings, transport=transport) as client:
                if args.command == "inspect":
                    return cmd_inspect(settings, args, client)
                crawler = Crawler(settings, client, sf)
                if args.command == "sync":
                    s = crawler.sync_bills(args.mode, args.max_pages)
                    print(
                        f"sync[{args.mode}] 페이지 {s.pages}, 행 {s.rows}, 신규 {s.new}, "
                        f"변경 {s.changed}, 변화없음 {s.unchanged}, 불량 {s.bad_rows}"
                        + (f", 중단={s.stopped}" if s.stopped else "")
                    )
                    created = alerts.process_events(sf)
                    print(f"알림 {created}건 생성")
                    return 0
                if args.command == "summaries":
                    s = crawler.fetch_summaries(args.limit)
                    print(
                        f"제안이유: 확인 {s.checked}, 확보 {s.filled}, 없음 {s.missing}, "
                        f"오류 {s.errors}" + (f", 중단={s.stopped}" if s.stopped else "")
                    )
                    created = alerts.process_events(sf)
                    print(f"알림 {created}건 생성")
                    return 0
        finally:
            engine.dispose()
    except KNOWN_ERRORS as exc:
        print(f"오류: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
