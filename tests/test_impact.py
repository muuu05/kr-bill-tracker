"""D-10 법률명 추출, A-10 사전 도구, A-11 영향 분석기 v0 테스트."""

from __future__ import annotations

import pytest

from billtrack.impact import analyze, relevance
from billtrack.lawname import parse_bill_name
from billtrack.sectors import (
    build_dictionary_draft,
    is_special_committee,
    load_dictionary,
    normalize_committee,
)


@pytest.mark.parametrize(
    ("name", "law", "kind", "alt"),
    [
        ("전기통신사업법 일부개정법률안", "전기통신사업법", "일부개정", False),
        ("개인정보 보호법 일부개정법률안(대안)", "개인정보 보호법", "일부개정", True),
        (
            "농수산물 유통 및 가격안정에 관한 법률 일부개정법률안(대안)",
            "농수산물 유통 및 가격안정에 관한 법률",
            "일부개정",
            True,
        ),
        (
            "인공지능 데이터센터 산업 진흥에 관한 특별법안",
            "인공지능 데이터센터 산업 진흥에 관한 특별법",
            "제정",
            False,
        ),
        (
            "배달플랫폼 거래 공정화에 관한 법률안",
            "배달플랫폼 거래 공정화에 관한 법률",
            "제정",
            False,
        ),
        ("국회법 전부개정법률안", "국회법", "전부개정", False),
        ("OO에 관한 법률 폐지법률안", "OO에 관한 법률", "폐지", False),
        ("의사일정 변경동의의 건", None, "기타", False),
        (None, None, "기타", False),
    ],
)
def test_parse_bill_name(name, law, kind, alt):
    p = parse_bill_name(name)
    assert (p.law, p.amend_type, p.alternative) == (law, kind, alt)


def test_committee_rename_and_special():
    assert normalize_committee("기획재정위원회") == "재정경제기획위원회"
    assert normalize_committee(" 정무위원회 ") == "정무위원회"
    assert normalize_committee("") is None
    assert is_special_committee("산불피해지원대책 특별위원회")
    assert not is_special_committee("보건복지위원회")


def test_dictionary_draft_orders_by_count_and_uses_seed_then_committee():
    rows = [
        ("개인정보 보호법 일부개정법률안", "정무위원회"),
        ("개인정보 보호법 일부개정법률안", "정무위원회"),
        ("의료법 일부개정법률안", "보건복지위원회"),
        ("새로운 법률안", None),
        ("의사일정 변경동의의 건", "본회의"),
    ]
    draft = build_dictionary_draft(rows)
    assert [d.law_name for d in draft] == ["개인정보 보호법", "의료법", "새로운 법률"]
    assert (draft[0].suggested_sector, draft[0].source, draft[0].committee_share) == (
        "TECH",
        "seed",
        1.0,
    )
    assert (draft[1].suggested_sector, draft[1].source) == ("HEALTH", "committee")
    assert (draft[2].suggested_sector, draft[2].source) == ("UNKNOWN", "unknown")


def test_load_dictionary_reviewed_csv_overrides_seed(tmp_path):
    path = tmp_path / "law_sector.csv"
    path.write_text(
        "law_name,sector,weight\n의료법,HEALTH,1\n개인정보 보호법,FINANCE,0.5\n,TECH,1\n없는법,NOPE,1\n",
        encoding="utf-8",
    )
    d = load_dictionary(path)
    assert d["의료법"] == (("HEALTH", 1.0),)
    assert d["개인정보 보호법"] == (("FINANCE", 0.5),)
    assert "없는법" not in d
    assert load_dictionary(tmp_path / "missing.csv")["개인정보 보호법"] == (("TECH", 1.0),)


def test_tech_law_in_science_committee_scores_high_with_reasons():
    imp = analyze(
        "B1",
        "정보통신망 이용촉진 및 정보보호 등에 관한 법률 일부개정법률안",
        "과학기술정보방송통신위원회",
        {"PPSL_DT": "2026-01-02", "JRCMIT_PROC_DT": "2026-03-01"},
    )
    top = imp.sectors[0]
    assert (top.code, top.score) == ("TECH", 0.9)
    assert set(top.signals) == {"law_dict", "committee"}
    assert imp.urgency == {"score": 0.6, "stage": "소관위 처리", "amend_type": "일부개정"}
    assert imp.direction["value"] == "불명"
    assert any("법률명 사전" in e for e in imp.explanation)


def test_common_law_is_flagged_and_relevant_to_any_company():
    imp = analyze("B2", "조세특례제한법 일부개정법률안", None, {"PPSL_DT": "2026-01-02"})
    assert imp.common_law == "TAX"
    rel, reasons = relevance(imp, ["TECH"], [], "조세특례제한법")
    assert rel == 0.5 and "모든 기업 공통 법률" in reasons


def test_ended_bill_has_low_urgency_and_renamed_committee_counts():
    imp = analyze(
        "B3",
        "부가가치세법 일부개정법률안",
        "기획재정위원회",
        {
            "PPSL_DT": "2024-01-01",
            "JRCMIT_PROC_DT": "2024-02-01",
            "JRCMIT_PROC_RSLT": "대안반영폐기",
        },
    )
    assert imp.urgency["score"] == 0.1 and imp.urgency["stage"].startswith("종료")
    assert any("재정경제기획위원회" in e for e in imp.explanation)


def test_direction_from_title_then_summary():
    assert analyze("B4", "AI 산업 진흥에 관한 법률안", None).direction["value"] == "지원"
    imp = analyze(
        "B5",
        "개인정보 보호법 일부개정법률안",
        None,
        summary="처리자에게 고지 의무를 부과하고 위반 시 과태료를 부과함.",
    )
    assert imp.direction == {"value": "규제강화", "confidence": "low", "basis": "summary_rule"}
    assert imp.summary_used is True
    mixed = analyze("B6", "OO 진흥 및 처벌 강화에 관한 법률안", None)
    assert mixed.direction["value"] == "불명"


def test_unknown_when_no_signal_and_classifier_hook():
    imp = analyze("B7", "새로운 무언가에 관한 법률안", None)
    assert imp.sectors[0].code == "UNKNOWN"
    with_model = analyze(
        "B8", "새로운 무언가에 관한 법률안", None, classifier=lambda _: {"HEALTH": 0.9}
    )
    assert with_model.sectors[0].code == "HEALTH" and with_model.sectors[0].signals == [
        "title_model"
    ]


def test_keyword_boost_and_threshold():
    imp = analyze("B9", "의료법 일부개정법률안", "보건복지위원회")
    assert relevance(imp, ["TECH"], [], "의료법")[0] == 0.0
    rel, reasons = relevance(imp, ["TECH"], ["의료"], "의료법 일부개정법률안")
    assert rel == 0.3 and reasons == ["키워드: 의료"]
