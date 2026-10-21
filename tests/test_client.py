from __future__ import annotations

import logging

import pytest

from billtrack.client import (
    ApiError,
    ApiHttpError,
    ApiUnavailable,
    CallBudgetExceeded,
    MalformedResponse,
    PaginationAnomaly,
    RetryableApiError,
    TrafficLimitExceeded,
    parse_payload,
)
from billtrack.config import Settings

from .fake_api import VALID_KEY, FakeAssembly, envelope, make_bill, result_only


def bills(n: int) -> list[dict]:
    return [make_bill(i) for i in range(1, n + 1)]


# ---- parse_payload ------------------------------------------------------------
def test_parse_ok():
    page = parse_payload(
        "ALLBILLV2", envelope("ALLBILLV2", 2, [{"BILL_ID": "a"}, {"BILL_ID": "b"}])
    )
    assert page.total == 2 and len(page.rows) == 2 and page.code == "INFO-000"


def test_parse_no_data_top_level():
    page = parse_payload("ALLBILLV2", result_only("INFO-200", "없음"))
    assert page.rows == [] and page.total == 0


def test_parse_no_data_in_head():
    payload = {
        "X": [{"head": [{"list_total_count": 0}, {"RESULT": {"CODE": "INFO-200", "MESSAGE": "m"}}]}]
    }
    assert parse_payload("X", payload).rows == []


@pytest.mark.parametrize(
    ("code", "exc"),
    [
        ("ERROR-300", ApiError),
        ("ERROR-290", ApiError),
        ("INFO-300", ApiError),
        ("ERROR-337", TrafficLimitExceeded),
        ("ERROR-600", RetryableApiError),
        ("ERROR-500", RetryableApiError),
    ],
)
def test_parse_error_codes(code, exc):
    with pytest.raises(exc) as info:
        parse_payload("X", result_only(code, "m"))
    assert info.value.code == code
    if exc is ApiError:
        assert not isinstance(info.value, RetryableApiError | TrafficLimitExceeded)


@pytest.mark.parametrize("payload", [[], "x", {"foo": 1}, {"X": "not-a-list"}])
def test_parse_malformed(payload):
    with pytest.raises(MalformedResponse):
        parse_payload("X", payload)


# ---- 요청 형태 -----------------------------------------------------------------
def test_request_params(settings, make_client):
    fake = FakeAssembly(bills(3))
    make_client(settings, fake).fetch_page("ALLBILLV2", 2, 5, ERACO="제22대", JRCMIT_NM=None)
    params = fake.params()
    assert params["Type"] == "json" and params["pIndex"] == "2" and params["pSize"] == "5"
    assert params["KEY"] == VALID_KEY and params["ERACO"] == "제22대"
    assert "JRCMIT_NM" not in params  # None 필터는 보내지 않는다


def test_no_key_param_when_keyless(make_client):
    fake = FakeAssembly(bills(3))
    s = Settings(api_key=None, request_interval=0)
    make_client(s, fake).fetch_page("ALLBILLV2", 1, 5, ERACO="제22대")
    assert "KEY" not in fake.params()


# ---- 재시도·오류 -----------------------------------------------------------------
def test_retry_then_success(settings, make_client, fake_time):
    fake = FakeAssembly(bills(3))
    fake.queue_failure("http500", 2)
    client = make_client(settings, fake)
    page = client.fetch_page("ALLBILLV2", 1, 10, ERACO="제22대")
    assert len(page.rows) == 3 and client.calls == 3
    assert fake_time.sleeps == [2.0, 4.0]


@pytest.mark.parametrize("kind", ["timeout", "html", "error600"])
def test_retry_kinds(settings, make_client, kind):
    fake = FakeAssembly(bills(2))
    fake.queue_failure(kind, 1)
    client = make_client(settings, fake)
    assert len(client.fetch_page("ALLBILLV2", 1, 10, ERACO="제22대").rows) == 2
    assert client.calls == 2


def test_retry_exhausted_and_key_never_leaks(settings, make_client, caplog):
    caplog.set_level(logging.DEBUG)
    fake = FakeAssembly(bills(2))
    fake.queue_failure("http500", 10)
    client = make_client(settings, fake)
    with pytest.raises(ApiUnavailable) as info:
        client.fetch_page("ALLBILLV2", 1, 10, ERACO="제22대")
    assert client.calls == settings.max_retries + 1
    assert VALID_KEY not in str(info.value) and VALID_KEY not in caplog.text


def test_mask_helper(settings, make_client):
    client = make_client(settings, FakeAssembly())
    masked = client._mask(f"https://x/y?KEY={VALID_KEY}&Type=json {VALID_KEY}")
    assert VALID_KEY not in masked and "KEY=***" in masked


