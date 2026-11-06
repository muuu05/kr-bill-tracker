"""D-02 검증: API 의 제22대 전체 BILL_ID 와 로컬 DB(bills) 를 비교한다(인증키 필요, 약 23회 호출).

    python scripts/check_d02.py

결과 기록: docs/D-02.md
"""

import os
import sqlite3
from pathlib import Path

import httpx
from dotenv import load_dotenv

folder = Path(__file__).resolve().parents[1]  # 저장소 최상위(.env, data/)
load_dotenv(folder / ".env")
key = os.environ["ASSEMBLY_API_KEY"]

db_path = folder / "data" / "billtrack.db"
with sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True) as db:
    db_ids = {row[0] for row in db.execute("SELECT bill_id FROM bills")}

url = "https://open.assembly.go.kr/portal/openapi/ALLBILLV2"
seen = {}
rows_read = 0
page = 1
size = 1000

with httpx.Client(timeout=60) as client:
    while True:
        params = dict(KEY=key, Type="json", ERACO="제22대", pIndex=page, pSize=size)
        try:
            response = client.get(url, params=params)
            response.raise_for_status()
            data = response.json()
        except (httpx.HTTPError, ValueError):
            raise SystemExit(f"{page}페이지 요청 실패") from None

        if "ALLBILLV2" not in data:
            raise SystemExit(f"API 응답 코드: {data.get('RESULT', {}).get('CODE')}")

        head, body = data["ALLBILLV2"]
        total = int(head["head"][0]["list_total_count"])
        rows = body["row"]
        if page == 1:
            first_total = total
        if total != first_total:
            raise SystemExit("조회 도중 API 전체 건수가 바뀌었어. 다시 비교해야 해.")

        for index, row in enumerate(rows, 1):
            bill_id = row["BILL_ID"]
            position = f"{page}페이지 {index}번째 행"
            if bill_id in seen:
                print("중복 ID:", bill_id, "| 처음:", seen[bill_id], "| 다시:", position)
            else:
                seen[bill_id] = position

        rows_read += len(rows)
        if page * size >= total:
            break
        page += 1

api_ids = set(seen)
missing = api_ids - db_ids
extra = db_ids - api_ids

print("API 전체:", total, "| 읽은 행:", rows_read, "| 고유 ID:", len(api_ids))
print("DB 고유 ID:", len(db_ids))
print("API에만 있는 ID:", len(missing), "건", sorted(missing)[:5])
print("DB에만 있는 ID:", len(extra), "건", sorted(extra)[:5])
