"""A-04 대체 평가: 라벨셋 법안으로 로컬 요약·영향 대상 추출의 형식 성공률·속도·비용을 잰다.

    python scripts/eval_local_ai.py labels/a02_annotator_A.csv

외부 AI API 를 쓰지 않으므로 비용은 0원이다. 정답(사람 채점)과의 비교는 A-12 평가에서 한다.
"""

from __future__ import annotations

import argparse
import csv
import json
import time
from collections import Counter

from billtrack.ai_output import validate_ai_output
from billtrack.local_ai import METHOD_VERSION, analyze_text


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("csv", help="bill_id, name, summary_text 열이 있는 CSV")
    args = ap.parse_args()
    with open(args.csv, encoding="utf-8-sig", newline="") as f:
        rows = [r for r in csv.DictReader(f) if (r.get("summary_text") or "").strip()]
    ok = groups = decided = review = 0
    labels: Counter[str] = Counter()
    start = time.perf_counter()
    for r in rows:
        out = analyze_text(r.get("name") or "", r["summary_text"])
        if out is None:
            continue
        validate_ai_output(json.dumps(out, ensure_ascii=False), r["summary_text"])  # 실패하면 예외
        ok += 1
        groups += bool(out["affected_groups"])
        decided += any(g["direction"] != "불명" for g in out["affected_groups"])
        review += out["needs_human_review"]
        labels.update(g["label"] for g in out["affected_groups"])
    ms = (time.perf_counter() - start) * 1000 / max(len(rows), 1)
    n = max(len(rows), 1)
    print(f"# 로컬 요약·영향 대상 추출 평가 ({METHOD_VERSION})\n")
    print("| 지표 | 값 |\n|---|---|")
    print(f"| 대상 법안(제안이유 있음) | {len(rows)}건 |")
    print(f"| 형식 검사 통과(A-01) | {ok}/{len(rows)} ({ok / n:.0%}) |")
    print(f"| 영향 대상 1개 이상 찾음 | {groups / n:.0%} |")
    print(f"| 영향 방향을 정한 법안 | {decided / n:.0%} |")
    print(f"| 사람 확인 필요 표시 | {review / n:.0%} |")
    print(f"| 법안당 처리 시간 | {ms:.1f} ms |")
    print("| 비용 | 0원 (외부 API 호출 없음) |")
    print("\n자주 나온 영향 대상: " + ", ".join(f"{k} {v}" for k, v in labels.most_common(8)))


if __name__ == "__main__":
    main()
