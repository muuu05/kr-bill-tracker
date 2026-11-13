"""대시보드(V-03·V-04)에서 쓰는 순수 함수. Streamlit 없이 테스트할 수 있게 분리했다."""

from __future__ import annotations

import re
from typing import Any

_SPLIT = re.compile(r"[,\n]")


def parse_terms(text: str | None) -> list[str]:
    """'인공지능, AI\n개인정보' → ['인공지능', 'AI', '개인정보'] (빈 값·중복 제거, 순서 유지)."""
    if not text:
        return []
    terms = [t.strip() for t in _SPLIT.split(text)]
    return list(dict.fromkeys(t for t in terms if t))


def progress(steps: list[dict[str, Any]]) -> tuple[float, str]:
    """도달한 마지막 단계까지의 비율과 그 단계 이름. 아무 단계도 없으면 (0, '정보 없음')."""
    if not steps:
        return 0.0, "정보 없음"
    last = -1
    for i, step in enumerate(steps):
        if step.get("done"):
            last = i
    if last < 0:
        return 0.0, "정보 없음"
    label = steps[last]["label"]
    if steps[last].get("result"):
        label += f" ({steps[last]['result']})"
    return (last + 1) / len(steps), label


def change_lines(changed: dict[str, list[Any]], limit: int = 6) -> list[str]:
    """{'FIELD': [이전, 이후]} → ['FIELD: 이전 → 이후', …] (너무 길면 자름)."""

    def short(v: Any) -> str:
        s = "∅" if v is None else str(v)
        return s if len(s) <= 30 else s[:29] + "…"

    lines = [f"{k}: {short(a)} → {short(b)}" for k, (a, b) in list(changed.items())[:limit]]
    if len(changed) > limit:
        lines.append(f"… 외 {len(changed) - limit}개 필드")
    return lines
