from __future__ import annotations

from datetime import date

import pytest

from billtrack import normalize as n


def test_canonicalize_blank_to_none():
    assert n.canonicalize({"A": " ", "B": " ", "C": " x ", "D": 3, "E": None}) == {
        "A": None,
        "B": None,
        "C": "x",
        "D": 3,
        "E": None,
    }


def test_row_hash_ignores_key_order_and_blank_variants():
    a = n.canonicalize({"X": "1", "Y": None})
    b = n.canonicalize({"Y": " ", "X": "1"})
    assert n.row_hash(a) == n.row_hash(b)
    assert n.row_hash(a) != n.row_hash(n.canonicalize({"X": "2", "Y": None}))


def test_diff_fields():
    assert n.diff_fields({"A": 1, "B": 2}, {"A": 1, "B": 3, "C": 4}) == {
        "B": [2, 3],
        "C": [None, 4],
    }
    assert n.diff_fields({"A": 1}, {"A": 1}) == {}


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("20260914", date(2026, 9, 14)),
        ("2026-09-14", date(2026, 9, 14)),
        ("2026.09.14", date(2026, 9, 14)),
        ("20260914 093000", date(2026, 9, 14)),
        ("2026-09-14 09:30:00", date(2026, 9, 14)),
        ("0000-00-00", None),
        ("2026-13-40", None),
        ("", None),
        ("abc", None),
        (None, None),
        (20260914, None),
    ],
)
def test_parse_date(raw, expected):
    assert n.parse_date(raw) == expected


def test_id_prefix():
    assert n.id_prefix("PRC_A123") == "PRC"
    assert n.id_prefix("GOV_A123") == "GOV"
    assert n.id_prefix("NOPREFIX") is None


def test_resolve_alias_priority_and_fallback():
    base = {"BILL_ID": "PRC_1", "BILL_NO": "2200001"}
    both = n.resolve({**base, "BILL_NAME": "가", "BILL_NM": "나"})
    assert both["name"] == "가"
    only_nm = n.resolve({**base, "BILL_NM": "나"})
    assert only_nm["name"] == "나"
    assert n.resolve(base)["name"] is None


def test_resolve_dates_and_types():
    core = n.resolve({"BILL_ID": "PRC_1", "BILL_NO": 2200001, "PROM_DT": "2026-01-02"})
    assert core["bill_no"] == "2200001" and core["promulgated_on"] == date(2026, 1, 2)


@pytest.mark.parametrize("row", [{"BILL_NO": "1"}, {"BILL_ID": "x"}, {}])
def test_resolve_requires_ids(row):
    with pytest.raises(n.SchemaMismatch):
        n.resolve(n.canonicalize(row))


def test_clean_summary():
    assert n.clean_summary(None) is None
    assert n.clean_summary("  \n ") is None
    text = "가  \r\n나\r\n\r\n\r\n\r\n다？라\r\n"
    assert n.clean_summary(text) == "가\n나\n\n다？라"  # 특수문자는 고치지 않는다


def test_field_report():
    rows = [
        {"BILL_ID": "a", "BILL_NO": "1", "JRCMIT_NM": "위원회", "BILL_NM": "이름"},
        {"BILL_ID": "b", "BILL_NO": "2", "JRCMIT_NM": " ", "BILL_NM": "이름2"},
    ]
    report = {r["column"]: r for r in n.field_report(rows)}
    assert report["committee"]["used"] == "JRCMIT_NM" and report["committee"]["filled"] == 1
    assert report["committee"]["verified"] is True
    assert report["name"]["used"] == "BILL_NM" and report["name"]["verified"] is False
    assert report["proposer"]["used"] is None
