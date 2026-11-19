import json

import pytest

from billtrack.ai_output import validate_ai_output

SOURCE = "소상공인의 전기요금을 지원한다. 지원 절차는 대통령령으로 정한다."


def sample_output():
    return {
        "summary_3lines": [
            "소상공인을 지원하려는 법안이다.",
            "지원 대상 비용은 전기요금이다.",
            "지원 절차는 대통령령으로 정하도록 제안한다.",
        ],
        "affected_groups": [],
        "confidence": "high",
        "needs_human_review": False,
    }


def test_keeps_source_quote_and_drops_invented_quote():
    output = sample_output()
    valid = {
        "label": "소상공인",
        "sector_codes": ["OTHER"],
        "direction": "지원",
        "evidence": "소상공인의 전기요금을 지원한다.",
    }
    invented = {
        "label": "대기업",
        "sector_codes": [],
        "direction": "지원",
        "evidence": "대기업의 법인세를 감면한다.",
    }
    output["affected_groups"] = [valid, invented]

    result, dropped = validate_ai_output(json.dumps(output), SOURCE)

    assert result["affected_groups"] == [valid]
    assert dropped == 1


def test_rejects_two_line_summary():
    output = sample_output()
    output["summary_3lines"].pop()

    with pytest.raises(ValueError, match="요약 세 줄"):
        validate_ai_output(json.dumps(output), SOURCE)


def test_accepts_empty_affected_groups():
    result, dropped = validate_ai_output(json.dumps(sample_output()), SOURCE)

    assert result["affected_groups"] == []
    assert dropped == 0

def make_group(codes, evidence=None):
    if evidence is None:
        evidence = SOURCE.split(".")[0] + "."
    return {
        "label": "test_group",
        "sector_codes": codes,
        "direction": "\uc9c0\uc6d0",
        "evidence": evidence,
    }


@pytest.mark.parametrize(
    "codes",
    [
        ["TECH"],
        ["TECH", "FINANCE"],
        [],
    ],
)
def test_accepts_valid_sector_codes(codes):
    output = sample_output()
    output["affected_groups"] = [make_group(codes)]

    result, dropped = validate_ai_output(json.dumps(output), SOURCE)

    assert result["affected_groups"][0]["sector_codes"] == codes
    assert dropped == 0


@pytest.mark.parametrize(
    "codes",
    [
        ["INVALID"],
        ["UNKNOWN"],
        "TECH",
        [123],
        None,
    ],
)
def test_rejects_invalid_sector_codes(codes):
    output = sample_output()
    output["affected_groups"] = [make_group(codes)]

    with pytest.raises(ValueError, match="sector_codes"):
        validate_ai_output(json.dumps(output), SOURCE)


def test_drops_short_evidence():
    output = sample_output()
    output["affected_groups"] = [make_group(["TECH"], SOURCE[:5])]

    result, dropped = validate_ai_output(json.dumps(output), SOURCE)

    assert result["affected_groups"] == []
    assert dropped == 1


def test_keeps_valid_evidence():
    output = sample_output()
    output["affected_groups"] = [make_group(["TECH"])]

    result, dropped = validate_ai_output(json.dumps(output), SOURCE)

    assert len(result["affected_groups"]) == 1
    assert dropped == 0
