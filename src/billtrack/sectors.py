"""업종 코드, 위원회 이름 정리, 위원회 → 업종 기본값, 법률명 → 업종 사전 (작업 A-10 도구).

⚠ COMMITTEE_DEFAULTS 와 SEED_DICTIONARY 는 시작용 **초안**이다. A-10 에서 사람이 검토해
   dictionaries/law_sector.csv 로 확정한다(load_dictionary 로 읽음). 확정 전 결과는 신뢰도를 낮게 본다.
"""

from __future__ import annotations

import csv
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from .lawname import parse_bill_name

SECTOR_CODES: dict[str, str] = {
    "FINANCE": "금융·보험",
    "HEALTH": "의료·보건·제약",
    "TECH": "정보통신·AI",
    "ENERGY": "에너지·환경",
    "MANUFACTURING": "제조업·산업",
    "TRANSPORT": "교통·물류",
    "CONSTRUCTION": "건설·부동산",
    "AGRICULTURE": "농림·축산·수산",
    "EDUCATION": "교육·연구",
    "TOURISM": "관광·문화·콘텐츠",
    "LABOR": "노동·고용",
    "PUBLIC": "공공기관·행정",
    "WELFARE": "복지·사회보장",
    "OTHER": "기타",
    "UNKNOWN": "원문만으로 판단 불가",
}

# 제22대 중 이름이 바뀐 위원회는 하나로 센다(옛 이름 → 새 이름)
COMMITTEE_RENAMES: dict[str, str] = {
    "기획재정위원회": "재정경제기획위원회",
    "환경노동위원회": "기후에너지환경노동위원회",
    "여성가족위원회": "성평등가족위원회",
}


def normalize_committee(name: str | None) -> str | None:
    if not name or not name.strip():
        return None
    name = name.strip()
    return COMMITTEE_RENAMES.get(name, name)


def is_special_committee(name: str | None) -> bool:
    """특정 사건·법안 하나를 위해 만든 특별위원회(상임위원회가 아님)."""
    return bool(name) and "특별위원회" in name


# 위원회 → 업종 기본값 (초안). 가중치 합이 1 이 되게 둔다.
COMMITTEE_DEFAULTS: dict[str, tuple[tuple[str, float], ...]] = {
    "과학기술정보방송통신위원회": (("TECH", 1.0),),
    "정무위원회": (("FINANCE", 1.0),),
    "재정경제기획위원회": (("FINANCE", 1.0),),
    "보건복지위원회": (("HEALTH", 0.6), ("WELFARE", 0.4)),
    "기후에너지환경노동위원회": (("ENERGY", 0.5), ("LABOR", 0.5)),
    "국토교통위원회": (("CONSTRUCTION", 0.5), ("TRANSPORT", 0.5)),
    "농림축산식품해양수산위원회": (("AGRICULTURE", 1.0),),
    "산업통상자원중소벤처기업위원회": (("MANUFACTURING", 1.0),),
    "교육위원회": (("EDUCATION", 1.0),),
    "문화체육관광위원회": (("TOURISM", 1.0),),
    "행정안전위원회": (("PUBLIC", 1.0),),
    "법제사법위원회": (("PUBLIC", 1.0),),
    "국방위원회": (("PUBLIC", 1.0),),
    "외교통일위원회": (("PUBLIC", 1.0),),
    "국회운영위원회": (("PUBLIC", 1.0),),
    "정보위원회": (("PUBLIC", 1.0),),
    "성평등가족위원회": (("WELFARE", 1.0),),
}

