"""실제 인증키로 돌리는 통합 점검(팀원 각자 1회). 호출 약 8회.

    python scripts/smoke_test.py

확인하는 것: 키 동작, 페이지 크기 적용, 페이지 이동(2페이지가 1페이지와 다른지),
핵심 필드 존재, 제안이유 API 응답, 임시 DB 로 수집→재수집 시 변화 0건(멱등성).
개발 중에는 인증키 없이는 이 부분들을 실제로 확인하지 못했으므로, 처음 한 번 꼭 실행해 보세요.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from billtrack import normalize
from billtrack.client import AssemblyClient
from billtrack.config import Settings
from billtrack.crawler import Crawler
from billtrack.db import init_db, make_engine, make_session_factory

results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> bool:
    results.append((name, ok, detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))
    return ok


def main() -> int:
    base = Settings.from_env()
    if not check("ASSEMBLY_API_KEY 설정됨", base.has_key, "없으면 .env 를 확인"):
        return 1
    settings = Settings(
        **{**base.__dict__, "page_size": 20, "recent_pages": 1, "request_interval": 0.3}
    )

    with AssemblyClient(settings) as client:
        p1 = client.fetch_page("ALLBILLV2", 1, 20, ERACO=settings.era)
        p2 = client.fetch_page("ALLBILLV2", 2, 20, ERACO=settings.era)
        check(
            "1페이지가 pSize(20)만큼 옴",
            len(p1.rows) == 20,
            f"받은 행 {len(p1.rows)}, 전체 {p1.total}",
        )
        check("2페이지가 1페이지와 다름(페이지 이동 동작)", p1.rows != p2.rows and bool(p2.rows))
        check(
            "모든 행에 BILL_ID/BILL_NO 존재",
            all(r.get("BILL_ID") and r.get("BILL_NO") for r in p1.rows),
        )
        print("\n핵심 컬럼 매핑 점검:")
        for item in normalize.field_report(p1.rows):
            print(
                f"  {item['column']:<15} ← {item['used'] or '(없음)'}  {item['filled']}/{item['rows']}"
            )
        print(
            "  → '(없음)'이 있으면 `billtrack inspect` 결과를 보고 normalize.FIELD_CANDIDATES 수정\n"
        )

        target = next((r for r in p1.rows if not str(r["BILL_ID"]).startswith("GOV_")), p1.rows[0])
        s = client.fetch_page("BPMBILLSUMMARY", 1, 10, BILL_NO=target["BILL_NO"])
        check("BPMBILLSUMMARY 응답 구조", s.code in ("INFO-000", "INFO-200"), f"행 {len(s.rows)}")

        with tempfile.TemporaryDirectory() as tmp:
            engine = make_engine(f"sqlite:///{Path(tmp) / 'smoke.db'}")
            init_db(engine)
            crawler = Crawler(settings, client, make_session_factory(engine))
            first = crawler.sync_bills("recent")
            second = crawler.sync_bills("recent")
            check("recent 수집 성공", first.rows > 0 and first.bad_rows == 0, str(first))
            check(
                "재수집 시 신규·변경 0건(멱등)",
                second.new == 0 and second.changed == 0,
                str(second),
            )
            engine.dispose()
        print(f"\n총 호출 {client.calls}회")

    failed = [r for r in results if not r[1]]
    print("\n결과:", "모두 통과" if not failed else f"{len(failed)}건 실패")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
