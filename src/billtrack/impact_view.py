"""섹터·기업 영향 보드(V-07)에서 쓰는 순수 함수. Streamlit 없이 테스트할 수 있게 분리했다.

입력은 조회 API 응답(GET /companies/{id}/impacts 의 items, GET /sectors)이다.
쉬운 설명 문장은 법률 자문이 아니라 '관련 가능성'을 알려 주는 안내문이다.
"""

from __future__ import annotations

from typing import Any

URGENT = 0.6  # 진행도 0.6 = 소관위 처리 이후(impact._urgency 의 단계 점수와 같은 기준)
SETTLED_STAGE = "공포"  # 이미 확정된 법

DIRECTION_TEXT = {
    "지원": "지원(혜택·사업 기회)이 늘어나는 쪽",
    "규제강화": "새 의무나 제재가 생기는 쪽",
    "규제완화": "기존 의무나 제한이 줄어드는 쪽",
}


def level(score: float) -> str:
    """관련도·진행도 0~1 → 높음/중간/낮음."""
    if score >= 0.7:
        return "높음"
    if score >= 0.4:
        return "중간"
    return "낮음"


def _josa(word: str, pair: tuple[str, str]) -> str:
    """받침 유무로 조사 고르기: ('을', '를'), ('이', '가'), ('은', '는')."""
    if not word:
        return pair[1]
    last = word[-1]
    if "가" <= last <= "힣":
        return pair[0] if (ord(last) - 0xAC00) % 28 else pair[1]
    return pair[0]  # 영문·숫자로 끝나면 받침 있는 쪽으로 읽힘(법, 안 등이 대부분)


def _matched_label(sectors: list[dict[str, Any]], company_sectors: list[str] | None) -> str | None:
    """법안 업종 중 기업이 등록한 업종과 겹치는 것(점수 높은 것). 기업 업종을 모르면 첫 업종."""
    if company_sectors is None:
        return sectors[0]["label"] if sectors else None
    hits = [s for s in sectors if s.get("code") in company_sectors]
    return max(hits, key=lambda s: s.get("score", 0))["label"] if hits else None


def plain_sentence(
    item: dict[str, Any],
    company_name: str | None = None,
    company_sectors: list[str] | None = None,
) -> str:
    """법안 하나를 대표·실무자가 바로 읽을 수 있는 2~3문장으로.

    예: '전기통신사업법을 일부 고치는 법안입니다. 우리 회사의 업종(정보통신·AI)과 관련될 가능성이
         높습니다. 지금 '소관위 처리' 단계까지 진행돼 확정에 가까워졌습니다. 내용을 미리 확인하세요.'

    company_sectors 를 주면 기업이 등록한 업종과 겹치는 업종 이름을 쓴다(A-09 명세 10절 7번).
    업종은 겹치지 않고 키워드로만 걸린 법안은 키워드를 근거로 말한다.
    """
    imp = item.get("impact") or {}
    law = imp.get("law_name")
    kind = imp.get("amend_type", "기타")
    who = f"{company_name}" if company_name else "우리 회사"

    if law and kind == "제정":
        first = f"{law}{_josa(law, ('을', '를'))} 새로 만드는 법안입니다."
    elif law and kind == "폐지":
        first = f"{law}{_josa(law, ('을', '를'))} 없애는 법안입니다."
    elif law and kind in ("일부개정", "전부개정"):
        how = "일부 고치는" if kind == "일부개정" else "전부 새로 고쳐 쓰는"
        first = f"{law}{_josa(law, ('을', '를'))} {how} 법안입니다."
    else:
        first = "법률안이 아닌 의안이거나 법률 이름을 읽을 수 없는 의안입니다."

    if item.get("group") == "모든 기업 공통":
        second = f"업종과 관계없이 {who}에도 적용될 수 있는 공통 법률입니다."
    else:
        verb = {"높음": "높습니다", "중간": "중간 정도입니다", "낮음": "낮습니다"}
        how_likely = verb[level(item.get("relevance", 0))]
        label = _matched_label(imp.get("sectors") or [], company_sectors)
        keywords = [
            r.split(":", 1)[1].strip() for r in item.get("reasons") or [] if r.startswith("키워드:")
        ]
        if label:
            second = f"{who}의 업종({label})과 관련될 가능성이 {how_likely}."
        elif keywords:
            second = f"{who}{_josa(who, ('이', '가'))} 등록한 키워드({keywords[0]})가 들어 있어 관련될 가능성이 {how_likely}."
        else:
            second = f"{who}{_josa(who, ('과', '와'))} 관련될 가능성이 {how_likely}."

    urg = imp.get("urgency") or {}
    stage = urg.get("stage", "접수")
    if stage.startswith("종료"):
        third = "이미 처리가 끝나(폐기·철회 등) 지금 대응할 필요는 낮습니다."
    elif stage == SETTLED_STAGE:
        third = "이미 공포돼 확정된 법입니다. 시행일과 우리 회사가 준비할 일을 확인하세요."
    elif urg.get("score", 0) >= URGENT:
        third = f"지금 '{stage}' 단계까지 진행돼 확정에 가까워졌습니다. 내용을 미리 확인하세요."
    else:
        third = f"지금은 '{stage}' 단계로, 진행 상황을 지켜보면 됩니다."

    direction = imp.get("direction") or {}
    if direction.get("value") in DIRECTION_TEXT:
        where = "제안이유 표현으로" if direction.get("basis") == "summary_rule" else "법안명으로"
        third += f" {where} 보면 {DIRECTION_TEXT[direction['value']]}입니다(추정)."
    return " ".join((first, second, third))


