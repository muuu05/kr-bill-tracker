"""A-12 영향 분석기 평가와 A-02 채점표 변환 테스트."""

from __future__ import annotations

import csv
import importlib.util
from pathlib import Path

import pytest

from billtrack.impact_eval import evaluate, load_gold, report

FIELDS = ["bill_id", "name", "committee", "summary_text", "industry_labels", "direction", "notes"]


def write_gold(path: Path, rows: list[dict[str, str]]) -> Path:
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in FIELDS})
    return path


@pytest.fixture
def gold(tmp_path):
    return write_gold(
        tmp_path / "gold.csv",
        [
            {  # 사전+위원회로 TECH 를 맞힘, 방향은 제안이유가 있어야 맞힘
                "bill_id": "B1",
                "name": "개인정보 보호법 일부개정법률안",
                "committee": "정무위원회",
                "summary_text": "처리자에게 고지 의무를 부과하고 위반 시 과태료를 부과함.",
                "industry_labels": "TECH",
                "direction": "규제강화",
            },
            {  # 공통 법률(조세)
                "bill_id": "B2",
                "name": "조세특례제한법 일부개정법률안",
                "committee": "재정경제기획위원회",
                "industry_labels": "OTHER",
                "direction": "지원",
                "notes": "COMMON_LAW:TAX; 세액공제 확대",
            },
            {  # 위원회 기본값이 틀리는 사례: 정답 HEALTH, 분석기 사전에 없음
                "bill_id": "B3",
                "name": "새로운 무언가에 관한 법률안",
                "committee": None,
                "industry_labels": "HEALTH",
                "direction": "불명",
            },
            {  # 아직 채점 안 함 → 건너뜀
                "bill_id": "B4",
                "name": "의료법 일부개정법률안",
                "committee": "보건복지위원회",
            },
        ],
    )


def test_load_gold_skips_unlabeled_and_reads_common_law(gold):
    g = load_gold(gold)
    assert [x.bill_id for x in g] == ["B1", "B2", "B3"]
    assert g[1].common_law == "TAX" and g[0].common_law is None
    assert g[0].sectors == frozenset({"TECH"})


def test_load_gold_rejects_unknown_codes(tmp_path):
    p = write_gold(tmp_path / "bad.csv", [{"bill_id": "X", "name": "a", "industry_labels": "IT"}])
    with pytest.raises(ValueError, match="알 수 없는 업종 코드"):
        load_gold(p)
    p = write_gold(
        tmp_path / "bad2.csv",
        [{"bill_id": "X", "name": "a", "industry_labels": "TECH", "direction": "강화"}],
    )
    with pytest.raises(ValueError, match="영향 방향"):
        load_gold(p)


def test_evaluate_sector_and_common_law(gold):
    r = evaluate(load_gold(gold), use_summary=False)
    assert r.n == 3
    # B1: TECH(사전)+FINANCE(정무위 기본값) 예측 → TECH 맞고 FINANCE 는 오탐
    assert r.sector_per_code["TECH"].tp == 1
    assert r.sector_per_code["FINANCE"].fp >= 1
    # B3: 분석기는 UNKNOWN → HEALTH 놓침
    assert r.sector_per_code["HEALTH"].fn == 1 and r.unknown_pred == 1
    assert (r.common.tp, r.common.fp, r.common.fn) == (1, 0, 0)
    assert 0 < r.sector_micro.f1 < 1


def test_summary_improves_direction(gold):
    golds = load_gold(gold)
    without = evaluate(golds, use_summary=False)
    with_s = evaluate(golds, use_summary=True)
    # B1 방향(규제강화)은 제안이유로만 맞힌다. B3 '불명' 은 두 조건 모두 맞힌다.
    assert with_s.direction_correct == without.direction_correct + 1
    assert with_s.direction_confusion[("규제강화", "규제강화")] == 1
    # 업종은 v0 에서 제안이유를 쓰지 않으므로 같다
    assert with_s.sector_micro.f1 == without.sector_micro.f1


def test_report_has_both_conditions(gold):
    golds = load_gold(gold)
    md = report(
        evaluate(golds, use_summary=False), evaluate(golds, use_summary=True), source="g.csv"
    )
    assert "| 지표 | 제안이유 없이 | 제안이유 사용 |" in md
    assert "영향 방향 혼동표" in md and "법안 3건" in md


def _load_converter():
    path = Path(__file__).resolve().parents[1] / "scripts" / "a02_xlsx_to_csv.py"
    spec = importlib.util.spec_from_file_location("a02_xlsx_to_csv", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_xlsx_to_csv_roundtrip(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "채점"
    # 1~3행은 제목·안내·머리글, 4행부터 법안
    ws.append(["A-02 채점 시트"])
    ws.append(["안내"])
    ws.append(["번호"])
    ws.append(
        [
            1,
            "B1",
            "2200001",
            "조세특례제한법 일부개정법률안",
            "(미회부)",
            "제안이유",
            "OTHER",
            None,
            None,
            "TAX",
            "지원",
            "중소기업",
            "세액공제",
            "OTHER",
            "A",
            "O",
        ]
    )
    ws.append(
        [
            2,
            "B2",
            "2200002",
            "의료법 일부개정법률안",
            "보건복지위원회",
            "제안이유",
            "HEALTH",
            None,
            None,
            "해당없음",
            "규제강화",
            "",
            "",
            "HEALTH",
            "A",
            None,
        ]
    )
    src = tmp_path / "a.xlsx"
    wb.save(src)
    out = tmp_path / "a.csv"
    n, done = _load_converter().convert(src, out)
    assert (n, done) == (2, 1)
    g = load_gold(out)
    assert len(g) == 1 and g[0].bill_id == "B1"
    assert g[0].common_law == "TAX" and g[0].committee is None and g[0].direction == "지원"


def test_sme_common_law_is_not_counted_as_false_positive(tmp_path):
    p = write_gold(
        tmp_path / "sme.csv",
        [
            {
                "bill_id": "S1",
                "name": "벤처투자 촉진에 관한 법률 일부개정법률안",
                "committee": "산업통상자원중소벤처기업위원회",
                "industry_labels": "OTHER",
                "direction": "지원",
            }
        ],
    )
    r = evaluate(load_gold(p), use_summary=False)
    # 분석기는 SME 공통 법률로 보지만 정답 기준에 SME 가 없으므로 오탐으로 세지 않는다
    assert (r.common.tp, r.common.fp, r.common.fn) == (0, 0, 0)
    assert r.common_unscored == 1
    md = report(r, r, source="sme.csv")
    assert "정답 기준 밖 공통 법률(SME 등, 지표 제외) | 1건 | 1건" in md


def test_overlap_metric_and_wilson_interval(gold):
    from billtrack.impact_eval import wilson

    r = evaluate(load_gold(gold), use_summary=False)
    # B1(TECH 포함)·B2(OTHER 포함)는 하나라도 겹치고, B3(정답 HEALTH, 예측 없음)는 겹치지 않는다
    assert r.overlap_hit == 2 and r.overlap_accuracy == 2 / 3
    lo, hi = wilson(25, 50)  # 50% 의 95% 구간은 약 37~63%
    assert round(lo, 2) == 0.37 and round(hi, 2) == 0.63
    md = report(r, evaluate(load_gold(gold), use_summary=True))
    assert "업종 하나라도 일치 (95% CI)" in md and "1순위 업종 적중률 (95% CI)" in md
