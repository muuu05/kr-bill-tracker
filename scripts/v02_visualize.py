
import sqlite3
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

PROJECT_ROOT = Path.cwd()
if not (PROJECT_ROOT / "data" / "billtrack.db").exists():
    PROJECT_ROOT = PROJECT_ROOT.parent

DB_PATH = PROJECT_ROOT / "data" / "billtrack.db"
OUT_DIR = PROJECT_ROOT / "reports" / "figures"
OUT_DIR.mkdir(parents=True, exist_ok=True)

# Korean font support on Windows
plt.rcParams["font.family"] = "Malgun Gothic"
plt.rcParams["axes.unicode_minus"] = False

with sqlite3.connect(DB_PATH) as conn:
    df = pd.read_sql_query(
        """
        SELECT bill_id, committee, proposed_on, proc_result
        FROM bills
        WHERE era = ?
        """,
        conn,
        params=("\uC81C22\uB300",),
    )

print("Total bills:", len(df))

# 1. Committee counts
committee_counts = (
    df["committee"]
    .fillna("미지정")
    .value_counts()
    .head(10)
    .sort_values()
)

fig, ax = plt.subplots(figsize=(11, 6))
committee_counts.plot.barh(ax=ax, color="#4878A8")
ax.set_title("제22대 국회 위원회별 법안 건수 (상위 10개)")
ax.set_xlabel("법안 수")
ax.set_ylabel("")
fig.tight_layout()
fig.savefig(OUT_DIR / "committee_counts.png", dpi=200)
plt.close(fig)

# 2. Monthly proposal trend
dates = pd.to_datetime(df["proposed_on"], errors="coerce")
monthly = (
    dates.dropna()
    .dt.to_period("M")
    .value_counts()
    .sort_index()
)

fig, ax = plt.subplots(figsize=(11, 5))
ax.plot(monthly.index.astype(str), monthly.values, marker="o")
ax.set_title("제22대 국회 월별 법안 발의 추이")
ax.set_xlabel("발의 월")
ax.set_ylabel("법안 수")
ax.tick_params(axis="x", rotation=60)
fig.tight_layout()
fig.savefig(OUT_DIR / "monthly_trend.png", dpi=200)
plt.close(fig)

# 3. Processing result distribution
results = (
    df["proc_result"]
    .fillna("처리결과 미기록")
    .value_counts()
    .sort_values()
)

fig, ax = plt.subplots(figsize=(11, 6))
results.plot.barh(ax=ax, color="#679C83")
ax.set_title("제22대 국회 법안 처리결과 분포")
ax.set_xlabel("법안 수")
ax.set_ylabel("")
fig.tight_layout()
fig.savefig(OUT_DIR / "processing_results.png", dpi=200)
plt.close(fig)

print("Saved 3 figures to:", OUT_DIR)


# 4. Monthly proposal trends by committee
trend_df = df.copy()
trend_df["month"] = pd.to_datetime(
    trend_df["proposed_on"], errors="coerce"
).dt.to_period("M")

top_committees = df["committee"].value_counts().head(5).index

trend = (
    trend_df[trend_df["committee"].isin(top_committees)]
    .groupby(["month", "committee"])
    .size()
    .unstack(fill_value=0)
    .sort_index()
)

fig, ax = plt.subplots(figsize=(12, 6))

for committee in trend.columns:
    ax.plot(
        trend.index.astype(str),
        trend[committee],
        marker="o",
        label=committee,
    )

ax.set_title("제22대 국회 주요 위원회별 월간 법안 발의 추이")
ax.set_xlabel("발의 월")
ax.set_ylabel("법안 수")
ax.tick_params(axis="x", rotation=60)
ax.legend(fontsize=9)
fig.tight_layout()
fig.savefig(OUT_DIR / "committee_monthly_trend.png", dpi=200)
plt.close(fig)

print("Saved committee monthly trend")