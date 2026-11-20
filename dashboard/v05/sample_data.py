
from datetime import date


def get_sample_notices() -> list[dict]:
    """Return sample legislative notices for dashboard preview."""
    return [
        {
            "bill_id": "SAMPLE-001",
            "title": "주택 임대차보호법 일부개정법률안",
            "committee": "법제사법위원회",
            "end_date": date(2026, 11, 19),
            "link": "https://example.com/bill/1",
        },
        {
            "bill_id": "SAMPLE-002",
            "title": "환경정책 기본법 일부개정법률안",
            "committee": "환경노동위원회",
            "end_date": date(2026, 11, 20),
            "link": "https://example.com/bill/2",
        },
        {
            "bill_id": "SAMPLE-003",
            "title": "근로기준법 일부개정법률안",
            "committee": "환경노동위원회",
            "end_date": date(2026, 11, 22),
            "link": "https://example.com/bill/3",
        },
        {
            "bill_id": "SAMPLE-004",
            "title": "개인정보 보호법 일부개정법률안",
            "committee": "정무위원회",
            "end_date": date(2026, 11, 25),
            "link": "https://example.com/bill/4",
        },
        {
            "bill_id": "SAMPLE-005",
            "title": "교육기본법 일부개정법률안",
            "committee": "교육위원회",
            "end_date": None,
            "link": None,
        },
    ]
