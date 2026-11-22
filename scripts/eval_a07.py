"""A-07: 워치리스트 알림 품질 — 키워드 규칙의 정밀도·재현율과 오탐 사례.

기존 코드(billtrack.alerts.evaluate)는 그대로 불러 쓰기만 한다.

정답: A-02 평가자 A 50건(labels/a02_gold_A_50.csv).
  워치리스트마다 gold_industry 가 industry_labels 에 하나라도 있으면 "알려야 하는 법안".
비교 대상(같은 50건):
  keyword            현재 규칙: evaluate(법안명 + 제안이유 + 소관위)
  keyword_name_only  제안이유가 아직 없을 때(NEW_BILL 시점)의 같은 규칙
  committee_only     소관위원회만으로 거는 워치리스트
  keyword_or_committee  키워드 워치리스트와 소관위 워치리스트를 따로 등록했을 때(합집합)
PR 곡선: 매칭된 서로 다른 키워드 수를 점수로 보고 임계값 t=1..max 로 자른다(t=1 이 현재 규칙).
참고: 평가자 B 30건(labels/a02_gold_B_30.csv)으로 같은 지표를 다시 계산해 정답 흔들림을 본다.

실행: python scripts/eval_a07.py
출력: reports/a07_metrics.csv, reports/a07_alert_cases.csv, reports/figures/a07_pr_curve.png(matplotlib 있을 때)
"""

from __future__ import annotations

import csv
import json
import math
import re
from dataclasses import dataclass
from pathlib import Path

from billtrack.alerts import evaluate, term_in_text
from billtrack.models import Bill, Watchlist

ROOT = Path(__file__).resolve().parents[1]
GOLD_A = ROOT / "labels/a02_gold_A_50.csv"
GOLD_B = ROOT / "labels/a02_gold_B_30.csv"
WATCHLISTS = ROOT / "labels/a07_watchlists.json"
METRICS_CSV = ROOT / "reports/a07_metrics.csv"
CASES_CSV = ROOT / "reports/a07_alert_cases.csv"
FIGURE = ROOT / "reports/figures/a07_pr_curve.png"


# ---------------------------------------------------------------- 입력


def load_gold(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    assert len({r["bill_id"] for r in rows}) == len(rows), f"bill_id 중복: {path}"
    return rows


def load_watchlists(path: Path = WATCHLISTS) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))["watchlists"]


def industries(row: dict[str, str]) -> set[str]:
    return {x.strip() for x in (row.get("industry_labels") or "").split(";") if x.strip()}


def to_bill(row: dict[str, str], *, use_summary: bool = True) -> Bill:
    return Bill(
        bill_id=row["bill_id"],
        bill_no=row["bill_no"],
        era="제22대",
        name=row["name"],
        committee=row["committee"],
        summary_text=(row["summary_text"] or None) if use_summary else None,
        raw={},
        row_hash="a07",
    )


def to_watchlist(spec: dict, *, committee_only: bool = False) -> Watchlist:
    if committee_only:
        return Watchlist(
            name=spec["name"], keywords=[], exclude_keywords=[], committees=spec["committee_baseline"]
        )
    return Watchlist(
        name=spec["name"],
        keywords=spec["keywords"],
        exclude_keywords=spec.get("exclude_keywords", []),
        committees=spec.get("committees", []),
    )


# ---------------------------------------------------------------- 채점


def keyword_hits(reasons: list[str] | None) -> list[str]:
    """evaluate 의 사유 목록에서 매칭된 키워드만 꺼낸다."""
    for reason in reasons or []:
        if reason.startswith("키워드: "):
            return [k for k in reason[len("키워드: ") :].split(", ") if k]
    return []


