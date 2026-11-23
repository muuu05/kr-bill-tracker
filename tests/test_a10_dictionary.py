"""A-10 확정 사전 파일과 커버리지 측정 테스트."""

import csv
import importlib.util
import sys
from pathlib import Path

from billtrack.sectors import COMMITTEE_DEFAULTS, SECTOR_CODES, SEED_DICTIONARY, load_dictionary

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "a10_dictionary", ROOT / "scripts" / "a10_dictionary.py"
)
a10 = importlib.util.module_from_spec(_spec)
sys.modules["a10_dictionary"] = a10  # dataclass 가 모듈을 찾을 수 있게
_spec.loader.exec_module(a10)


def test_committed_law_csv_matches_seed():
    # 커밋된 사전이 시작값과 같아야 기존 분석 결과(지문)가 그대로 유지된다
    assert load_dictionary(ROOT / "dictionaries" / "law_sector.csv") == SEED_DICTIONARY


def test_committed_committee_csv_matches_defaults():
    with (ROOT / "dictionaries" / "committee_sector.csv").open(
        encoding="utf-8-sig", newline=""
    ) as f:
        rows = list(csv.DictReader(f))
    got: dict[str, list[tuple[str, float]]] = {}
    for r in rows:
        assert r["sector"] in SECTOR_CODES
        got.setdefault(r["committee"], []).append((r["sector"], float(r["weight"])))
    assert {k: tuple(v) for k, v in got.items()} == COMMITTEE_DEFAULTS
    for pairs in COMMITTEE_DEFAULTS.values():
        assert abs(sum(w for _, w in pairs) - 1.0) < 1e-9


def test_export_roundtrip(tmp_path):
    law, com = tmp_path / "law.csv", tmp_path / "com.csv"
    n_law, n_com = a10.export(law, com)
    assert n_law == sum(len(v) for v in SEED_DICTIONARY.values())
    assert n_com == sum(len(v) for v in COMMITTEE_DEFAULTS.values())
    assert load_dictionary(law) == SEED_DICTIONARY
    for made, committed in ((law, "law_sector.csv"), (com, "committee_sector.csv")):
        # Windows 체크아웃(autocrlf)에서는 줄바꿈만 다를 수 있다
        expected = (ROOT / "dictionaries" / committed).read_bytes().replace(b"\r\n", b"\n")
        assert made.read_bytes() == expected


def test_measure_counts_each_bill_once():
    rows = [
        ("개인정보 보호법 일부개정법률안", "정무위원회"),  # 사전 우선 → TECH
        ("근로기준법 일부개정법률안(대안)", "환경노동위원회"),  # 사전(공통 법률), 위원회 이름 정리
        ("방송법 일부개정법률안", "과학기술정보방송통신위원회"),  # 위원회 기본값 → TECH
        ("OO 진상규명 특별법안", "OO 특별위원회"),
        ("주택법 일부개정법률안", None),  # 아직 위원회 미배정
        ("OO 파견 연장 동의안", "국방위원회"),  # 법률안 아님
        (
            "조세특례제한법 일부개정법률안",
            "과학기술정보방송통신위원회",
        ),  # 사전은 OTHER, 위원회로 TECH
    ]
    cov = a10.measure(rows)
    assert cov.total == 7
    assert sum(cov.by_source.values()) == cov.total
    assert dict(cov.by_source) == {
        "dictionary": 3,
        "committee": 1,
        "special": 1,
        "unassigned": 1,
        "not_a_law": 1,
    }
    assert cov.common_law_bills == 2
    assert (cov.tech_dictionary, cov.tech_any) == (1, 3)
    assert cov.laws_in_data == 6 and cov.dictionary_laws_seen == 3
    assert "dictionary" in a10.report(cov)
