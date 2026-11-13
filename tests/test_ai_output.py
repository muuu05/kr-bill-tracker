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
        "direction": "지원",
        "evidence": "소상공인의 전기요금을 지원한다.",
    }
    invented = {
        "label": "대기업",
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