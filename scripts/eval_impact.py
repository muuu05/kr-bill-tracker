"""영향 분석기 평가 실행 (작업 A-12). 인증키·네트워크 불필요.

    python scripts/eval_impact.py labels/a02_annotator_A.csv
    python scripts/eval_impact.py labels/a02_gold.csv --out docs/eval

결과: <out>/IMPACT_EVAL.md (제안이유 없이 vs 사용 비교표), <out>/impact_eval_errors.csv (틀린 법안).
사전은 dictionaries/law_sector.csv 가 있으면 그것을, 없으면 시작값을 쓴다.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from billtrack.impact_eval import evaluate, load_gold, report, write_errors
from billtrack.sectors import load_dictionary


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("gold", type=Path)
    ap.add_argument("--out", type=Path, default=Path("docs/eval"))
    ap.add_argument("--dictionary", type=Path, default=Path("dictionaries/law_sector.csv"))
    args = ap.parse_args()

    golds = load_gold(args.gold)
    if not golds:
        raise SystemExit("채점된 법안이 없습니다(industry_labels 가 모두 비어 있음).")
    d = load_dictionary(args.dictionary)
    without = evaluate(golds, use_summary=False, dictionary=d)
    with_summary = evaluate(golds, use_summary=True, dictionary=d)

    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "IMPACT_EVAL.md").write_text(
        report(without, with_summary, source=str(args.gold)), encoding="utf-8"
    )
    write_errors(with_summary, args.out / "impact_eval_errors.csv")
    print(
        f"법안 {without.n}건 · 업종 F1 {without.sector_micro.f1:.3f} · "
        f"방향 정확도 {without.direction_accuracy:.3f} → {with_summary.direction_accuracy:.3f}(제안이유 사용)"
    )
    print(f"보고서: {args.out / 'IMPACT_EVAL.md'}")


if __name__ == "__main__":
    main()
