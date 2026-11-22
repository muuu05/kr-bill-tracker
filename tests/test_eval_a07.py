"""A-07 평가 스크립트(scripts/eval_a07.py)의 채점 로직 검증."""

from __future__ import annotations

import importlib.util
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("eval_a07", ROOT / "scripts/eval_a07.py")
eval_a07 = importlib.util.module_from_spec(_spec)
sys.modules["eval_a07"] = eval_a07  # dataclass 가 모듈을 찾을 수 있게
_spec.loader.exec_module(eval_a07)


def row(name, summary="", committee="과학기술정보방송통신위원회", labels="TECH"):
    return {
        "bill_id": f"PRC_{name}",
        "bill_no": "1",
        "name": name,
        "committee": committee,
        "summary_text": summary,
        "industry_labels": labels,
    }


SPEC = {
    "name": "t",
    "gold_industry": "TECH",
    "keywords": ["인공지능", "AI", "데이터"],
    "exclude_keywords": [],
    "committee_baseline": ["과학기술"],
}


def test_keyword_hits_parses_evaluate_reasons():
    assert eval_a07.keyword_hits(["키워드: AI, 데이터", "소관위: x"]) == ["AI", "데이터"]
    assert eval_a07.keyword_hits(["소관위: x"]) == []
    assert eval_a07.keyword_hits(None) == []


def test_counts_and_metrics():
    c = eval_a07.Counts()
    for pred, gold in [(True, True), (True, False), (False, True), (False, False)]:
        c.add(pred, gold)
    assert (c.tp, c.fp, c.fn, c.tn) == (1, 1, 1, 1)
    assert c.precision == 0.5 and c.recall == 0.5 and c.f1 == 0.5
    assert math.isnan(eval_a07.Counts().precision)


def test_score_rows_three_methods_and_threshold():
    rows = [
        row("인공지능 기본법", summary="데이터 활용"),  # 키워드 2개, 정답
        row("방송법", committee="문화체육관광위원회", labels="OTHER"),  # 아무것도 안 걸림
        row("세법", summary="AI 투자", committee="기획재정위원회", labels="FINANCE"),  # 제안이유에서만 오탐
    ]
    scored = eval_a07.score_rows(rows, SPEC)
    assert [s["gold"] for s in scored] == [True, False, False]
    assert [s["keyword"] for s in scored] == [True, False, True]
    assert [s["keyword_name_only"] for s in scored] == [True, False, False]
    assert [s["committee_only"] for s in scored] == [True, False, False]
    assert [s["keyword_or_committee"] for s in scored] == [True, False, True]
    assert sorted(scored[0]["hits"]) == ["데이터", "인공지능"]

    t1 = eval_a07.counts_for(scored, "keyword", threshold=1)
    t2 = eval_a07.counts_for(scored, "keyword", threshold=2)
    assert (t1.tp, t1.fp) == (1, 1)
    assert (t2.tp, t2.fp) == (1, 0)


def test_snippet_points_to_field():
    r = row("일반법", summary="국세정보통신망을 통하여 신고")
    assert eval_a07.snippet(r, "정보통신").startswith("[summary_text]")


def test_watchlist_config_is_consistent():
    specs = eval_a07.load_watchlists()
    assert len(specs) >= 2
    for spec in specs:
        assert spec["keywords"] and spec["gold_industry"] and spec["committee_baseline"]


def test_wilson_interval_bounds():
    lo, hi = eval_a07.wilson(5, 10)
    assert 0 < lo < 0.5 < hi < 1
