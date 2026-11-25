"""섹터·기업 영향 보드 (작업 V-07) — 최종 시연의 핵심 화면.

    pip install -e ".[api,ui]"
    python scripts/seed_demo.py                                          # 데모 DB(가상 기업 2개 포함)
    DATABASE_URL=sqlite:///data/demo.db uvicorn --factory billtrack.api:create_app_from_env --port 8000
    streamlit run dashboard/impact_board.py

화면은 DB 를 직접 읽지 않고 조회 API(GET /sectors, /companies, /companies/{id}/impacts)만 호출한다.
API 주소는 환경변수 API_URL(기본 http://127.0.0.1:8000).
가상 기업 프로필은 시연용이며 실제 기업이 아니다. 결과는 관련 가능성이며 법률 자문이 아니다.
"""

from __future__ import annotations

import os
from typing import Any

import httpx
import pandas as pd
import streamlit as st

from billtrack.impact_view import (
    ai_lines,
    evidence_lines,
    level,
    notice_line,
    plain_sentence,
    sector_rows,
    split_groups,
    summary_metrics,
)
from billtrack.sectors import SECTOR_CODES

API_URL = os.environ.get("API_URL", "http://127.0.0.1:8000").rstrip("/")
BASIS = {"title_rule": "법안명 표현", "summary_rule": "제안이유 표현", "none": "판단 근거 없음"}
SOURCE_NOTE = "출처: 열린국회정보 Open API (open.assembly.go.kr)"
ASSEMBLY_BILL_URL = "https://likms.assembly.go.kr/bill/billDetail.do?billId={bill_id}"  # ALLBILLV2 LINK_URL 과 같은 형식

st.set_page_config(page_title="기업 영향 보드", page_icon="🏢", layout="wide")


def api(method: str, path: str, **kwargs: Any) -> Any:
    try:
        res = httpx.request(method, f"{API_URL}{path}", timeout=60, **kwargs)
    except httpx.HTTPError:
        st.error(f"API 서버({API_URL})에 연결할 수 없습니다. uvicorn 이 켜져 있는지 확인하세요.")
        st.stop()
    if res.status_code >= 400:
        is_json = res.headers.get("content-type", "").startswith("application/json")
        raise RuntimeError(str(res.json().get("detail") if is_json else res.text))
    return res.json() if res.content else None


@st.cache_data(ttl=300, show_spinner="업종별 법안을 세는 중…")
def load_sectors(era: str | None) -> list[dict[str, Any]]:
    return api("GET", "/sectors", params={"era": era} if era else {})


# ----------------------------------------------------------------------------- 사이드바: 기업 고르기·만들기
st.sidebar.header("기업 프로필")
companies = api("GET", "/companies")
if not companies:
    st.sidebar.info(
        "등록된 기업이 없습니다. 아래에서 만들거나 scripts/seed_demo.py 로 가상 기업을 넣으세요."
    )
names = {c["name"]: c for c in companies}
chosen = st.sidebar.selectbox("우리 회사", list(names) or ["(없음)"])
company = names.get(chosen)

with st.sidebar.expander("새 기업 프로필 만들기"):
    with st.form("new_company", clear_on_submit=True):
        name = st.text_input("이름", placeholder="예: 가상 핀테크 스타트업")
        codes = [c for c in SECTOR_CODES if c != "UNKNOWN"]
        sectors = st.multiselect(
            "업종(최대 3개)",
            codes,
            format_func=lambda c: f"{SECTOR_CODES[c]} ({c})",
            max_selections=3,
        )
        keywords = st.text_input("키워드(쉼표로 구분)", placeholder="예: 결제, 개인정보")
        exclude = st.text_input("제외어(쉼표로 구분)", placeholder="예: 방송")
        if st.form_submit_button("만들기"):
            try:
                api(
                    "POST",
                    "/companies",
                    json={
                        "name": name,
                        "sectors": sectors,
                        "keywords": [k.strip() for k in keywords.split(",") if k.strip()],
                        "exclude_keywords": [k.strip() for k in exclude.split(",") if k.strip()],
                    },
                )
                st.success("만들었습니다. 위 목록에서 고르세요.")
                st.rerun()
            except RuntimeError as e:
                st.error(str(e))

era = st.sidebar.selectbox("대수", ["제22대", "전체", "제21대"])
era_param = None if era == "전체" else era
include_ended = st.sidebar.checkbox("폐기·철회·부결된 법안도 보기", value=False)
limit = st.sidebar.slider("최대 표시 건수", 10, 100, 30, step=10)

# ----------------------------------------------------------------------------- 본문
st.title("🏢 우리 회사에 영향을 줄 수 있는 법안")
if company is None:
    st.stop()

tags = ", ".join(SECTOR_CODES.get(s, s) for s in company["sectors"]) or "업종 미지정"
st.caption(
    f"**{company['name']}** · 업종: {tags} · 키워드: {', '.join(company['keywords']) or '없음'}"
    + (f" · {company['note']}" if company.get("note") else "")
)

def load_impacts(status: str, n: int) -> dict[str, Any]:
    """status: pending = 공포 전(아직 바뀔 수 있음), settled = 이미 공포된 법. n = 받아 올 법률 수."""
    return api(
        "GET",
        f"/companies/{company['id']}/impacts",
        params={
            "include_ended": include_ended,
            "limit": n,
            "status": status,
            "per_law": True,  # 같은 법률 개정안은 하나로(잘라 내기 전에 API 가 묶음)
            **({"era": era_param} if era_param else {}),
        },
    )


