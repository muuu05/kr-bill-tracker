"""영향 분석기 평가 (작업 A-12): 사람이 만든 정답(A-02)과 분석기 결과를 비교한다.

질문 두 개에 숫자로 답한다.
  1. 제안이유 없이(법안명·소관위만) 업종과 영향 방향을 얼마나 맞히는가?
  2. 제안이유를 함께 쓰면 얼마나 나아지는가?

정답 CSV 형식은 docs/A02_LABELING_GUIDE.md 5절을 따른다.
  industry_labels: 업종 코드, 여러 개면 ';' 로 구분 (예: FINANCE;TECH)
  direction: 지원 / 규제강화 / 규제완화 / 불명
  notes: 공통 법률이면 COMMON_LAW:LABOR | COMMON_LAW:FAIR_TRADE | COMMON_LAW:TAX 를 포함
정답은 평가에만 쓰고 사전·규칙을 고치는 데 직접 쓰지 않는다(쓰면 같은 정답으로 다시 재는 것이 의미가 없다).
"""

from __future__ import annotations

import csv
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from .impact import analyze
from .sectors import SECTOR_CODES, LawDictionary

DIRECTIONS = ("지원", "규제강화", "규제완화", "불명")
GOLD_COMMON = ("LABOR", "FAIR_TRADE", "TAX")  # A-02 가이드가 정답에 쓰는 공통 법률 코드
_COMMON = re.compile(r"COMMON_LAW\s*:\s*(LABOR|FAIR_TRADE|TAX|SME)")


@dataclass(frozen=True)
class Gold:
    bill_id: str
    name: str
    committee: str | None
    summary: str | None
    sectors: frozenset[str]
    direction: str | None
    common_law: str | None


def load_gold(path: str | Path) -> list[Gold]:
    """정답 CSV → Gold 목록. 업종 칸이 빈 행(아직 채점 안 한 법안)은 건너뛴다."""
    out = []
    with Path(path).open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            labels = frozenset(
                x.strip().upper()
                for x in (row.get("industry_labels") or "").split(";")
                if x.strip()
            )
            if not labels:
                continue
            bad = labels - set(SECTOR_CODES)
            if bad:
                raise ValueError(f"{row.get('bill_id')}: 알 수 없는 업종 코드 {sorted(bad)}")
            direction = (row.get("direction") or "").strip() or None
            if direction and direction not in DIRECTIONS:
                raise ValueError(f"{row.get('bill_id')}: 알 수 없는 영향 방향 {direction!r}")
            m = _COMMON.search(row.get("notes") or "")
            out.append(
                Gold(
                    bill_id=row["bill_id"],
                    name=row.get("name") or "",
                    committee=(row.get("committee") or "").strip() or None,
                    summary=(row.get("summary_text") or "").strip() or None,
                    sectors=labels,
                    direction=direction,
                    common_law=m.group(1) if m else None,
                )
            )
    return out


@dataclass
class PRF:
    tp: int = 0
    fp: int = 0
    fn: int = 0

    @property
    def precision(self) -> float:
        return self.tp / (self.tp + self.fp) if self.tp + self.fp else 0.0

    @property
    def recall(self) -> float:
        return self.tp / (self.tp + self.fn) if self.tp + self.fn else 0.0

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if p + r else 0.0


@dataclass
class Result:
    n: int
    sector_micro: PRF
    sector_per_code: dict[str, PRF]
    top1_hit: int
    unknown_pred: int
    direction_n: int  # 정답 방향이 있는 법안 수
    direction_correct: int
    direction_decided: int  # 분석기가 '불명' 이 아닌 값을 낸 수
    direction_decided_correct: int
    direction_confusion: Counter[tuple[str, str]]
    common: PRF
    common_unscored: int = 0  # 분석기가 SME 등 정답 기준 밖의 공통 법률로 본 건수
    errors: list[dict[str, str]] = field(default_factory=list)

    @property
    def top1_accuracy(self) -> float:
        return self.top1_hit / self.n if self.n else 0.0

    @property
    def direction_accuracy(self) -> float:
        return self.direction_correct / self.direction_n if self.direction_n else 0.0

    @property
    def direction_coverage(self) -> float:
        return self.direction_decided / self.direction_n if self.direction_n else 0.0

    @property
    def direction_precision(self) -> float:
        """분석기가 방향을 정했을 때(불명 제외) 맞힌 비율."""
        return (
            self.direction_decided_correct / self.direction_decided
            if self.direction_decided
            else 0.0
        )