def split_groups(items: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """'우리 업종' / '모든 기업 공통' 으로 나누고 각 그룹 안에서 우선순위(관련도×진행도) 순서를 유지한다."""
    groups: dict[str, list[dict[str, Any]]] = {"우리 업종": [], "모든 기업 공통": []}
    for it in items:
        groups.setdefault(it.get("group", "우리 업종"), []).append(it)
    for g in groups.values():
        g.sort(key=lambda x: (x.get("priority", 0), bool(x.get("keyword_hit"))), reverse=True)
    return groups


def collapse_same_law(items: list[dict[str, Any]]) -> list[tuple[dict[str, Any], int]]:
    """같은 법률을 고치는 법안이 줄줄이 이어지지 않게 법률마다 첫 법안(우선순위가 가장 높은 것)만 남긴다.

    돌려주는 값: (대표 법안, 같은 법률 법안이 더 있는 수). 순서는 입력 순서(우선순위)를 따른다.
    법률명을 읽지 못한 의안은 각각 따로 둔다.
    """
    order: list[str] = []
    first: dict[str, dict[str, Any]] = {}
    count: dict[str, int] = {}
    for i, it in enumerate(items):
        law = (it.get("impact") or {}).get("law_name") or f"__bill_{i}"
        if law not in first:
            order.append(law)
            first[law] = it
            count[law] = 0
        else:
            count[law] += 1
    return [(first[k], count[k]) for k in order]


def summary_metrics(items: list[dict[str, Any]]) -> dict[str, int]:
    """보드 맨 위 숫자 4개(D-11 완료 기준 ④): 관련 법안·확정에 가까운 법안·의견 제출 가능·이번 주 변동."""
    urgent = sum(
        1
        for it in items
        if ((it.get("impact") or {}).get("urgency") or {}).get("score", 0) >= URGENT
    )
    return {
        "관련 법안": len(items),
        "확정에 가까운 법안": urgent,
        "의견 제출 가능": sum(1 for it in items if it.get("notice")),
        "이번 주 변동": sum(1 for it in items if it.get("changed_this_week")),
    }


def notice_line(it: dict[str, Any]) -> str | None:
    """입법예고 중이면 마감일과 의견 제출 링크 한 줄."""
    n = it.get("notice")
    if not n:
        return None
    left = "오늘 마감" if n["days_left"] == 0 else f"D-{n['days_left']}"
    line = f"📢 입법예고 중 · 의견 제출 마감 {n['end_date']} ({left})"
    return line + (f" · [의견 제출하러 가기]({n['link']})" if n.get("link") else "")


def sector_rows(
    counts: list[dict[str, Any]], highlight: list[str] | None = None
) -> list[dict[str, Any]]:
    """GET /sectors 응답 → 업종별 막대그래프용 행(법안 많은 순, UNKNOWN 은 맨 뒤)."""
    highlight = highlight or []
    rows = [
        {
            "업종": c["label"],
            "코드": c["code"],
            "법안 수": c["bills"],
            "확정에 가까움(소관위 처리 이후)": c["urgent"],
            "우리 업종": c["code"] in highlight,
        }
        for c in counts
    ]
    rows.sort(key=lambda r: (r["코드"] == "UNKNOWN", -r["법안 수"]))
    return rows


def evidence_lines(item: dict[str, Any]) -> list[str]:
    """'왜 이 법안이 떴나' 근거: 관련도 이유 + 분석기 설명(중복 제거)."""
    lines = list(item.get("reasons") or [])
    lines += list((item.get("impact") or {}).get("explanation") or [])
    return list(dict.fromkeys(lines))


def ai_lines(it: dict[str, Any]) -> list[str]:
    """3줄 요약과 영향 대상(근거 문장 인용)을 화면용 Markdown 줄로. 결과가 없으면 빈 목록."""
    ai = it.get("ai")
    if not ai:
        return []
    out = ["**📝 제안이유 3줄 요약** (원문 문장 발췌 · 자동, 외부 AI 미사용)"]
    out += [f"{i}. {line}" for i, line in enumerate(ai["summary_3lines"], start=1)]
    for g in ai.get("affected_groups", []):
        quote = g["evidence"] if len(g["evidence"]) <= 120 else g["evidence"][:119] + "…"
        out.append(f"- 영향 대상 **{g['label']}** · {g['direction']} — “{quote}”")
    if ai.get("needs_human_review"):
        out.append("- ⚠️ 자동 판단의 근거가 약합니다. 원문을 확인하세요.")
    return out
