"""법안명에서 대상 법률명과 개정 유형을 뽑는다 (작업 D-10).

예
    "전기통신사업법 일부개정법률안"            → 전기통신사업법 / 일부개정
    "개인정보 보호법 일부개정법률안(대안)"      → 개인정보 보호법 / 일부개정 / 대안
    "인공지능 데이터센터 산업 진흥에 관한 특별법안" → 인공지능 데이터센터 산업 진흥에 관한 특별법 / 제정
    "OO에 관한 법률 폐지법률안"               → OO에 관한 법률 / 폐지

법률안이 아닌 의안(결의안·동의안 등)은 law=None, amend_type="기타" 로 돌려준다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

AMEND_TYPES = ("제정", "일부개정", "전부개정", "폐지", "기타")

_TRAILING_PARENS = re.compile(r"\s*[\(（][^()（）]*[\)）]\s*$")
_AMEND = re.compile(r"^(?P<law>.+?)\s*(?P<kind>일부개정|전부개정|폐지)\s*법률안$")


@dataclass(frozen=True)
class ParsedName:
    law: str | None
    amend_type: str
    alternative: bool  # 위원회 대안(…(대안))
    tags: tuple[str, ...]  # 떼어 낸 꼬리표, 예: ("대안",)


def _strip_tags(name: str) -> tuple[str, list[str]]:
    tags: list[str] = []
    while True:
        m = _TRAILING_PARENS.search(name)
        if not m:
            return name, tags
        tags.insert(0, m.group(0).strip().strip("()（）").strip())
        name = name[: m.start()]


def parse_bill_name(name: str | None) -> ParsedName:
    text = " ".join((name or "").split())
    body, tags = _strip_tags(text)
    alternative = any(t == "대안" or t.endswith("대안") for t in tags)

    m = _AMEND.match(body)
    if m:
        return ParsedName(m.group("law").strip(), m.group("kind"), alternative, tuple(tags))
    if body.endswith("법률안"):
        return ParsedName(body[: -len("안")].strip(), "제정", alternative, tuple(tags))
    if body.endswith("법안"):
        return ParsedName(body[: -len("안")].strip(), "제정", alternative, tuple(tags))
    return ParsedName(None, "기타", alternative, tuple(tags))
