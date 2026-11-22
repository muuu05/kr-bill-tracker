
from __future__ import annotations

import calendar
from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import inspect, select

from billtrack.config import Settings
from billtrack.d05_collector import notices
from billtrack.db import make_engine
from dashboard.v05.sample_data import get_sample_notices


def classify_deadline(end_date: date | None, today: date) -> str:
    """Return the status of a legislative notice deadline."""
    if end_date is None:
        return "unknown"

    days_left = (end_date - today).days

    if days_left < 0:
        return "overdue"
    if days_left == 0:
        return "today"
    if days_left == 1:
        return "1_day_left"
    if days_left <= 3:
        return "3_days_left"

    return "in_progress"


def days_remaining(end_date: date | None, today: date) -> int | None:
    """Return the number of days until the deadline."""
    if end_date is None:
        return None

    return (end_date - today).days


def sort_by_deadline(notice_list: list[dict]) -> list[dict]:
    """Sort notices by deadline, with unknown dates at the end."""
    return sorted(
        notice_list,
        key=lambda notice: (
            notice.get("end_date") is None,
            notice.get("end_date") or date.max,
        ),
    )


def get_today() -> date:
    """Return today's date using the configured timezone."""
    settings = Settings.from_env()
    return datetime.now(ZoneInfo(settings.timezone)).date()


def load_database_notices() -> tuple[list[dict], bool]:
    """Read legislative notices without creating or modifying tables."""
    settings = Settings.from_env()
    engine = make_engine(settings.database_url)

    try:
        if not inspect(engine).has_table(notices.name):
            return [], False

        query = select(
            notices.c.bill_id,
            notices.c.title,
            notices.c.committee,
            notices.c.end_date,
            notices.c.link,
        )

        with engine.connect() as connection:
            rows = connection.execute(query).mappings().all()

        return [dict(row) for row in rows], True

    finally:
        engine.dispose()


STATUS_LABELS = {
    "overdue": "기한 초과",
    "today": "오늘 마감",
    "1_day_left": "1일 남음",
    "3_days_left": "3일 이내",
    "in_progress": "진행 중",
    "unknown": "날짜 미정",
}


def render_calendar(notice_list: list[dict], today: date) -> None:
    """Render a monthly calendar with notice deadline counts."""
    import streamlit as st

    st.subheader("월별 입법예고 마감 달력")

    selected_month = st.date_input(
        "달력 기준 월 선택",
        value=today.replace(day=1),
        format="YYYY-MM-DD",
        help="선택한 날짜가 속한 달의 마감 일정을 표시합니다.",
    )

    year = selected_month.year
    month = selected_month.month

    deadline_counts: dict[date, int] = {}

    for notice in notice_list:
        deadline = notice.get("end_date")

        if deadline and deadline.year == year and deadline.month == month:
            deadline_counts[deadline] = deadline_counts.get(deadline, 0) + 1

    weekdays = ["월", "화", "수", "목", "금", "토", "일"]
    header = st.columns(7)

    for column, weekday in zip(header, weekdays, strict=True):
        column.markdown(f"**{weekday}**")

    for week in calendar.monthcalendar(year, month):
        columns = st.columns(7)

        for column, day in zip(columns, week, strict=True):
            with column:
                if day == 0:
                    st.write(" ")
                    continue

                current_date = date(year, month, day)
                count = deadline_counts.get(current_date, 0)

                if current_date == today:
                    st.markdown(f"**📍 {day}**")
                else:
                    st.write(day)

                if count:
                    st.caption(f"🔔 {count}건 마감")


def render_notice_list(notice_list: list[dict], today: date) -> None:
    """Render all notices sorted by deadline."""
    import streamlit as st

    st.subheader("입법예고 목록")

    sorted_notices = sort_by_deadline(notice_list)

    if not sorted_notices:
        st.info("표시할 입법예고가 없습니다.")
        return

    for notice in sorted_notices:
        end_date = notice.get("end_date")
        status = classify_deadline(end_date, today)
        remaining = days_remaining(end_date, today)

        with st.container(border=True):
            st.markdown(f"**{notice.get('title') or '제목 없음'}**")
            st.write(f"위원회: {notice.get('committee') or '미정'}")

            if end_date is None:
                st.write("마감일: 미정")
            else:
                st.write(f"마감일: {end_date.isoformat()}")

            if remaining is None:
                st.write(f"상태: {STATUS_LABELS[status]}")
            elif remaining < 0:
                st.write(
                    f"상태: {STATUS_LABELS[status]} "
                    f"({abs(remaining)}일 경과)"
                )
            elif remaining > 0:
                st.write(
                    f"상태: {STATUS_LABELS[status]} "
                    f"({remaining}일 남음)"
                )
            else:
                st.write(f"상태: {STATUS_LABELS[status]}")

            link = notice.get("link")

            if link:
                st.markdown(f"[입법예고 원문 보기]({link})")


def main() -> None:
    import streamlit as st

    st.set_page_config(
        page_title="입법예고 마감 달력",
        page_icon="📅",
        layout="wide",
    )

    st.title("📅 입법예고 마감 일정")
    st.caption("D-05 입법예고 데이터를 기반으로 한 마감 일정 관리")

    today = get_today()

    try:
        notice_list, table_exists = load_database_notices()
    except Exception as error:
        st.error(f"데이터베이스 연결 오류: {error}")
        return

    if not table_exists:
        st.warning(
            "데이터베이스에 legislative_notices 테이블이 없습니다. "
            "먼저 D-05 데이터 수집을 실행해야 합니다."
        )

        use_sample = st.checkbox(
            "샘플 데이터로 미리보기",
            value=True,
        )

        if not use_sample:
            return

        notice_list = get_sample_notices()
        st.info("현재는 실제 데이터가 아닌 샘플 데이터를 표시하고 있습니다.")

    else:
        st.success(
            f"데이터베이스에서 {len(notice_list)}건의 입법예고를 읽었습니다."
        )

    render_calendar(notice_list, today)

    st.divider()

    render_notice_list(notice_list, today)


if __name__ == "__main__":
    main()
