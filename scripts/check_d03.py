"""D-03: 제안이유 확보율 및 데이터 품질 통계."""

import csv
import sqlite3
from pathlib import Path

DB_PATH = Path("data/billtrack.db")
OUTPUT_PATH = Path("docs/d03_summary_stats.csv")


def main():
    if not DB_PATH.is_file():
        raise FileNotFoundError(f"DB 파일이 없습니다: {DB_PATH}")

    with sqlite3.connect(DB_PATH) as conn:
        columns = {
            row[1]
            for row in conn.execute("PRAGMA table_info(bills)")
        }
        required = {"era", "summary_text"}
        if not required.issubset(columns):
            raise RuntimeError(
                f"필요한 DB 컬럼이 없습니다: {required - columns}"
            )

        rows = conn.execute(
            "SELECT summary_text FROM bills WHERE era = ?",
            ("제22대",),
        ).fetchall()

    total = len(rows)
    filled = sum(bool(text and text.strip()) for (text,) in rows)
    missing = total - filled
    broken = sum(
        "？" in text
        for (text,) in rows
        if text and text.strip()
    )

    def rate(count):
        return round(count / total * 100, 2) if total else 0.0

    stats = [
        ("전체 법안 수", total, 100.0 if total else 0.0),
        ("제안이유 확보", filled, rate(filled)),
        ("제안이유 누락", missing, rate(missing)),
        ("깨진 문자 포함", broken, rate(broken)),
    ]

    print("\nD-03 제안이유 품질 통계")
    print("-" * 45)

    for label, count, percent in stats:
        print(f"{label}: {count}건 ({percent:.2f}%)")

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)

    with OUTPUT_PATH.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["항목", "건수", "비율(%)"])
        writer.writerows(stats)

    print(f"\nCSV 저장 완료: {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
