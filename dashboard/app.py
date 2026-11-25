"""B2B 법안 추적 대시보드 (V-03 법안 타임라인 · V-04 워치리스트).

    pip install -e ".[api,ui]"
    uvicorn --factory billtrack.api:create_app_from_env --port 8000    # 터미널 1
    streamlit run dashboard/app.py                                      # 터미널 2

API 주소는 환경변수 API_URL(기본 http://127.0.0.1:8000). 화면은 DB 를 직접 읽지 않고 D-07 API 만 호출한다.
"""

from __future__ import annotations

import os
from typing import Any

import httpx
import pandas as pd
import streamlit as st

from billtrack.dashboard_utils import change_lines, parse_terms, progress

API_URL = os.environ.get("API_URL", "http://127.0.0.1:8000").rstrip("/")
SOURCE_NOTE = "출처: 열린국회정보 Open API (open.assembly.go.kr)"

st.set_page_config(page_title="법안 추적", page_icon="🏛️", layout="wide")


# ----------------------------------------------------------------------------- API 호출
def api(method: str, path: str, **kwargs: Any) -> Any:
    try:
        res = httpx.request(method, f"{API_URL}{path}", timeout=15, **kwargs)
    except httpx.HTTPError:
        st.error(f"API 서버({API_URL})에 연결할 수 없습니다. uvicorn 이 켜져 있는지 확인하세요.")
        st.stop()
    if res.status_code >= 400:
        detail = res.json().get("detail") if res.headers.get("content-type", "").startswith("application/json") else res.text
        raise RuntimeError(str(detail))
    return res.json() if res.content else None


def bills_frame(items: list[dict[str, Any]]) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "의안번호": b["bill_no"],
                "법안명": b["name"],
                "소관위원회": b["committee"] or "미정",
                "제안자": b["proposer"],
                "제안일": b["proposed_on"],
                "단계": b["stage"],
                "처리결과": b["proc_result"] or "-",
                "대": b["era"],
            }
            for b in items
        ]
    )


# ----------------------------------------------------------------------------- V-03
def page_timeline() -> None:
    st.header("법안 타임라인")
    st.caption("법안을 골라 접수부터 공포까지 어디까지 왔는지, 수집 이후 무엇이 바뀌었는지 봅니다.")

    c1, c2, c3 = st.columns([3, 2, 1])
    q = c1.text_input("법안명 검색", placeholder="예: 개인정보, 인공지능")
    committee = c2.text_input("소관위원회", placeholder="예: 과학기술정보방송통신")
    era = c3.selectbox("대수", ["전체", "제22대", "제21대"])
    params: dict[str, Any] = {"limit": 50}
    if q:
        params["q"] = q
    if committee:
        params["committee"] = committee
    if era != "전체":
        params["era"] = era

    page = api("GET", "/bills", params=params)
    st.write(f"검색 결과 **{page['total']:,}건** (최신 제안일 순, 최대 50건 표시)")
    if not page["items"]:
        st.info("조건에 맞는 법안이 없습니다.")
        return

    frame = bills_frame(page["items"])
    picked = st.dataframe(
        frame, hide_index=True, use_container_width=True, on_select="rerun", selection_mode="single-row"
    )
    rows = picked.selection.rows if picked and picked.selection else []
    chosen = page["items"][rows[0]] if rows else page["items"][0]
    if not rows:
        st.caption("표에서 행을 고르면 그 법안을 보여 줍니다. 지금은 첫 번째 법안입니다.")

    detail = api("GET", f"/bills/{chosen['bill_id']}")
    st.divider()
    st.subheader(f"[{detail['bill_no']}] {detail['name'] or '(법안명 없음)'}")
    meta = st.columns(4)
    for col, (label, value) in zip(
        meta,
        [
            ("소관위원회", detail["committee"] or "미정"),
            ("제안일", detail["proposed_on"] or "-"),
            ("현재 단계", detail["stage"] or "-"),
            ("처리결과", detail["proc_result"] or "-"),
        ],
        strict=True,
    ):
        col.caption(label)
        col.markdown(f"**{value}**")
    st.caption(f"제안자: {detail['proposer'] or '-'}")

    ratio, current = progress(detail["steps"])
    st.progress(ratio, text=f"진행: {current}")

    left, right = st.columns([3, 2])
    with left:
        st.markdown("##### 단계별 일정")
        for step in detail["steps"]:
            mark = "✅" if step["done"] else "⬜"
            when = step["on"] or "—"
            result = f" · **{step['result']}**" if step["result"] else ""
            st.markdown(f"{mark} {step['label']} &nbsp; `{when}`{result}")
        st.caption("단계 라벨은 원본 필드 이름과 표본 값으로 해석한 것입니다(docs/API_NOTES.md).")
    with right:
        st.markdown("##### 수집 이후 변화 (UTC)")
        for item in detail["history"]:
            st.markdown(f"- `{item['at'][:16].replace('T', ' ')}` {item['label']}")
            for line in change_lines(item.get("changed") or {}):
                st.caption(line)
        if detail["link_url"]:
            st.link_button("의안정보시스템에서 원문 보기", detail["link_url"])

    if detail["summary_text"]:
        with st.expander("제안이유·주요내용 (원문)"):
            st.write(detail["summary_text"])