def test_no_retry_on_404(settings, make_client):
    fake = FakeAssembly(bills(1))
    fake.queue_failure("http404", 1)
    client = make_client(settings, fake)
    with pytest.raises(ApiHttpError):
        client.fetch_page("ALLBILLV2", 1, 10, ERACO="제22대")
    assert client.calls == 1


def test_no_retry_on_fatal_code(settings, make_client):
    fake = FakeAssembly(bills(1))
    fake.queue_failure("error290", 1)
    client = make_client(settings, fake)
    with pytest.raises(ApiError):
        client.fetch_page("ALLBILLV2", 1, 10, ERACO="제22대")
    assert client.calls == 1


def test_traffic_limit(settings, make_client):
    fake = FakeAssembly(bills(1))
    fake.queue_failure("error337", 1)
    client = make_client(settings, fake)
    with pytest.raises(TrafficLimitExceeded):
        client.fetch_page("ALLBILLV2", 1, 10, ERACO="제22대")
    assert client.calls == 1


def test_missing_required_param(settings, make_client):
    client = make_client(settings, FakeAssembly(bills(1)))
    with pytest.raises(ApiError) as info:
        client.fetch_page("ALLBILLV2", 1, 10)
    assert info.value.code == "ERROR-300"


def test_wrong_key(make_client):
    s = Settings(api_key="WRONG", request_interval=0)
    with pytest.raises(ApiError) as info:
        make_client(s, FakeAssembly(bills(1))).fetch_page("ALLBILLV2", 1, 10, ERACO="제22대")
    assert info.value.code == "ERROR-290"


# ---- 호출 간격·예산 ---------------------------------------------------------------
def test_throttle(make_client, fake_time):
    s = Settings(api_key=VALID_KEY, request_interval=0.5)
    client = make_client(s, FakeAssembly(bills(1)))
    for _ in range(3):
        client.fetch_page("ALLBILLV2", 1, 10, ERACO="제22대")
    assert fake_time.sleeps == [0.5, 0.5]


def test_call_budget(make_client):
    s = Settings(api_key=VALID_KEY, request_interval=0, daily_call_budget=2)
    fake = FakeAssembly(bills(1))
    client = make_client(s, fake)
    client.fetch_page("ALLBILLV2", 1, 10, ERACO="제22대")
    client.fetch_page("ALLBILLV2", 1, 10, ERACO="제22대")
    with pytest.raises(CallBudgetExceeded):
        client.fetch_page("ALLBILLV2", 1, 10, ERACO="제22대")
    assert len(fake.requests) == 2


# ---- 페이지네이션 -----------------------------------------------------------------
def test_iter_pages_walks_all(settings, make_client):
    fake = FakeAssembly(bills(25))
    pages = list(make_client(settings, fake).iter_pages("ALLBILLV2", ERACO="제22대"))
    assert [len(p.rows) for p in pages] == [10, 10, 5]
    nos = [r["BILL_NO"] for p in pages for r in p.rows]
    assert nos == sorted(nos, reverse=True) and len(set(nos)) == 25
    assert len(fake.requests) == 3


def test_iter_pages_exact_multiple_has_no_extra_call(settings, make_client):
    fake = FakeAssembly(bills(20))
    assert len(list(make_client(settings, fake).iter_pages("ALLBILLV2", ERACO="제22대"))) == 2
    assert len(fake.requests) == 2


def test_iter_pages_max_pages(settings, make_client):
    fake = FakeAssembly(bills(25))
    pages = list(make_client(settings, fake).iter_pages("ALLBILLV2", max_pages=2, ERACO="제22대"))
    assert len(pages) == 2


def test_iter_pages_empty(settings, make_client):
    fake = FakeAssembly(bills(3))
    assert list(make_client(settings, fake).iter_pages("ALLBILLV2", ERACO="제99대")) == []


def test_sample_mode_is_detected(make_client):
    """키 없이 호출하면 5건 고정 — 조용히 5건만 저장하지 않고 이상으로 멈춰야 한다."""
    s = Settings(api_key=None, request_interval=0, page_size=10)
    client = make_client(s, FakeAssembly(bills(30)))
    with pytest.raises(PaginationAnomaly, match="sample"):
        list(client.iter_pages("ALLBILLV2", ERACO="제22대"))


def test_repeated_page_is_detected(settings, make_client):
    fake = FakeAssembly(bills(30))
    fake.ignore_pindex = True
    with pytest.raises(PaginationAnomaly, match="동일"):
        list(make_client(settings, fake).iter_pages("ALLBILLV2", ERACO="제22대"))


def test_iter_rows_flattens(settings, make_client):
    rows = list(
        make_client(settings, FakeAssembly(bills(12))).iter_rows("ALLBILLV2", ERACO="제22대")
    )
    assert len(rows) == 12
