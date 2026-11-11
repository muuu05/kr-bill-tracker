"""V-07 섹터·기업 영향 보드의 순수 함수 테스트."""

from __future__ import annotations

from billtrack.impact import analyze, relevance
from billtrack.impact_view import (
    evidence_lines,
    level,
    plain_sentence,
    sector_rows,
    split_groups,
    summary_metrics,
)


def _item(name, committee, raw, sectors, group="우리 업종"):
    imp = analyze("B", name, committee, raw)
    rel, reasons = relevance(imp, sectors, [], name)
    return {
        "group": group,
        "relevance": rel,
        "priority": round(rel * imp.urgency["score"], 3),
        "reasons": reasons,
        "impact": imp.to_dict(),
    }


def test_level_boundaries():
    assert [level(x) for x in (0.9, 0.7, 0.5, 0.4, 0.1)] == ["높음", "높음", "중간", "중간", "낮음"]


def test_plain_sentence_for_urgent_tech_amendment():
    it = _item(
        "전기통신사업법 일부개정법률안",
        "과학기술정보방송통신위원회",
        {"PPSL_DT": "2026-01-02", "JRCMIT_PROC_DT": "2026-03-01"},
        ["TECH"],
    )
    s = plain_sentence(it, "가상 AI SaaS 스타트업")
    assert s.startswith("전기통신사업법을 일부 고치는 법안입니다.")
    assert "가상 AI SaaS 스타트업의 업종(정보통신·AI)과 관련될 가능성이 높습니다." in s
    assert "'소관위 처리' 단계까지 진행돼 서둘러 확인할" in s


def test_plain_sentence_common_law_new_law_and_ended():
    common = _item(
        "조세특례제한법 일부개정법률안", None, {"PPSL_DT": "2026-01-02"}, ["TECH"], "모든 기업 공통"
    )
    assert "업종과 관계없이 우리 회사에도 적용될 수 있는 공통 법률" in plain_sentence(common)
    new = _item("배달플랫폼 거래 공정화에 관한 법률안", None, {}, ["TECH"])
    assert plain_sentence(new).startswith(
        "배달플랫폼 거래 공정화에 관한 법률을 새로 만드는 법안입니다."
    )
    ended = _item(
        "부가가치세법 일부개정법률안",
        None,
        {"JRCMIT_PROC_RSLT": "대안반영폐기"},
        ["TECH"],
        "모든 기업 공통",
    )
    assert "이미 처리가 끝나" in plain_sentence(ended)


def test_direction_is_marked_as_estimate():
    it = _item("AI 산업 진흥에 관한 법률안", None, {}, ["TECH"])
    assert "법안명으로 보면 지원(혜택·사업 기회)이 늘어나는 쪽입니다(추정)." in plain_sentence(it)
    imp = analyze(
        "B", "개인정보 보호법 일부개정법률안", None, summary="고지 의무를 부과하고 과태료를 부과함."
    )
    item = {"group": "우리 업종", "relevance": 0.9, "impact": imp.to_dict()}
    assert "제안이유 표현으로 보면 새 의무나 제재가 생기는 쪽" in plain_sentence(item)


def test_split_groups_and_metrics():
    items = [
        {"group": "우리 업종", "priority": 0.2, "impact": {"urgency": {"score": 0.3}}},
        {"group": "모든 기업 공통", "priority": 0.3, "impact": {"urgency": {"score": 0.6}}},
        {"group": "우리 업종", "priority": 0.5, "impact": {"urgency": {"score": 0.8}}},
    ]
    g = split_groups(items)
    assert [x["priority"] for x in g["우리 업종"]] == [0.5, 0.2]
    assert summary_metrics(items) == {
        "관련 법안": 3,
        "우리 업종": 2,
        "모든 기업 공통": 1,
        "서둘러 볼 것": 2,
    }


def test_sector_rows_order_and_highlight():
    rows = sector_rows(
        [
            {"code": "UNKNOWN", "label": "원문만으로 판단 불가", "bills": 99, "urgent": 0},
            {"code": "HEALTH", "label": "의료·보건·제약", "bills": 5, "urgent": 1},
            {"code": "TECH", "label": "정보통신·AI", "bills": 9, "urgent": 2},
        ],
        ["TECH"],
    )
    assert [r["코드"] for r in rows] == ["TECH", "HEALTH", "UNKNOWN"]
    assert rows[0]["우리 업종"] is True and rows[1]["우리 업종"] is False


def test_evidence_lines_dedupes():
    it = {"reasons": ["업종 일치 0.90", "a"], "impact": {"explanation": ["a", "b"]}}
    assert evidence_lines(it) == ["업종 일치 0.90", "a", "b"]