@dataclass
class Counts:
    tp: int = 0
    fp: int = 0
    fn: int = 0
    tn: int = 0

    @property
    def precision(self) -> float:
        return self.tp / (self.tp + self.fp) if self.tp + self.fp else float("nan")

    @property
    def recall(self) -> float:
        return self.tp / (self.tp + self.fn) if self.tp + self.fn else float("nan")

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        if math.isnan(p) or math.isnan(r) or p + r == 0:
            return float("nan") if math.isnan(p) or math.isnan(r) else 0.0
        return 2 * p * r / (p + r)

    def add(self, predicted: bool, actual: bool) -> None:
        if predicted and actual:
            self.tp += 1
        elif predicted:
            self.fp += 1
        elif actual:
            self.fn += 1
        else:
            self.tn += 1


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """표본이 작으므로(50건) 비율에 95% Wilson 구간을 붙인다."""
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def score_rows(rows: list[dict[str, str]], spec: dict) -> list[dict]:
    """법안마다 세 가지 방식의 판정과 키워드 점수를 계산한다."""
    gold_code = spec["gold_industry"]
    kw_list = to_watchlist(spec)
    cm_list = to_watchlist(spec, committee_only=True)
    scored = []
    for row in rows:
        full = evaluate(to_bill(row), kw_list)
        name_only = evaluate(to_bill(row, use_summary=False), kw_list)
        committee = evaluate(to_bill(row), cm_list)
        scored.append(
            {
                "row": row,
                "gold": gold_code in industries(row),
                "keyword": full is not None,
                "hits": keyword_hits(full),
                "keyword_name_only": name_only is not None,
                "name_hits": keyword_hits(name_only),
                "committee_only": committee is not None,
                "keyword_or_committee": full is not None or committee is not None,
            }
        )
    return scored


def counts_for(scored: list[dict], method: str, threshold: int | None = None) -> Counts:
    c = Counts()
    for s in scored:
        if threshold is None:
            predicted = s[method]
        else:
            predicted = len(s["hits"]) >= threshold
        c.add(predicted, s["gold"])
    return c


def snippet(row: dict[str, str], term: str, width: int = 18) -> str:
    """키워드가 어디서 걸렸는지 보여 주는 앞뒤 문맥."""
    for field in ("name", "summary_text", "committee"):
        text = row.get(field) or ""
        low = text.lower()
        if not term_in_text(low, term):
            continue
        needle = term.lower()
        if re.fullmatch(r"[a-z0-9][a-z0-9 .\-]*", needle):
            m = re.search(r"(?<![a-z0-9])" + re.escape(needle) + r"(?![a-z0-9])", low)
            i = m.start() if m else low.find(needle)
        else:
            i = low.find(needle)
        a, b = max(0, i - width), min(len(text), i + len(term) + width)
        ctx = text[a:b].replace("\n", " ")
        ctx = re.sub(r"\s+", " ", ctx).strip()
        return f"[{field}] …{ctx}…"
    return ""


# ---------------------------------------------------------------- 출력


def fmt(x: float) -> str:
    return "—" if math.isnan(x) else f"{x:.3f}"


