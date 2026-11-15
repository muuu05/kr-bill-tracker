"""영향 분석기 v0 (작업 A-11 초안): 제안이유 없이 법안명·소관위원회·진행 단계로 판단한다.

출력(법안 1건): 업종 점수와 근거 신호, 공통 법률 여부, 영향 방향, 시급도, 쉬운 설명 문장.
설계: Notion "영향 분석 알고리즘 설계 (제안이유 없이 동작)" 2·3절. 입력·출력 형식은 A-09 명세가 확정되면 맞춘다.

신호와 가중치(v0, 정답 데이터로 A-12 에서 조정 예정)
  · 법률명 사전 0.6  · 소관위원회 기본값 0.3  · 법안명 분류 모델(A-03, 있으면) 0.3
판단 결과는 '관련 가능성'이며 법률 자문이 아니다.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, field
from typing import Any

from .lawname import parse_bill_name
from .sectors import (
    COMMITTEE_DEFAULTS,
    COMMON_LAWS,
    SECTOR_CODES,
    LawDictionary,
    load_dictionary,
    normalize_committee,
)

W_DICT, W_COMMITTEE, W_MODEL = 0.6, 0.3, 0.3
MIN_SECTOR_SCORE = 0.25

# 법안명 분류 모델(A-03)을 붙일 자리: 법안명 → {업종 코드: 확률}
Classifier = Callable[[str], Mapping[str, float]]

DIRECTION_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("지원", re.compile(r"진흥|육성|지원|촉진|활성화|장려|보조")),
    ("규제강화", re.compile(r"금지|의무|처벌|벌칙|과태료|제한|규제\s*강화|강화|신고|허가제")),
    ("규제완화", re.compile(r"완화|면제|간소화|규제\s*특례|유예")),
)

ENDED_WORDS = ("폐기", "철회", "부결")
STAGE_SCORES = (  # (원본 필드, 단계 이름, 기본 시급도) — 뒤에 있을수록 많이 진행됨
    ("PPSL_DT", "접수", 0.3),
    ("JRCMIT_CMMT_DT", "소관위 회부", 0.4),
    ("JRCMIT_PROC_DT", "소관위 처리", 0.6),
    ("RGS_RSLN_DT", "본회의 의결", 0.8),
    ("PROM_DT", "공포", 0.9),
)


@dataclass
class SectorScore:
    code: str
    label: str
    score: float
    signals: list[str]


@dataclass
class Impact:
    bill_id: str
    law_name: str | None
    amend_type: str
    sectors: list[SectorScore]
    common_law: str | None  # LABOR | FAIR_TRADE | TAX | SME | None
    direction: dict[str, str]
    urgency: dict[str, Any]
    explanation: list[str]
    summary_used: bool = False
    disclaimer: str = field(
        default="관련 가능성과 판단 근거를 보여 주는 참고 정보이며 법률 자문이 아닙니다. 원문을 확인하고, 대응이 필요하면 전문가와 상의하세요."
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def score_for(self, codes: list[str]) -> float:
        return max((s.score for s in self.sectors if s.code in codes), default=0.0)


def _direction(name: str, summary: str | None) -> tuple[dict[str, str], str | None]:
    def hits(text: str) -> dict[str, int]:
        return {label: len(pat.findall(text)) for label, pat in DIRECTION_RULES}

    title = hits(name)
    found = [k for k, v in title.items() if v]
    if len(found) == 1:
        return {
            "value": found[0],
            "confidence": "medium",
            "basis": "title_rule",
        }, f"법안명 표현 → {found[0]} 추정"
    if summary:
        body = hits(summary)
        ranked = sorted(body.items(), key=lambda kv: kv[1], reverse=True)
        if ranked[0][1] > ranked[1][1]:  # 한 방향이 다른 방향보다 분명히 많을 때만
            label = ranked[0][0]
            return {
                "value": label,
                "confidence": "low",
                "basis": "summary_rule",
            }, f"제안이유 표현 → {label} 추정"
    return {"value": "불명", "confidence": "low", "basis": "none"}, None


def _urgency(raw: Mapping[str, Any], amend_type: str) -> dict[str, Any]:
    stage, score = "접수", 0.3
    for fld, name, s in STAGE_SCORES:
        if raw.get(fld):
            stage, score = name, s
    result = " ".join(
        str(raw.get(k) or "") for k in ("JRCMIT_PROC_RSLT", "RGS_CONF_RSLT", "PROC_RSLT")
    )
    ended = any(w in result for w in ENDED_WORDS)
    if ended:
        score = 0.1
    elif amend_type in ("제정", "전부개정"):
        score = min(1.0, score + 0.1)
    return {
        "score": round(score, 2),
        "stage": "종료(" + result.strip() + ")" if ended else stage,
        "amend_type": amend_type,
    }


def analyze(
    bill_id: str,
    name: str | None,
    committee: str | None,
    raw: Mapping[str, Any] | None = None,
    summary: str | None = None,
    dictionary: LawDictionary | None = None,
    classifier: Classifier | None = None,
) -> Impact:
    raw = raw or {}
    dictionary = dictionary if dictionary is not None else load_dictionary()
    parsed = parse_bill_name(name)
    law = parsed.law
    comm = normalize_committee(committee)

    scores: dict[str, float] = {}
    signals: dict[str, list[str]] = {}
    explanation: list[str] = []

    def add(code: str, value: float, signal: str) -> None:
        scores[code] = scores.get(code, 0.0) + value
        signals.setdefault(code, []).append(signal)

    if law and law in dictionary:
        for code, w in dictionary[law]:
            add(code, W_DICT * w, "law_dict")
        explanation.append(
            f"법률명 {law} → {', '.join(c for c, _ in dictionary[law])} (법률명 사전)"
        )
    if comm and comm in COMMITTEE_DEFAULTS:
        for code, w in COMMITTEE_DEFAULTS[comm]:
            add(code, W_COMMITTEE * w, "committee")
        explanation.append(
            f"소관위원회 {comm} → {', '.join(c for c, _ in COMMITTEE_DEFAULTS[comm])} (위원회 기본값)"
        )
    if classifier and name:
        best = sorted(classifier(name).items(), key=lambda kv: kv[1], reverse=True)[:2]
        for code, p in best:
            if code in SECTOR_CODES and p > 0:
                add(code, W_MODEL * p, "title_model")
        if best:
            explanation.append(f"법안명 분류 모델 → {best[0][0]} {best[0][1]:.2f}")

    sectors = sorted(
        (
            SectorScore(code, SECTOR_CODES[code], round(min(1.0, s), 2), signals[code])
            for code, s in scores.items()
            if s >= MIN_SECTOR_SCORE
        ),
        key=lambda x: x.score,
        reverse=True,
    )
    if not sectors:
        sectors = [SectorScore("UNKNOWN", SECTOR_CODES["UNKNOWN"], 0.0, [])]
        explanation.append("법률명 사전·위원회 정보만으로는 업종을 판단하기 어려움")

    common = COMMON_LAWS.get(law or "", (None, None))[0]
    if common:
        explanation.append("업종과 관계없이 모든 기업에 적용될 수 있는 공통 법률")

    # 개정안은 법률 이름(예: '…이용촉진 및 정보보호…')이 방향을 말해 주지 않으므로 이름 부분을 빼고 본다.
    # 제정안은 새 법의 이름 자체가 취지를 담으므로 그대로 본다.
    title = " ".join((name or "").split())
    if law and parsed.amend_type != "제정":
        title = title.replace(law, "", 1)
    direction, why = _direction(title, summary)
    if why:
        explanation.append(why)
    urgency = _urgency(raw, parsed.amend_type)
    explanation.append(f"진행 단계 {urgency['stage']} · {parsed.amend_type}")

    return Impact(
        bill_id=bill_id,
        law_name=law,
        amend_type=parsed.amend_type,
        sectors=sectors,
        common_law=common,
        direction=direction,
        urgency=urgency,
        explanation=explanation,
        summary_used=direction["basis"] == "summary_rule",
    )


def relevance(
    impact: Impact, sectors: list[str], keywords: list[str], text: str
) -> tuple[float, list[str]]:
    """기업 프로필(업종·키워드)과 법안의 관련도 0~1 과 이유."""
    reasons = []
    score = impact.score_for(sectors)
    if score:
        reasons.append(f"업종 일치 {score:.2f}")
    if impact.common_law:
        score = max(score, 0.5)
        reasons.append("모든 기업 공통 법률")
    hit = [k for k in keywords if k and k in text]
    if hit:
        score = min(1.0, score + 0.3)
        reasons.append("키워드: " + ", ".join(hit))
    return round(score, 2), reasons
