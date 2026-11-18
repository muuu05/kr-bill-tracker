from datetime import date

from billtrack.d05_collector import normalize_notice


def test_normalize_notice_maps_real_api_fields():
    row = {
        "BILL_ID": "PRC123456",
        "BILL_NO": "2200123",
        "BILL_NAME": "테스트 법률안",
        "AGE": "22",
        "PROPOSER_KIND_CD": "1",
        "CURR_COMMITTEE": "기획재정위원회",
        "CURR_COMMITTEE_ID": "9700009",
        "NOTI_ED_DT": "20261117",
        "LINK_URL": "https://example.com/bill/123",
        "PROPOSER": "홍길동 의원",
    }

    result = normalize_notice(row)

    assert result is not None
    assert result["bill_id"] == "PRC123456"
    assert result["title"] == "테스트 법률안"
    assert result["committee"] == "기획재정위원회"
    assert result["end_date"] == date(2026, 11, 17)
    assert result["link"] == "https://example.com/bill/123"


def test_normalize_notice_returns_none_without_required_fields():
    row_without_bill_id = {
        "BILL_NAME": "테스트 법률안",
    }

    row_without_bill_name = {
        "BILL_ID": "PRC123456",
    }

    assert normalize_notice(row_without_bill_id) is None
    assert normalize_notice(row_without_bill_name) is None