# ----------------------------------------------------------------------------- V-04
def page_watchlist() -> None:
    st.header("워치리스트")
    st.caption("관심 분야 조건을 입력하면 어떤 법안이 걸리는지 바로 미리 보고, 저장하면 매일 알림 대상이 됩니다.")

    with st.form("watch"):
        name = st.text_input("이름", placeholder="예: AI 규제 모니터링")
        c1, c2, c3 = st.columns(3)
        keywords = c1.text_area("키워드 (쉼표·줄바꿈으로 구분, 하나라도 있으면 해당)", placeholder="인공지능\nAI")
        excludes = c2.text_area("제외어 (하나라도 있으면 제외)", placeholder="지원")
        committees = c3.text_area("소관위원회 (부분 일치)", placeholder="과학기술")
        b1, b2 = st.columns(2)
        do_preview = b1.form_submit_button("미리보기", use_container_width=True)
        do_save = b2.form_submit_button("저장", type="primary", use_container_width=True)
    st.caption("규칙: 키워드와 소관위를 둘 다 쓰면 둘 다 맞아야 합니다(AND). 영문 키워드는 단어 단위로 찾습니다.")

    body = {
        "keywords": parse_terms(keywords),
        "exclude_keywords": parse_terms(excludes),
        "committees": parse_terms(committees),
    }
    if do_preview or do_save:
        try:
            if do_save:
                saved = api("POST", "/watchlists", json={"name": name, **body})
                st.success(f"'{saved['name']}' 를 저장했습니다. 다음 수집부터 알림이 만들어집니다.")
            res = api("POST", "/watchlists/preview", json={**body, "limit": 100})
        except RuntimeError as exc:
            st.error(f"처리하지 못했습니다: {exc}")
        else:
            st.write(f"현재 DB 기준 **{res['matched']:,}건**이 조건에 맞습니다.")
            if res["items"]:
                frame = bills_frame([m["bill"] for m in res["items"]])
                frame.insert(0, "매칭 사유", [" / ".join(m["reasons"]) for m in res["items"]])
                st.dataframe(frame, hide_index=True, use_container_width=True)

    st.divider()
    st.subheader("저장된 워치리스트")
    lists = api("GET", "/watchlists")
    if not lists:
        st.info("아직 없습니다.")
    for w in lists:
        with st.container(border=True):
            c1, c2 = st.columns([5, 1])
            c1.markdown(
                f"**{w['name']}** · 알림 {w['alert_count']}건  \n"
                f"키워드: {', '.join(w['keywords']) or '-'} · 제외어: {', '.join(w['exclude_keywords']) or '-'}"
                f" · 소관위: {', '.join(w['committees']) or '-'}"
            )
            if c2.button("삭제", key=f"del-{w['id']}"):
                api("DELETE", f"/watchlists/{w['id']}")
                st.rerun()

    recent = api("GET", "/alerts", params={"limit": 20})
    if recent:
        st.subheader("최근 알림")
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "워치리스트": a["watchlist"],
                        "의안번호": a["bill"]["bill_no"],
                        "법안명": a["bill"]["name"],
                        "사건": a["event"],
                        "사유": a["reason"],
                        "생성(UTC)": a["created_at"][:16].replace("T", " "),
                    }
                    for a in recent
                ]
            ),
            hide_index=True,
            use_container_width=True,
        )


# ----------------------------------------------------------------------------- 레이아웃
PAGES = {"법안 타임라인": page_timeline, "워치리스트": page_watchlist}
with st.sidebar:
    st.title("🏛️ 법안 추적")
    choice = st.radio("화면", list(PAGES))
    try:
        health = httpx.get(f"{API_URL}/health", timeout=5).json()
        st.caption(f"DB 법안 {health['bills']:,}건")
    except (httpx.HTTPError, ValueError):
        st.caption("API 연결 안 됨")
    st.caption(SOURCE_NOTE)

PAGES[choice]()
st.divider()
st.caption(SOURCE_NOTE + " · 이 화면은 의견·찬반을 제시하지 않습니다.")
