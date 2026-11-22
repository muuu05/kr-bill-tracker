
from datetime import date

from dashboard.v05.deadline_calendar import (
    classify_deadline,
    days_remaining,
    sort_by_deadline,
)

TODAY = date(2026, 11, 19)


def test_classify_overdue():
    assert classify_deadline(date(2026, 11, 18), TODAY) == "overdue"


def test_classify_today():
    assert classify_deadline(TODAY, TODAY) == "today"


def test_classify_one_day_left():
    assert classify_deadline(date(2026, 11, 20), TODAY) == "1_day_left"


def test_classify_two_days_left():
    assert classify_deadline(date(2026, 11, 21), TODAY) == "3_days_left"


def test_classify_three_days_left():
    assert classify_deadline(date(2026, 11, 22), TODAY) == "3_days_left"


def test_classify_in_progress():
    assert classify_deadline(date(2026, 11, 25), TODAY) == "in_progress"


def test_classify_unknown():
    assert classify_deadline(None, TODAY) == "unknown"


def test_days_remaining():
    assert days_remaining(date(2026, 11, 22), TODAY) == 3
    assert days_remaining(None, TODAY) is None


def test_sort_by_deadline():
    notices = [
        {"title": "Unknown", "end_date": None},
        {"title": "Later", "end_date": date(2026, 11, 25)},
        {"title": "Earlier", "end_date": date(2026, 11, 20)},
    ]

    result = sort_by_deadline(notices)

    assert [item["title"] for item in result] == [
        "Earlier",
        "Later",
        "Unknown",
    ]
