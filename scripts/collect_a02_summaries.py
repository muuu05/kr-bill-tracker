"""Collect summaries for selected A-02 candidates only."""

import csv
from pathlib import Path

from sqlalchemy import select

from billtrack.client import (
    ApiError,
    ApiHttpError,
    ApiUnavailable,
    AssemblyClient,
    CallBudgetExceeded,
    MalformedResponse,
    TrafficLimitExceeded,
)
from billtrack.config import Settings
from billtrack.crawler import (
    MAX_CONSECUTIVE_SUMMARY_ERRORS,
    SUMMARY_SERVICE,
    Crawler,
)
from billtrack.db import init_db, make_engine, make_session_factory
from billtrack.models import Bill

CANDIDATES = Path("labels/a02_collection_candidates.csv")


def main():
    settings = Settings.from_env()

    if not settings.has_key:
        raise RuntimeError("OPEN_ASSEMBLY_API_KEY is not configured")

    if not CANDIDATES.is_file():
        raise FileNotFoundError(CANDIDATES)

    with CANDIDATES.open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))

    ids = [row["bill_id"] for row in rows]
    if len(ids) != 100 or len(set(ids)) != 100:
        raise RuntimeError("Expected 100 unique candidate bill IDs")

    engine = make_engine(settings.database_url)

    try:
        init_db(engine)
        sf = make_session_factory(engine)

        with sf() as session:
            bills = session.scalars(
                select(Bill).where(
                    Bill.bill_id.in_(ids),
                    Bill.era == settings.era,
                )
            ).all()

            bill_by_id = {bill.bill_id: bill for bill in bills}
            if len(bill_by_id) != len(ids):
                raise RuntimeError(
                    "Some candidate IDs are missing from the configured DB"
                )

            targets = [
                (bill_id, bill_by_id[bill_id].bill_no)
                for bill_id in ids
                if not (bill_by_id[bill_id].summary_text or "").strip()
            ]

        print(f"Candidates: {len(ids)}")
        print(f"Already collected: {len(ids) - len(targets)}")
        print(f"Need collection: {len(targets)}")

        answer = input("Collect these summaries now? [y/N]: ").strip().lower()
        if answer != "y":
            print("Cancelled. No API requests made.")
            return

        checked = filled = missing = errors = 0
        consecutive_errors = 0

        with AssemblyClient(settings) as client:
            crawler = Crawler(settings, client, sf)

            for bill_id, bill_no in targets:
                try:
                    page = client.fetch_page(
                        SUMMARY_SERVICE, 1, 10, BILL_NO=bill_no
                    )
                except (TrafficLimitExceeded, CallBudgetExceeded) as exc:
                    print(f"Stopped by API limit: {type(exc).__name__}")
                    break
                except (
                    ApiError,
                    ApiUnavailable,
                    ApiHttpError,
                    MalformedResponse,
                ) as exc:
                    errors += 1
                    consecutive_errors += 1
                    print(f"ERROR {bill_no}: {exc}")

                    if consecutive_errors >= MAX_CONSECUTIVE_SUMMARY_ERRORS:
                        print("Stopped after consecutive API errors.")
                        break
                    continue

                consecutive_errors = 0
                checked += 1

                summary = crawler._pick_summary(page.rows, bill_id)
                crawler._store_summary(bill_id, summary)

                if summary:
                    filled += 1
                else:
                    missing += 1

        print(
            f"Result: checked={checked}, filled={filled}, "
            f"missing={missing}, errors={errors}"
        )

    finally:
        engine.dispose()


if __name__ == "__main__":
    main()