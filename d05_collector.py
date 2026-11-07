import os
import sqlite3

import requests
from dotenv import load_dotenv

load_dotenv()
API_KEY = os.getenv("ASSEMBLY_API_KEY")


def init_db():
    conn = sqlite3.connect("bill_tracker.db")
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS legislative_notices (
            bill_id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            committee TEXT,
            end_date TEXT,
            link TEXT
        )
    """)
    conn.commit()
    conn.close()


def fetch_and_save():
    if not API_KEY:
        print("⚠️ ASSEMBLY_API_KEY가 설정되지 않아 데이터 수집을 스킵합니다.")
        return

    url = f"https://open.assembly.go.kr/portal/openapi/nknalejkafmvgzmpt?KEY={API_KEY}&Type=json&pIndex=1&pSize=50"
    try:
        res = requests.get(url, timeout=10).json()
        rows = res.get("nknalejkafmvgzmpt", [{}, {"row": []}])[1].get("row", [])

        conn = sqlite3.connect("bill_tracker.db")
        cursor = conn.cursor()

        for item in rows:
            cursor.execute(
                """
                INSERT OR REPLACE INTO legislative_notices 
                (bill_id, title, committee, end_date, link)
                VALUES (?, ?, ?, ?, ?)
            """,
                (
                    item.get("BILL_NO"),
                    item.get("BILL_NAME"),
                    item.get("COMMITTEE"),
                    item.get("NOTI_END_DT"),
                    item.get("LINK_URL"),
                ),
            )

        conn.commit()
        conn.close()
        print(f"✅ 수집 완료: 입법예고 데이터 {len(rows)}건이 DB에 저장되었습니다.")
    except Exception as e:
        print(f"❌ 데이터 수집 중 오류 발생: {e}")


if __name__ == "__main__":
    init_db()
    fetch_and_save()