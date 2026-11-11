"""D-03: Summary coverage and data quality statistics."""

import csv
from pathlib import Path

from sqlalchemy import select

from billtrack.config import Settings
from billtrack.db import make_engine
from billtrack.models import Bill

OUTPUT_PATH = Path("docs/d03_summary_stats.csv")


def calculate_stats(rows):
    """Calculate coverage using checked bills as the denominator."""
    total = len(rows)
    checked = sum(checked_at is not None for checked_at, _ in rows)
    filled = sum(
        checked_at is not None and bool(text and text.strip())
        for checked_at, text in rows
    )
    missing = checked - filled
    unchecked = total - checked
    broken = sum(
        checked_at is not None and bool(text and text.strip()) and "？" in text
        for checked_at, text in rows
    )

    def rate(count, denominator):
        return round(count / denominator * 100, 2) if denominator else 0.0

    return [
        ("Total bills", total, 100.0 if total else 0.0),
        ("Checked bills", checked, rate(checked, total)),
        ("Summary available", filled, rate(filled, checked)),
        ("Summary unavailable", missing, rate(missing, checked)),
        ("Unchecked bills", unchecked, rate(unchecked, total)),
        ("Broken characters", broken, rate(broken, checked)),
    ]


def main():
    settings = Settings.from_env()
    engine = make_engine(settings.database_url)

    with engine.connect() as conn:
        rows = conn.execute(
            select(Bill.summary_checked_at, Bill.summary_text)
            .where(Bill.era == settings.era)
        ).all()

    stats = calculate_stats(rows)

    print("\nD-03 Summary Coverage Statistics")
    print("-" * 45)
    print(f"Era: {settings.era}")
    print(f"Database: {settings.database_url}")

    for label, count, percent in stats:
        print(f"{label}: {count} ({percent:.2f}%)")

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)

    with OUTPUT_PATH.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.writer(file)
        writer.writerow(["Metric", "Count", "Rate (%)"])
        writer.writerows(stats)

    print(f"\nCSV saved: {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