def evaluate(
    golds: Iterable[Gold],
    *,
    use_summary: bool,
    dictionary: LawDictionary | None = None,
) -> Result:
    golds = list(golds)
    micro = PRF()
    per: dict[str, PRF] = {}
    common = PRF()
    confusion: Counter[tuple[str, str]] = Counter()
    res = Result(len(golds), micro, per, 0, 0, 0, 0, 0, 0, confusion, common)

    for g in golds:
        imp = analyze(
            g.bill_id,
            g.name,
            g.committee,
            {},
            g.summary if use_summary else None,
            dictionary,
        )
        pred = [s.code for s in imp.sectors if s.code != "UNKNOWN"]
        pred_set = set(pred)
        gold_set = set(g.sectors) - {"UNKNOWN"}
        if not pred:
            res.unknown_pred += 1
        if pred and pred[0] in g.sectors:
            res.top1_hit += 1
        for code in pred_set | gold_set:
            p = per.setdefault(code, PRF())
            hit_p, hit_g = code in pred_set, code in gold_set
            for prf in (p, micro):
                prf.tp += hit_p and hit_g
                prf.fp += hit_p and not hit_g
                prf.fn += hit_g and not hit_p

        # A-02 정답 기준(가이드)에는 공통 법률이 LABOR·FAIR_TRADE·TAX 세 가지뿐이다.
        # 분석기의 SME(중소기업 지원 법률)는 정답이 표시할 방법이 없으므로 이 지표에서 따로 센다.
        pred_common = imp.common_law if imp.common_law in GOLD_COMMON else None
        if imp.common_law and pred_common is None:
            res.common_unscored += 1
        common.tp += bool(pred_common and g.common_law)
        common.fp += bool(pred_common and not g.common_law)
        common.fn += bool(g.common_law and not pred_common)

        got = imp.direction["value"]
        if g.direction:
            res.direction_n += 1
            confusion[(g.direction, got)] += 1
            res.direction_correct += got == g.direction
            if got != "불명":
                res.direction_decided += 1
                res.direction_decided_correct += got == g.direction

        sector_wrong = pred_set != gold_set
        direction_wrong = bool(g.direction) and got != g.direction
        if sector_wrong or direction_wrong:
            res.errors.append(
                {
                    "bill_id": g.bill_id,
                    "name": g.name,
                    "committee": g.committee or "",
                    "gold_sectors": ";".join(sorted(g.sectors)),
                    "pred_sectors": ";".join(pred) or "UNKNOWN",
                    "gold_direction": g.direction or "",
                    "pred_direction": got,
                    "direction_basis": imp.direction["basis"],
                }
            )
    return res


def _pct(x: float) -> str:
    return f"{x * 100:.1f}%"


def report(without: Result, with_summary: Result, *, source: str = "") -> str:
    """두 조건 비교 Markdown 보고서."""

    def row(label: str, a: str, b: str) -> str:
        return f"| {label} | {a} | {b} |"

    lines = [
        "# 영향 분석기 평가 (A-12)",
        "",
        f"- 정답: {source or '(경로 미기재)'} · 법안 {without.n}건",
        "- 비교: 제안이유 없이(법안명·소관위원회만) vs 제안이유 사용",
        "- 업종 판단은 v0 에서 제안이유를 쓰지 않으므로 두 조건의 업종 숫자는 같다. 차이는 영향 방향에서 난다.",
        "",
        "## 요약",
        "",
        "| 지표 | 제안이유 없이 | 제안이유 사용 |",
        "|---|---|---|",
        row(
            "업종 micro F1",
            _pct(without.sector_micro.f1),
            _pct(with_summary.sector_micro.f1),
        ),
        row(
            "업종 정밀도 / 재현율",
            f"{_pct(without.sector_micro.precision)} / {_pct(without.sector_micro.recall)}",
            f"{_pct(with_summary.sector_micro.precision)} / {_pct(with_summary.sector_micro.recall)}",
        ),
        row("1순위 업종 적중률", _pct(without.top1_accuracy), _pct(with_summary.top1_accuracy)),
        row(
            "업종 판단 불가(UNKNOWN) 비율",
            _pct(without.unknown_pred / without.n if without.n else 0),
            _pct(with_summary.unknown_pred / with_summary.n if with_summary.n else 0),
        ),
        row(
            "영향 방향 정확도(전체)",
            _pct(without.direction_accuracy),
            _pct(with_summary.direction_accuracy),
        ),
        row(
            "영향 방향을 정한 비율(불명 제외)",
            _pct(without.direction_coverage),
            _pct(with_summary.direction_coverage),
        ),
        row(
            "방향을 정했을 때 정확도",
            _pct(without.direction_precision),
            _pct(with_summary.direction_precision),
        ),
        row(
            "공통 법률 정밀도 / 재현율",
            f"{_pct(without.common.precision)} / {_pct(without.common.recall)}",
            f"{_pct(with_summary.common.precision)} / {_pct(with_summary.common.recall)}",
        ),
        row(
            "정답 기준 밖 공통 법률(SME 등, 지표 제외)",
            f"{without.common_unscored}건",
            f"{with_summary.common_unscored}건",
        ),
        "",
        "## 업종별 (제안이유 없이)",
        "",
        "| 업종 | 정답 수 | 정밀도 | 재현율 | F1 |",
        "|---|---|---|---|---|",
    ]
    per = sorted(without.sector_per_code.items(), key=lambda kv: -(kv[1].tp + kv[1].fn))
    for code, p in per:
        lines.append(
            f"| {SECTOR_CODES.get(code, code)} ({code}) | {p.tp + p.fn} | {_pct(p.precision)} | {_pct(p.recall)} | {_pct(p.f1)} |"
        )
    lines += [
        "",
        "## 영향 방향 혼동표 (제안이유 사용, 행=정답 / 열=분석기)",
        "",
        "| 정답 \\ 분석기 | " + " | ".join(DIRECTIONS) + " |",
        "|---|" + "---|" * len(DIRECTIONS),
    ]
    for gd in DIRECTIONS:
        cells = [str(with_summary.direction_confusion.get((gd, pd), 0)) for pd in DIRECTIONS]
        lines.append(f"| {gd} | " + " | ".join(cells) + " |")
    lines += [
        "",
        f"틀린 법안 목록: 제안이유 없이 {len(without.errors)}건, 제안이유 사용 {len(with_summary.errors)}건 (오류 CSV 참고).",
        "",
        "※ 정답은 사람 평가자 1인 기준일 수 있다. 평가자 간 일치도(A-02)와 함께 해석한다.",
    ]
    return "\n".join(lines) + "\n"


def write_errors(result: Result, path: str | Path) -> None:
    fields = [
        "bill_id",
        "name",
        "committee",
        "gold_sectors",
        "pred_sectors",
        "gold_direction",
        "pred_direction",
        "direction_basis",
    ]
    with Path(path).open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(result.errors)
