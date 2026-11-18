"""외부 AI API 없이 동작하는 요약·영향 대상 추출기 (작업 A-04 대체).

교수님 지침(11/18): Claude 등 외부 AI API 를 서비스에 쓰지 않는다. 그래서 A-01 출력 형식
(summary_3lines · affected_groups · confidence · needs_human_review)을 그대로 지키면서
이 컴퓨터 안에서만 계산하는 방법으로 바꿨다. 결과는 ai_output.validate_ai_output 으로 검사한다.

1. 3줄 요약: 추출 요약(TextRank). 제안이유를 문장으로 나누고, 문장끼리의 TF-IDF(글자 2~4-gram)
   코사인 유사도 그래프에서 PageRank 점수가 높은 문장을 고른다. '이에 …' 로 시작하는 목적 문장과
   주요내용 항목에는 가산점을 준다. 원문 문장을 그대로 쓰므로 원문에 없는 내용을 지어내지 않는다.
2. 영향 대상: 이해관계자 사전(정규식 → 업종 코드)으로 원문에서 대상을 찾고, 그 대상이 처음 나온
   문장을 근거(evidence)로 그대로 인용한다.
3. 영향 방향: 근거 문장에 영향 분석기(impact.py)와 같은 방향 규칙을 적용한다. 한 방향이 분명할
   때만 정하고, 아니면 '불명'.
한계: 문장 구조·부정 표현(예: '…를 폐지')을 이해하지 못한다. 그래서 confidence 는 high 를 쓰지
않고, 방향이 정해지지 않으면 사람이 확인하도록(needs_human_review) 표시한다.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from typing import Any

import numpy as np

from .ai_output import validate_ai_output
from .impact import DIRECTION_RULES

METHOD_VERSION = "local-textrank-v1"
MAX_LINE = 160
MAX_GROUPS = 5

_HEADER = re.compile(r"^\s*(제안이유(\s*및\s*주요내용)?|주요\s*내용|참고사항)\s*$")
_ITEM = re.compile(r"^\s*([가-하]\.|\d+\)|[①-⑳])\s*")
_SENT_END = re.compile(r"(?<=[함음임됨다])\.\s+")
_ARTICLE = re.compile(r"\s*\(안\s*제[^)]*\)")

# (표시 이름, 원문에서 찾을 표현, 업종 코드). 위에 있을수록 먼저 고른다.
GROUPS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("소상공인", r"소상공인", ()),
    ("중소기업", r"중소기업|중소벤처기업", ()),
    ("스타트업·벤처기업", r"창업기업|스타트업|벤처기업", ()),
    ("정보통신서비스 제공자", r"정보통신서비스\s*제공자|부가통신사업자|기간통신사업자", ("TECH",)),
    ("온라인 플랫폼 사업자", r"플랫폼\s*(사업자|운영자|이용사업자)?", ("TECH",)),
    ("개인정보처리자", r"개인정보처리자", ("TECH",)),
    ("인공지능 사업자", r"인공지능\s*(사업자|개발사업자|이용사업자)", ("TECH",)),
    ("전자상거래·통신판매업자", r"전자상거래|통신판매", ("TECH",)),
    ("방송사업자", r"방송사업자|방송사", ("TECH",)),
    ("금융회사", r"금융회사|금융기관|은행|보험회사|증권회사|여신전문금융", ("FINANCE",)),
    ("가상·디지털자산사업자", r"(가상|디지털)자산\s*(사업자|업자)", ("FINANCE",)),
    ("의료기관", r"의료기관|병원|약국|의료인", ("HEALTH",)),
    ("제약·의료기기 업체", r"의약품|의료기기", ("HEALTH",)),
    ("근로자", r"근로자|노동자", ("LABOR",)),
    ("사업주", r"사업주", ("LABOR",)),
    ("건설사업자", r"건설사업자|건설업자|시공자", ("CONSTRUCTION",)),
    ("운송사업자", r"운송사업자|화물|택시|여객자동차", ("TRANSPORT",)),
    ("에너지 사업자", r"전기사업자|발전사업자|에너지\s*사업자|가스\s*공급", ("ENERGY",)),
    ("제조업체", r"제조업자|제조업체|제조사", ("MANUFACTURING",)),
    ("농어업인", r"농업인|어업인|농어업인|임업인", ("AGRICULTURE",)),
    ("학교·교원", r"학교|교원|학생", ("EDUCATION",)),
    ("관광·숙박사업자", r"관광사업자|숙박업|여행업", ("TOURISM",)),
    ("공공기관·지방자치단체", r"공공기관|지방자치단체", ("PUBLIC",)),
    ("사회복지 대상자", r"장애인|노인|아동|사회복지시설", ("WELFARE",)),
    ("소비자·이용자", r"소비자|이용자|투자자", ()),
)
# 위 대상이 하나도 없을 때만 쓰는 일반 대상(업종은 정하지 않음)
FALLBACK_GROUP = ("기업·사업자(일반)", re.compile(r"사업자|기업|업체|영업"), ())
_GROUP_PATTERNS = tuple((label, re.compile(pat), codes) for label, pat, codes in GROUPS)


@dataclass(frozen=True)
class Sentence:
    text: str  # 원문 그대로(항목 기호만 뺌)
    index: int
    in_main: bool  # 주요내용 쪽 문장인가
    purpose: bool  # '이에 …' 목적 문장인가


def split_sentences(summary: str) -> list[Sentence]:
    """제안이유를 문장으로 나눈다. 머리말('제안이유', '주요내용')은 버리고, 항목 기호(가. 나.)는 뺀다."""
    out: list[Sentence] = []
    in_main = False
    for raw_line in summary.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if _HEADER.match(line):
            in_main = "주요" in line and "제안이유" not in line
            continue
        line = _ITEM.sub("", line)
        for part in _SENT_END.split(line):
            part = part.strip()
            if len(part) < 8:
                continue
            out.append(Sentence(part, len(out), in_main, part.startswith("이에")))
    return out


def _tfidf(texts: list[str]) -> np.ndarray:
    """글자 2~4-gram TF-IDF(L2 정규화). 문장 몇 개뿐이라 직접 계산한다(외부 모델 없음)."""
    grams = [
        [t[i : i + n] for n in (2, 3, 4) for i in range(len(t) - n + 1) if " " not in t[i : i + n]]
        for t in texts
    ]
    vocab: dict[str, int] = {}
    for gs in grams:
        for g in gs:
            vocab.setdefault(g, len(vocab))
    m = np.zeros((len(texts), max(len(vocab), 1)))
    for r, gs in enumerate(grams):
        for g in gs:
            m[r, vocab[g]] += 1
    df = (m > 0).sum(axis=0)
    m *= np.log((1 + len(texts)) / (1 + df)) + 1
    norms = np.linalg.norm(m, axis=1, keepdims=True)
    return m / np.where(norms == 0, 1, norms)


def textrank(sentences: list[Sentence], damping: float = 0.85, iters: int = 50) -> list[float]:
    n = len(sentences)
    if n <= 1:
        return [1.0] * n
    v = _tfidf([s.text for s in sentences])
    sim = v @ v.T
    np.fill_diagonal(sim, 0)
    rows = sim.sum(axis=1, keepdims=True)
    trans = np.divide(sim, rows, out=np.full_like(sim, 1 / n), where=rows > 0)
    score = np.full(n, 1 / n)
    for _ in range(iters):
        score = (1 - damping) / n + damping * trans.T @ score
    return score.tolist()


def _clean_line(text: str) -> str:
    line = " ".join(_ARTICLE.sub("", text).split())
    return line if len(line) <= MAX_LINE else line[: MAX_LINE - 1].rstrip() + "…"


def summarize(sentences: list[Sentence], k: int = 3) -> list[Sentence]:
    """점수 = TextRank + 목적 문장 0.5 + 주요내용 0.2 (순위를 정할 때만 씀). 고른 문장은 원문 순서로."""
    if not sentences:
        return []
    base = textrank(sentences)
    top = max(base) or 1
    score = [b / top + 0.5 * s.purpose + 0.2 * s.in_main for b, s in zip(base, sentences, strict=True)]
    picked = sorted(range(len(sentences)), key=lambda i: score[i], reverse=True)[:k]
    return [sentences[i] for i in sorted(picked)]


def sentence_direction(text: str) -> str:
    hits = {label: len(p.findall(text)) for label, p in DIRECTION_RULES}
    ranked = sorted(hits.items(), key=lambda kv: kv[1], reverse=True)
    return ranked[0][0] if ranked[0][1] > ranked[1][1] else "불명"


def find_groups(sentences: list[Sentence]) -> list[dict[str, Any]]:
    """이해관계자 사전으로 대상을 찾는다. 근거는 그 대상이 나온 문장(주요내용·목적 문장 우선) 원문 그대로."""
    order = sorted(sentences, key=lambda s: (not (s.in_main or s.purpose), s.index))
    found: list[dict[str, Any]] = []
    for label, pat, codes in _GROUP_PATTERNS:
        hit = next((s for s in order if pat.search(s.text)), None)
        if hit is None:
            continue
        found.append(
            {
                "label": label,
                "sector_codes": list(codes),
                "direction": sentence_direction(hit.text),
                "evidence": hit.text,
            }
        )
        if len(found) >= MAX_GROUPS:
            break
    if not found:
        label, pat, codes = FALLBACK_GROUP
        hit = next((s for s in order if pat.search(s.text)), None)
        if hit is not None:
            found.append(
                {"label": label, "sector_codes": list(codes), "direction": sentence_direction(hit.text), "evidence": hit.text}
            )
    return found


def analyze_text(name: str, summary: str | None) -> dict[str, Any] | None:
    """A-01 형식 결과. 제안이유가 없으면 None(지어내지 않는다)."""
    if not summary or not summary.strip():
        return None
    sentences = split_sentences(summary)
    if not sentences:
        return None
    lines = [_clean_line(s.text) for s in summarize(sentences)]
    while len(lines) < 3:  # 문장이 3개보다 적으면 법안명·안내로 채운다(형식상 3줄 필요)
        lines.append(f"법안명: {name}" if f"법안명: {name}" not in lines else "제안이유가 짧아 위 문장이 전부입니다.")
    groups = find_groups(sentences)
    decided = [g for g in groups if g["direction"] != "불명"]
    confidence = "medium" if len(sentences) >= 3 and decided else "low"
    raw = {
        "summary_3lines": lines,
        "affected_groups": groups,
        "confidence": confidence,
        "needs_human_review": not decided,
    }
    result, dropped = validate_ai_output(json.dumps(raw, ensure_ascii=False), summary)
    if dropped:  # 근거 인용이 원문과 어긋나면 사람이 보게 한다
        result["needs_human_review"] = True
    return result


def input_key(summary: str) -> str:
    return hashlib.sha256(f"{METHOD_VERSION}|{summary}".encode()).hexdigest()


@dataclass
class AiStats:
    checked: int = 0
    updated: int = 0
    unchanged: int = 0
    failed: int = 0


def refresh(session_factory: Any, *, force: bool = False, batch: int = 500) -> AiStats:
    """제안이유가 있는 법안의 결과를 저장한다. 제안이유·방법 버전이 바뀐 법안만 다시 계산."""
    from sqlalchemy import select

    from .models import Bill, BillAiOutput

    stats = AiStats()
    with session_factory() as session:
        stored = dict(session.execute(select(BillAiOutput.bill_id, BillAiOutput.input_key)).all())
        targets = session.execute(
            select(Bill.bill_id, Bill.name, Bill.summary_text).where(Bill.summary_text.is_not(None))
        ).all()
    pending: list[BillAiOutput] = []
    for bill_id, name, summary in targets:
        stats.checked += 1
        key = input_key(summary)
        if not force and stored.get(bill_id) == key:
            stats.unchanged += 1
            continue
        try:
            data = analyze_text(name or "", summary)
        except ValueError:
            stats.failed += 1
            continue
        if data is None:
            stats.unchanged += 1
            continue
        pending.append(BillAiOutput(bill_id=bill_id, input_key=key, method=METHOD_VERSION, data=data))
        stats.updated += 1
        if len(pending) >= batch:
            _save(session_factory, pending)
            pending = []
    _save(session_factory, pending)
    return stats


def _save(session_factory: Any, rows: list[Any]) -> None:
    if not rows:
        return
    with session_factory.begin() as session:
        for row in rows:
            session.merge(row)


def load_outputs(session: Any, bill_ids: list[str]) -> dict[str, dict[str, Any]]:
    from sqlalchemy import select

    from .models import BillAiOutput

    out: dict[str, dict[str, Any]] = {}
    for i in range(0, len(bill_ids), 900):
        part = bill_ids[i : i + 900]
        out.update(session.execute(select(BillAiOutput.bill_id, BillAiOutput.data).where(BillAiOutput.bill_id.in_(part))).all())
    return out
