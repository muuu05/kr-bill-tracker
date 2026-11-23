"""화면 개발·시연용 데모 DB 만들기 (인증키·네트워크 불필요).

    python scripts/seed_demo.py                 # data/demo.db 생성
    python scripts/seed_demo.py --db sqlite:///data/my.db

tests/fixtures/real 의 **실제 ALLBILLV2 응답 표본**(제22대 5건, 제21대 5건)을 수집기와 같은 경로
(normalize → Crawler._ingest_page)로 넣는다. 합성 데이터를 섞지 않는다.
전체 데이터로 보려면 D-02 로 수집한 DB 를 DATABASE_URL 로 지정하면 된다.

데모 워치리스트 하나(키워드 '농수산물')와 가상 기업 프로필 2개(시연용, 실제 기업 아님)를 함께 만든다.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from billtrack import alerts
from billtrack.config import Settings
from billtrack.crawler import Crawler, SyncStats
from billtrack.db import init_db, make_engine, make_session_factory
from billtrack.models import Company

DEMO_COMPANIES = (  # 가상 기업(시연용). 실제 기업이 아니다.
    {
        "name": "가상 AI SaaS 스타트업",
        "sectors": ["TECH"],
        "keywords": ["인공지능", "개인정보", "클라우드"],
        "exclude_keywords": ["방송"],
        "note": "가상 기업(시연용) · 직원 30명",
    },
    {
        "name": "가상 온라인 쇼핑몰",
        "sectors": ["TECH"],  # 첫 고객은 TECH: 같은 업종 안에서 키워드로 순서가 달라지는 것을 보인다
        "keywords": ["전자상거래", "광고", "입점", "소비자"],
        "exclude_keywords": ["방송"],
        "note": "가상 기업(시연용)",
    },
)

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "real"


def load_rows(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return data["ALLBILLV2"][1]["row"]


def seed(database_url: str) -> dict[str, int]:
    engine = make_engine(database_url)
    init_db(engine)
    sf = make_session_factory(engine)
    counts: dict[str, int] = {}
    for path in sorted(FIXTURES.glob("ALLBILLV2_*.json")):
        rows = load_rows(path)
        era = rows[0]["ERACO"] if rows else "제22대"
        crawler = Crawler(Settings(database_url=database_url, era=era), None, sf)  # type: ignore[arg-type]
        stats = SyncStats()
        crawler._ingest_page(rows, stats)
        counts[era] = counts.get(era, 0) + stats.new
    try:
        alerts.add_watchlist(sf, "데모: 농수산물", keywords=["농수산물"])
    except ValueError:
        pass  # 이미 있음
    counts["alerts"] = alerts.process_events(sf)
    with sf.begin() as session:
        for c in DEMO_COMPANIES:
            if not session.query(Company).filter_by(name=c["name"]).first():
                session.add(Company(**c))
                counts["companies"] = counts.get("companies", 0) + 1
    engine.dispose()
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", default="sqlite:///data/demo.db")
    args = parser.parse_args()
    print(seed(args.db))


if __name__ == "__main__":
    main()
