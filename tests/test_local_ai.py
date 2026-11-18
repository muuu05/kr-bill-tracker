"""A-04 대체: 외부 AI API 없이 3줄 요약·영향 대상 추출."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient
from sqlalchemy import func, select, update

from billtrack import api as api_mod
from billtrack.ai_output import validate_ai_output
from billtrack.local_ai import analyze_text, refresh, split_sentences, summarize
from billtrack.models import Bill, BillAiOutput

from .test_api import ingest

SUMMARY = """제안이유 및 주요내용

  현행법은 정보통신서비스 제공자로 하여금 정보보호 최고책임자를 지정하도록 규정하고 있음.
  그런데 최근 해킹 등 침해사고로 인한 개인정보 유출 사건이 빈번하게 발생하고 있음.
  이에 정보통신서비스 제공자는 침해사고정보 공유체계에 의무적으로 가입하도록 하려는 것임(안 제48조의2 신설).

주요내용

가. 소상공인의 정보보호 비용을 지원함(안 제5조).
나. 중소기업에 대한 보안 컨설팅을 지원하고 촉진함.
"""


def test_split_sentences_drops_headers_and_item_marks():
    sents = split_sentences(SUMMARY)
    texts = [s.text for s in sents]
    assert not any(t.startswith(("제안이유", "주요내용", "가.", "나.")) for t in texts)
    assert texts[3] == "소상공인의 정보보호 비용을 지원함(안 제5조)."
    assert sents[2].purpose and sents[3].in_main and not sents[0].in_main


def test_summary_keeps_source_order_and_purpose_sentence():
    picked = summarize(split_sentences(SUMMARY))
    assert len(picked) == 3
    assert [s.index for s in picked] == sorted(s.index for s in picked)
    assert any(s.purpose for s in picked)


def test_output_follows_a01_schema_and_quotes_source():
    out = analyze_text("정보통신망법 일부개정법률안", SUMMARY)
    validated, dropped = validate_ai_output(json.dumps(out, ensure_ascii=False), SUMMARY)
    assert dropped == 0 and validated == out
    assert len(out["summary_3lines"]) == 3
    assert "(안 제48조의2 신설)" not in " ".join(out["summary_3lines"])  # 조문 표시는 요약에서만 뺀다
    groups = {g["label"]: g for g in out["affected_groups"]}
    assert groups["정보통신서비스 제공자"]["sector_codes"] == ["TECH"]
    assert groups["정보통신서비스 제공자"]["direction"] == "규제강화"  # 근거: '의무적으로 가입'
    assert groups["소상공인"]["direction"] == "지원"
    flat = " ".join(SUMMARY.split())
    assert all(" ".join(g["evidence"].split()) in flat for g in out["affected_groups"])


def test_no_summary_means_no_output():
    assert analyze_text("법안", None) is None
    assert analyze_text("법안", "   ") is None


def test_short_summary_still_has_three_lines():
    out = analyze_text("짧은 법안", "제안이유\n  이에 소상공인 지원을 확대하려는 것임.")
    assert len(out["summary_3lines"]) == 3
    assert out["summary_3lines"][1] == "법안명: 짧은 법안"


def test_refresh_stores_skips_unchanged_and_api_returns_it(sf):
    ingest(sf, "ALLBILLV2_a949353f.json")
    with sf.begin() as s:
        bill_id = s.scalars(select(Bill.bill_id)).first()
        s.execute(update(Bill).where(Bill.bill_id == bill_id).values(summary_text=SUMMARY))
    st = refresh(sf)
    assert (st.updated, st.failed) == (1, 0)
    assert refresh(sf).unchanged == 1
    with sf() as s:
        assert s.scalar(select(func.count()).select_from(BillAiOutput)) == 1
    body = TestClient(api_mod.create_app(sf)).get(f"/bills/{bill_id}/impact").json()
    assert body["ai"]["summary_3lines"][0].startswith("현행법은")