# 공포 전 목록은 '우리 업종'과 '모든 기업 공통' 두 탭이 나눠 쓰므로 넉넉히 받아 탭마다 limit 개씩 자른다
page = load_impacts("pending", 200)
settled = load_impacts("settled", limit)
items: list[dict[str, Any]] = page["items"]

m = page.get("metrics") or summary_metrics(items)  # 상단 숫자는 관련 법안 전체(공포 포함) 기준
cols = st.columns(4)
for col, (label, value) in zip(cols, m.items(), strict=True):
    col.metric(label, f"{value:,}건")
st.caption(
    f"위 숫자는 관련 법안 전체 기준입니다. 아래 목록은 아직 바뀔 수 있는 법안(공포 전) {page['bills']:,}건과 "
    f"이미 공포된 법 {settled['bills']:,}건을 나누고, 같은 법률을 고치는 법안은 하나로 묶어 탭마다 우선순위 상위 {limit}개 법률을 보여 줍니다."
)

groups = {k: v[:limit] for k, v in split_groups(items).items()}
tab_ours, tab_common, tab_settled, tab_sectors = st.tabs(
    [
        f"우리 업종 · 진행 중 ({len(groups['우리 업종'])})",
        f"모든 기업 공통 ({len(groups['모든 기업 공통'])})",
        f"이미 확정된 법 ({len(settled['items'])})",
        "업종별 현황",
    ]
)


def render(group: list[dict[str, Any]]) -> None:
    if not group:
        st.info("이 조건에 맞는 법안이 없습니다.")
        return
    for rank, it in enumerate(group, start=1):
        more = it.get("same_law_more", 0)
        bill, imp = it["bill"], it["impact"]
        urg = imp["urgency"]
        badge = "🔴" if urg["score"] >= 0.6 else ("⚪" if urg["stage"].startswith("종료") else "🟡")
        head = f"{badge} {rank}. {bill['name']} · {urg['stage']} · 관련도 {level(it['relevance'])}"
        if more:
            head += f" · 같은 법률 개정안 {more}건 더"
        if it.get("notice"):
            head += f" · 📢 의견 제출 D-{it['notice']['days_left']}"
        if it.get("changed_this_week"):
            head += " · 🆕 이번 주 변동"
        with st.expander(head, expanded=rank <= 3):
            st.markdown(plain_sentence(it, company["name"], company["sectors"]))
            if line := notice_line(it):
                st.markdown(line)
            if lines := ai_lines(it):
                st.markdown("  \n".join(lines))
            c1, c2, c3 = st.columns(3)
            c1.markdown(
                f"**우선순위** {it['priority']:.2f}  \n관련도 {it['relevance']:.2f} × 진행도 {it['priority'] / it['relevance']:.2f}"
                + (" (의견 제출 마감 반영)" if it['priority'] / it['relevance'] > urg['score'] + 1e-9 else "")
            )
            direction = imp["direction"]
            c2.markdown(
                f"**영향 방향(추정)** {direction['value']}  \n근거: {BASIS.get(direction['basis'], direction['basis'])}"
            )
            c3.markdown(
                f"**의안번호** {bill['bill_no']}  \n소관위 {bill['committee'] or '미정'} · 제안일 {bill['proposed_on'] or '-'}"
            )
            st.markdown("**왜 이 법안이 떴나요?**")
            st.markdown("\n".join(f"- {line}" for line in evidence_lines(it)))
            st.markdown(
                f"[국회 의안정보시스템에서 원문 보기]({ASSEMBLY_BILL_URL.format(bill_id=bill['bill_id'])})"
            )


with tab_ours:
    st.caption("아직 공포 전이라 내용이 바뀔 수 있는 법안입니다. 입법예고 중이면 의견을 낼 수 있습니다.")
    render(groups["우리 업종"])
with tab_common:
    st.caption(
        "근로·공정거래·조세·중소기업 법률처럼 업종과 관계없이 모든 기업에 적용될 수 있는 법안입니다."
    )
    render(groups["모든 기업 공통"])
with tab_settled:
    st.caption("이미 공포돼 확정된 법입니다. 의견을 낼 단계는 지났으니 시행일과 준비할 일을 확인하세요.")
    render(settled["items"])
with tab_sectors:
    st.caption(
        "법률명 사전·소관위원회 기본값으로 나눈 업종별 법안 수입니다. 한 법안이 여러 업종에 들어갈 수 있습니다."
    )
    rows = sector_rows(load_sectors(era_param), company["sectors"])
    if rows:
        df = pd.DataFrame(rows)
        top = int(df["법안 수"].max())
        st.dataframe(
            df,
            hide_index=True,
            use_container_width=True,
            column_config={
                "법안 수": st.column_config.ProgressColumn(
                    "법안 수", format="%d", min_value=0, max_value=top
                ),
                "확정에 가까움(소관위 처리 이후)": st.column_config.ProgressColumn(
                    "확정에 가까움(소관위 처리 이후)", format="%d", min_value=0, max_value=top
                ),
                "우리 업종": st.column_config.CheckboxColumn("우리 업종"),
            },
        )
    else:
        st.info("법안 데이터가 없습니다.")

st.divider()
st.caption(f"{page['disclaimer']} · {SOURCE_NOTE}")
