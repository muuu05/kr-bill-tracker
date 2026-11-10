"""Tests for D-03 summary coverage statistics."""

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from billtrack.models import Base, Bill
from scripts.check_d03 import calculate_stats


def test_calculate_stats_with_in_memory_db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)

    from datetime import datetime

    with Session(engine) as session:
        bills = [
            Bill(
                bill_id=f"TEST{i}",
                bill_no=str(i),
                era="TEST",
                name=f"Test bill {i}",
                raw={},
                row_hash=f"test-hash-{i}",
                summary_checked_at=datetime(2026, 1, 1) if i <= 3 else None,
                summary_text=(
                    "Valid summary" if i == 1
                    else "Contains ？ character" if i == 2
                    else None
                ),
            )
            for i in range(1, 6)
        ]
        session.add_all(bills)
        session.commit()

        rows = session.execute(
            select(Bill.summary_checked_at, Bill.summary_text)
            .where(Bill.era == "TEST")
        ).all()

    stats = {
        label: (count, percent)
        for label, count, percent in calculate_stats(rows)
    }

    assert stats["Total bills"] == (5, 100.0)
    assert stats["Checked bills"] == (3, 60.0)
    assert stats["Summary available"] == (2, 66.67)
    assert stats["Summary unavailable"] == (1, 33.33)
    assert stats["Unchecked bills"] == (2, 40.0)
    assert stats["Broken characters"] == (1, 33.33)


