
import importlib.util
from datetime import date
from pathlib import Path

SCRIPT_PATH = (
    Path(__file__).resolve().parents[1]
    / "scripts"
    / "check_d04.py"
)

spec = importlib.util.spec_from_file_location(
    "check_d04",
    SCRIPT_PATH,
)
assert spec is not None
assert spec.loader is not None

check_d04 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_d04)

calculate_stats = check_d04.calculate_stats


def make_row(
    bill_id,
    bill_no,
    id_prefix="PRC",
    proposed_on=date(2026, 1, 1),
    promulgated_on=None,
    committee="Committee",
    proc_result="Passed",
    summary_text="Summary",
):
    return {
        "bill_id": bill_id,
        "bill_no": bill_no,
        "id_prefix": id_prefix,
        "era": "제22대",
        "name": f"Bill {bill_id}",
        "committee": committee,
        "proposer_kind": "Member",
        "proposer": "Proposer",
        "proposed_on": proposed_on,
        "promulgated_on": promulgated_on,
        "proc_result": proc_result,
        "summary_text": summary_text,
    }


def test_calculate_stats_counts_null_dates():
    rows = [
        make_row("1", "100", promulgated_on=None),
        make_row("2", "200", promulgated_on=date(2026, 2, 1)),
    ]

    stats = calculate_stats(rows)

    assert stats["total"] == 2
    assert stats["null_dates"]["promulgated_on"] == 1


def test_calculate_stats_detects_invalid_date_strings():
    rows = [
        make_row("1", "100", proposed_on="invalid-date"),
        make_row("2", "200", proposed_on="2026-13-40"),
    ]

    stats = calculate_stats(rows)

    assert len(stats["invalid_dates"]["proposed_on"]) == 2
    assert stats["invalid_dates"]["proposed_on"][0]["bill_id"] == "1"


def test_calculate_stats_identifies_duplicate_groups():
    rows = [
        make_row("1", "100", "PRC"),
        make_row("2", "100", "GOV"),
        make_row("3", "200", "PRC"),
    ]

    stats = calculate_stats(rows)

    assert stats["duplicate_groups"] == 1
    assert stats["duplicate_records"] == 2
    assert stats["prc_gov_pairs"] == 1

    details = stats["duplicate_details"][("제22대", "100")]
    assert len(details) == 2
    assert {row["bill_id"] for row in details} == {"1", "2"}


def test_calculate_stats_counts_null_and_whitespace_fields():
    rows = [
        make_row("1", "100", committee=None, summary_text=" "),
        make_row("2", "200", committee=" ", summary_text=None),
    ]

    stats = calculate_stats(rows)

    assert stats["null_counts"]["committee"] == 1
    assert stats["whitespace_counts"]["committee"] == 1
    assert stats["null_counts"]["summary_text"] == 1
    assert stats["whitespace_counts"]["summary_text"] == 1


def test_calculate_stats_handles_empty_rows():
    stats = calculate_stats([])

    assert stats["total"] == 0
    assert stats["duplicate_groups"] == 0
    assert stats["duplicate_records"] == 0
    assert stats["prc_gov_pairs"] == 0
