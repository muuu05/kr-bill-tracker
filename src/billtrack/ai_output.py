import json

SECTOR_CODES = frozenset(
    'FINANCE HEALTH TECH ENERGY MANUFACTURING TRANSPORT CONSTRUCTION AGRICULTURE EDUCATION TOURISM LABOR PUBLIC WELFARE OTHER'.split()
)


def validate_ai_output(raw_json: str, summary_text: str) -> tuple[dict, int]:
    """모델 출력을 검사하고, 정리한 결과와 인용 오류로 제외한 항목 수를 반환한다."""
    source = " ".join(summary_text.split())
    if not source:
        raise ValueError("제안이유·주요내용이 비어 있습니다.")

    result = json.loads(raw_json)
    fields = {"summary_3lines", "affected_groups", "confidence", "needs_human_review"}
    if not isinstance(result, dict) or set(result) != fields:
        raise ValueError("출력은 지정한 네 필드를 가진 JSON 객체여야 합니다.")

    lines = result["summary_3lines"]
    if not isinstance(lines, list) or len(lines) != 3:
        raise ValueError("summary_3lines에는 요약 세 줄이 필요합니다.")
    for line in lines:
        if not isinstance(line, str) or not line.strip() or len(line.splitlines()) != 1:
            raise ValueError("요약 각 줄은 비어 있지 않은 한 줄의 문자열이어야 합니다.")

    if result["confidence"] not in ("low", "medium", "high"):
        raise ValueError("confidence 값이 올바르지 않습니다.")
    if not isinstance(result["needs_human_review"], bool):
        raise ValueError("needs_human_review는 true 또는 false여야 합니다.")

    groups = result["affected_groups"]
    if not isinstance(groups, list):
        raise ValueError("affected_groups는 배열이어야 합니다.")

    kept = []
    for group in groups:
        if not isinstance(group, dict) or set(group) != {"label", "sector_codes", "direction", "evidence"}:
            raise ValueError("영향 대상에는 label, direction, evidence가 필요합니다.")
        if not isinstance(group["label"], str) or not group["label"].strip():
            raise ValueError("영향 대상 이름이 비어 있습니다.")
        sector_codes = group["sector_codes"]
        if not isinstance(sector_codes, list) or any(
            not isinstance(code, str) or code not in SECTOR_CODES
            for code in sector_codes
        ):
            raise ValueError("Invalid sector_codes")

        if group["direction"] not in ("규제강화", "규제완화", "지원", "불명"):
            raise ValueError("direction 값이 올바르지 않습니다.")
        if not isinstance(group["evidence"], str):
            raise ValueError("evidence는 문자열이어야 합니다.")

        quote = " ".join(group["evidence"].split())
        if len(quote) >= 10 and quote in source:
            kept.append(group)

    result["affected_groups"] = kept
    return result, len(groups) - len(kept)