def run() -> dict:
    gold_a = load_gold(GOLD_A)
    gold_b = load_gold(GOLD_B)
    specs = load_watchlists()
    assert len(gold_a) == 50, "A-02 평가자 A 정답은 50건이어야 합니다"

    metric_rows: list[dict] = []
    case_rows: list[dict] = []
    curves: dict[str, list[tuple[int, float, float]]] = {}
    METHODS = ("keyword", "keyword_name_only", "committee_only", "keyword_or_committee")
    micro = {m: Counts() for m in METHODS}

    for spec in specs:
        scored = score_rows(gold_a, spec)
        n_pos = sum(s["gold"] for s in scored)

        for method in METHODS:
            c = counts_for(scored, method)
            for k in ("tp", "fp", "fn", "tn"):
                setattr(micro[method], k, getattr(micro[method], k) + getattr(c, k))
            p_lo, p_hi = wilson(c.tp, c.tp + c.fp)
            r_lo, r_hi = wilson(c.tp, c.tp + c.fn)
            metric_rows.append(
                {
                    "gold_set": "A50",
                    "watchlist": spec["name"],
                    "gold_industry": spec["gold_industry"],
                    "method": method,
                    "threshold": 1 if method in ("keyword", "keyword_name_only") else "",
                    "positives": n_pos,
                    "alerts": c.tp + c.fp,
                    "tp": c.tp,
                    "fp": c.fp,
                    "fn": c.fn,
                    "tn": c.tn,
                    "precision": fmt(c.precision),
                    "precision_ci95": f"{fmt(p_lo)}–{fmt(p_hi)}",
                    "recall": fmt(c.recall),
                    "recall_ci95": f"{fmt(r_lo)}–{fmt(r_hi)}",
                    "f1": fmt(c.f1),
                }
            )

        max_hits = max((len(s["hits"]) for s in scored), default=1) or 1
        curve = []
        for t in range(1, max_hits + 1):
            c = counts_for(scored, "keyword", threshold=t)
            curve.append((t, c.precision, c.recall))
            if t > 1:
                metric_rows.append(
                    {
                        "gold_set": "A50",
                        "watchlist": spec["name"],
                        "gold_industry": spec["gold_industry"],
                        "method": "keyword",
                        "threshold": t,
                        "positives": n_pos,
                        "alerts": c.tp + c.fp,
                        "tp": c.tp,
                        "fp": c.fp,
                        "fn": c.fn,
                        "tn": c.tn,
                        "precision": fmt(c.precision),
                        "precision_ci95": "",
                        "recall": fmt(c.recall),
                        "recall_ci95": "",
                        "f1": fmt(c.f1),
                    }
                )
        curves[spec["name"]] = curve

        for s in scored:
            if s["keyword"] == s["gold"]:
                continue
            row = s["row"]
            case_rows.append(
                {
                    "watchlist": spec["name"],
                    "error": "FP(오탐)" if s["keyword"] else "FN(미탐)",
                    "bill_no": row["bill_no"],
                    "name": row["name"],
                    "committee": row["committee"],
                    "gold_industry_labels": row["industry_labels"],
                    "matched_keywords": ";".join(s["hits"]),
                    "matched_in_name_only": ";".join(s["name_hits"]),
                    "context": " | ".join(snippet(row, h) for h in s["hits"][:3]),
                    "committee_rule_hit": "Y" if s["committee_only"] else "N",
                }
            )

        # 정답 흔들림: 평가자 B 30건으로 같은 규칙을 다시 채점
        scored_b = score_rows(gold_b, spec)
        c = counts_for(scored_b, "keyword")
        scored_a30 = [s for s in scored if s["row"]["bill_id"] in {r["bill_id"] for r in gold_b}]
        c_a30 = counts_for(scored_a30, "keyword")
        for label, cc in (("A30", c_a30), ("B30", c)):
            metric_rows.append(
                {
                    "gold_set": label,
                    "watchlist": spec["name"],
                    "gold_industry": spec["gold_industry"],
                    "method": "keyword",
                    "threshold": 1,
                    "positives": cc.tp + cc.fn,
                    "alerts": cc.tp + cc.fp,
                    "tp": cc.tp,
                    "fp": cc.fp,
                    "fn": cc.fn,
                    "tn": cc.tn,
                    "precision": fmt(cc.precision),
                    "precision_ci95": "",
                    "recall": fmt(cc.recall),
                    "recall_ci95": "",
                    "f1": fmt(cc.f1),
                }
            )

    for method, c in micro.items():
        metric_rows.append(
            {
                "gold_set": "A50",
                "watchlist": "(micro 합계)",
                "gold_industry": "",
                "method": method,
                "threshold": 1 if method in ("keyword", "keyword_name_only") else "",
                "positives": c.tp + c.fn,
                "alerts": c.tp + c.fp,
                "tp": c.tp,
                "fp": c.fp,
                "fn": c.fn,
                "tn": c.tn,
                "precision": fmt(c.precision),
                "precision_ci95": "",
                "recall": fmt(c.recall),
                "recall_ci95": "",
                "f1": fmt(c.f1),
            }
        )

    METRICS_CSV.parent.mkdir(parents=True, exist_ok=True)
    with METRICS_CSV.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(metric_rows[0]))
        w.writeheader()
        w.writerows(metric_rows)
    with CASES_CSV.open("w", encoding="utf-8-sig", newline="") as f:
        fields = list(case_rows[0]) if case_rows else ["watchlist", "error"]
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(case_rows)

    drew = draw_curve(curves, metric_rows)
    return {"metrics": metric_rows, "cases": case_rows, "curves": curves, "figure": drew}


