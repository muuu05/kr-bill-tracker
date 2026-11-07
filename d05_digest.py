import sqlite3
from datetime import datetime, timedelta


def get_d3_alerts():
    conn = sqlite3.connect("bill_tracker.db")
    cursor = conn.cursor()

    # 마감일 D-3 날짜 계산
    target_date = (datetime.now().date() + timedelta(days=3)).strftime("%Y-%m-%d")

    cursor.execute(
        """
        SELECT bill_id, title, committee, end_date 
        FROM legislative_notices 
        WHERE end_date = ?
    """,
        (target_date,),
    )

    items = cursor.fetchall()
    conn.close()

    print(f"## 🚨 입법예고 마감 임박 (D-3) ({len(items)}건)\n")
    if not items:
        print("의견 제출 마감 D-3 해당하는 법안이 없습니다.")
    for item in items:
        print(f"- **[{item[0]}] {item[1]}** · 소관위: {item[2]}")
        print(f"  - 매칭 사유: 의견 마감 D-3 (마감일: {item[3]})\n")


if __name__ == "__main__":
    get_d3_alerts()