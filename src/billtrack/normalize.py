"""응답 행 정리(전처리)와 핵심 컬럼 매핑.

원칙: 모르는 필드명을 아는 척하지 않는다.
  * 원본 행은 전부 보존한다(bills.raw). 정리는 '공백 문자열 → None' 한 가지뿐이다.
  * 핵심 컬럼은 FIELD_CANDIDATES 의 후보 이름 중 응답에 실제로 있는 첫 번째 필드로 채운다.
  * VERIFIED_FIELDS 는 개발 중 실제 호출로 이름을 확인한 필드, 나머지는 '후보'(미검증)다.
    실제 인증키로 `billtrack inspect ALLBILLV2` 를 실행하면 어떤 후보가 맞았는지 보고한다.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable
from datetime import date
from typing import Any

# 핵심 컬럼 ← 응답 필드 후보(앞쪽이 우선)
FIELD_CANDIDATES: dict[str, tuple[str, ...]] = {
    "bill_id": ("BILL_ID",),
    "bill_no": ("BILL_NO",),
    "name": ("BILL_NAME", "BILL_NM"),
    "committee": ("JRCMIT_NM", "COMMITTEE", "CMIT_NM", "COMMITTEE_NM"),
    "proposer_kind": ("PPSR_KND",),
    "proposer": ("PPSR", "PPSR_NM", "PROPOSER"),
    "proposed_on": ("PPSL_DT", "PROPOSE_DT"),
    "promulgated_on": ("PROM_DT",),
    "proc_result": ("RGS_CONF_RSLT", "LAW_PROC_RSLT", "JRCMIT_PROC_RSLT", "PROC_RESULT", "PROC_RESULT_CD", "PROC_RSLT"),
}

# 2026-10-14 개발 중 실제 응답으로 이름을 확인한 필드(ALLBILLV2 기준)
VERIFIED_FIELDS = frozenset(
    {
        "BILL_ID", "BILL_NO", "BILL_NM", "JRCMIT_NM", "PPSR_KND", "PPSR_NM", "PPSL_DT",
        "PPSL_SESS", "PROM_DT", "RGS_CONF_NM", "RGS_CONF_RSLT",
    }
)

REQUIRED_COLUMNS = ("bill_id", "bill_no")

DATE_COLUMNS = frozenset({"proposed_on", "promulgated_on"})

_DATE_RE = re.compile(r"^\s*(\d{4})[-./]?(\d{2})[-./]?(\d{2})")


class SchemaMismatch(ValueError):
    """응답 행에 필수 필드(BILL_ID/BILL_NO)가 없음 — API 명세가 바뀌었거나 다른 서비스 응답."""


def clean_value(value: Any) -> Any:
    """문자열 앞뒤 공백 제거, 비어 있으면 None. (예: 공백 한 칸 " " 이 들어 있는 필드 관찰됨)"""
    if isinstance(value, str):
        stripped = value.replace(" ", " ").strip()
        return stripped or None
    return value


def canonicalize(row: dict[str, Any]) -> dict[str, Any]:
    return {key: clean_value(value) for key, value in row.items()}


def row_hash(canon: dict[str, Any]) -> str:
    blob = json.dumps(canon, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def diff_fields(old: dict[str, Any], new: dict[str, Any]) -> dict[str, list[Any]]:
    """바뀐 필드만 {필드: [이전, 이후]} 로. 필드 의미를 몰라도 상태 변화를 포착할 수 있다."""
    keys = sorted(set(old) | set(new))
    return {key: [old.get(key), new.get(key)] for key in keys if old.get(key) != new.get(key)}


def parse_date(value: Any) -> date | None:
    """'YYYY-MM-DD', 'YYYYMMDD', 'YYYY.MM.DD' 및 뒤에 시각이 붙은 형태를 날짜로. 실패하면 None."""
    if not isinstance(value, str):
        return None
    match = _DATE_RE.match(value)
    if not match:
        return None
    year, month, day = (int(part) for part in match.groups())
    if year < 1900:
        return None
    try:
        return date(year, month, day)
    except ValueError:
        return None


def id_prefix(bill_id: str) -> str | None:
    """'PRC_A1234' → 'PRC', 'GOV_A1234' → 'GOV'. 밑줄이 없으면 None."""
    head, sep, _ = bill_id.partition("_")
    return head if sep else None


def pick(canon: dict[str, Any], candidates: Iterable[str]) -> tuple[str | None, Any]:
    for name in candidates:
        value = canon.get(name)
        if value is not None:
            return name, value
    return None, None


def resolve(canon: dict[str, Any]) -> dict[str, Any]:
    """정리된 행 → 핵심 컬럼 값. 필수 컬럼이 없으면 SchemaMismatch."""
    out: dict[str, Any] = {}
    for column, candidates in FIELD_CANDIDATES.items():
        _, value = pick(canon, candidates)
        if column in DATE_COLUMNS:
            value = parse_date(value)
        elif value is not None:
            value = str(value)
        out[column] = value
    for column in REQUIRED_COLUMNS:
        if not out.get(column):
            raise SchemaMismatch(
                f"필수 필드 {FIELD_CANDIDATES[column]} 이(가) 응답에 없습니다. "
                f"응답 키(일부): {sorted(canon)[:15]}"
            )
    return out


def clean_summary(text: str | None) -> str | None:
    """제안이유 텍스트의 줄바꿈·공백만 정리한다. 내용(특수문자 포함)은 고치지 않는다."""
    if text is None:
        return None
    lines = [line.rstrip() for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    cleaned = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    return cleaned or None


def field_report(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """`inspect` 용: 핵심 컬럼별로 어떤 후보 필드가 실제로 쓰였고 얼마나 채워졌는지."""
    report: list[dict[str, Any]] = []
    canon_rows = [canonicalize(r) for r in rows]
    for column, candidates in FIELD_CANDIDATES.items():
        used: str | None = None
        filled = 0
        for canon in canon_rows:
            name, value = pick(canon, candidates)
            if value is not None:
                filled += 1
                used = used or name
        report.append(
            {
                "column": column,
                "candidates": list(candidates),
                "used": used,
                "verified": used in VERIFIED_FIELDS if used else None,
                "filled": filled,
                "rows": len(canon_rows),
            }
        )
    return report