def draw_curve(curves: dict, metric_rows: list[dict]) -> bool:
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib import font_manager
    except ImportError:
        print("matplotlib 이 없어 그림은 건너뜁니다 (pip install -e .[viz])")
        return False

    for name in ("Malgun Gothic", "AppleGothic", "NanumGothic", "Noto Sans CJK KR", "Noto Sans CJK JP", "Noto Sans CJK SC"):
        if any(f.name == name for f in font_manager.fontManager.ttflist):
            plt.rcParams["font.family"] = name
            break
    plt.rcParams["axes.unicode_minus"] = False

    fig, ax = plt.subplots(figsize=(7, 5.5))
    colors = ["#2a6fdb", "#d9822b", "#2f9e66"]
    for (name, curve), color in zip(curves.items(), colors, strict=False):
        pts = [(r, p, t) for t, p, r in curve if not math.isnan(p)]
        if not pts:
            continue
        ax.plot([r for r, _, _ in pts], [p for _, p, _ in pts], "-o", color=color, label=name)
        same_point: dict[tuple[float, float], list[int]] = {}
        for r, p, t in pts:
            same_point.setdefault((r, p), []).append(t)
        for (r, p), ts in same_point.items():
            label = f"t≥{ts[0]}" if len(ts) == 1 else f"t≥{ts[0]}~{ts[-1]}"
            ax.annotate(label, (r, p), textcoords="offset points", xytext=(5, 4), fontsize=8, color=color)
        for m in metric_rows:
            if m["gold_set"] != "A50" or m["watchlist"] != name:
                continue
            if m["method"] in ("keyword_name_only", "committee_only") and m["precision"] != "—":
                marker = "s" if m["method"] == "committee_only" else "^"
                ax.scatter(float(m["recall"]), float(m["precision"]), marker=marker, s=60,
                           facecolors="none", edgecolors=color)
    ax.scatter([], [], marker="^", facecolors="none", edgecolors="gray", label="제목만(제안이유 없음)")
    ax.scatter([], [], marker="s", facecolors="none", edgecolors="gray", label="소관위원회만")
    ax.set_xlim(0, 1.05)
    ax.set_ylim(0, 1.05)
    ax.set_xlabel("재현율 (놓치지 않은 비율)")
    ax.set_ylabel("정밀도 (알림 중 맞는 비율)")
    ax.set_title("A-07 워치리스트 알림 PR — 정답 A-02 평가자 A 50건\n점수 = 매칭 키워드 수, t=1 이 현재 규칙")
    ax.grid(alpha=0.3)
    ax.legend(loc="lower left", fontsize=8)
    FIGURE.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(FIGURE, dpi=150)
    plt.close(fig)
    return True


def main() -> None:
    result = run()
    print("| 정답 | 워치리스트 | 방식 | t | 알림 | TP | FP | FN | 정밀도 | 재현율 | F1 |")
    print("|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for m in result["metrics"]:
        print(
            f"| {m['gold_set']} | {m['watchlist']} | {m['method']} | {m['threshold']} | {m['alerts']} | "
            f"{m['tp']} | {m['fp']} | {m['fn']} | {m['precision']} | {m['recall']} | {m['f1']} |"
        )
    print(f"\n오탐·미탐 {len(result['cases'])}건 → {CASES_CSV.relative_to(ROOT)}")
    if result["figure"]:
        print(f"그림 → {FIGURE.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