# 업종과 관계없이 모든 기업(특히 중소기업)에 적용되는 공통 법률 → (공통 분류, 업종 코드)
# 법률명은 제22대 ALLBILLV2 법안명에서 실제로 확인한 이름만 넣었다.
COMMON_LAWS: dict[str, tuple[str, str]] = {
    "근로기준법": ("LABOR", "LABOR"),
    "남녀고용평등과 일·가정 양립 지원에 관한 법률": ("LABOR", "LABOR"),
    "산업안전보건법": ("LABOR", "LABOR"),
    "고용보험법": ("LABOR", "LABOR"),
    "노동조합 및 노동관계조정법": ("LABOR", "LABOR"),
    "산업재해보상보험법": ("LABOR", "LABOR"),
    "독점규제 및 공정거래에 관한 법률": ("FAIR_TRADE", "OTHER"),
    "하도급거래 공정화에 관한 법률": ("FAIR_TRADE", "OTHER"),
    "가맹사업거래의 공정화에 관한 법률": ("FAIR_TRADE", "OTHER"),
    "대규모유통업에서의 거래 공정화에 관한 법률": ("FAIR_TRADE", "OTHER"),
    "표시·광고의 공정화에 관한 법률": ("FAIR_TRADE", "OTHER"),
    "조세특례제한법": ("TAX", "OTHER"),
    "지방세특례제한법": ("TAX", "OTHER"),
    "소득세법": ("TAX", "OTHER"),
    "지방세법": ("TAX", "OTHER"),
    "법인세법": ("TAX", "OTHER"),
    "부가가치세법": ("TAX", "OTHER"),
    "소상공인 보호 및 지원에 관한 법률": ("SME", "OTHER"),
    "대·중소기업 상생협력 촉진에 관한 법률": ("SME", "OTHER"),
    "벤처투자 촉진에 관한 법률": ("SME", "OTHER"),
    "벤처기업육성에 관한 특별법": ("SME", "OTHER"),
    "중소기업진흥에 관한 법률": ("SME", "OTHER"),
    "중소기업협동조합법": ("SME", "OTHER"),
}

# 시연 업종(TECH) 핵심 법률 시작값. 나머지는 A-10 사전에서 채운다.
SEED_DICTIONARY: dict[str, tuple[tuple[str, float], ...]] = {
    "정보통신망 이용촉진 및 정보보호 등에 관한 법률": (("TECH", 1.0),),
    "개인정보 보호법": (("TECH", 1.0),),
    "전자상거래 등에서의 소비자보호에 관한 법률": (("TECH", 0.6), ("OTHER", 0.4)),
    "인공지능 발전과 신뢰 기반 조성 등에 관한 기본법": (("TECH", 1.0),),
    "전기통신사업법": (("TECH", 1.0),),
    **{law: ((code, 1.0),) for law, (_, code) in COMMON_LAWS.items()},
}

LawDictionary = dict[str, tuple[tuple[str, float], ...]]


def load_dictionary(path: str | Path | None = None) -> LawDictionary:
    """사람이 검토한 사전 CSV(law_name, sector, weight)를 읽어 시작값 위에 덮어쓴다.

    파일이 없으면 시작값만 돌려준다.
    """
    merged: dict[str, list[tuple[str, float]]] = {k: list(v) for k, v in SEED_DICTIONARY.items()}
    if path and Path(path).is_file():
        reviewed: dict[str, list[tuple[str, float]]] = defaultdict(list)
        with Path(path).open(encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                law, code = (row.get("law_name") or "").strip(), (row.get("sector") or "").strip()
                if not law or code not in SECTOR_CODES:
                    continue
                reviewed[law].append((code, float(row.get("weight") or 1.0)))
        merged.update(reviewed)
    return {k: tuple(v) for k, v in merged.items()}


@dataclass(frozen=True)
class DraftRow:
    law_name: str
    bills: int
    top_committee: str | None
    committee_share: float
    suggested_sector: str
    common_law: str
    source: str  # seed | committee | unknown


def build_dictionary_draft(rows: Iterable[tuple[str | None, str | None]]) -> list[DraftRow]:
    """(법안명, 소관위원회) 목록 → 법률명별 사전 초안. 사람이 검토할 순서(법안 많은 순)로 정렬.

    제안 업종: 시작값 사전에 있으면 그것, 없으면 가장 많이 맡은 위원회의 기본값, 그것도 없으면 UNKNOWN.
    """
    counts: Counter[str] = Counter()
    committees: dict[str, Counter[str]] = defaultdict(Counter)
    for name, committee in rows:
        law = parse_bill_name(name).law
        if not law:
            continue
        counts[law] += 1
        c = normalize_committee(committee)
        if c:
            committees[law][c] += 1

    out = []
    for law, n in counts.most_common():
        top, top_n = (committees[law].most_common(1) or [(None, 0)])[0]
        assigned = sum(committees[law].values())
        if law in SEED_DICTIONARY:
            sector, source = SEED_DICTIONARY[law][0][0], "seed"
        elif top in COMMITTEE_DEFAULTS:
            sector, source = COMMITTEE_DEFAULTS[top][0][0], "committee"
        else:
            sector, source = "UNKNOWN", "unknown"
        out.append(
            DraftRow(
                law_name=law,
                bills=n,
                top_committee=top,
                committee_share=round(top_n / assigned, 2) if assigned else 0.0,
                suggested_sector=sector,
                common_law=COMMON_LAWS.get(law, ("", ""))[0],
                source=source,
            )
        )
    return out
