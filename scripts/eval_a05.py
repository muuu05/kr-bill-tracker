"""A-05: A-03 baseline vs A-04 local AI on the same 50 gold-labeled bills."""

import csv
from pathlib import Path

import numpy as np
from sklearn.dummy import DummyClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score, precision_score, recall_score
from sklearn.model_selection import KFold, StratifiedKFold
from sklearn.pipeline import make_pipeline

from billtrack.local_ai import analyze_text

ROOT = Path(__file__).resolve().parents[1]
INPUT = ROOT / "labels/a02_gold_A_50.csv"
OUT = ROOT / "outputs/a05"
REPORT = ROOT / "reports/A-05_EVALUATION.md"
OUT.mkdir(parents=True, exist_ok=True)

with INPUT.open(encoding="utf-8-sig", newline="") as f:
    rows = list(csv.DictReader(f))

assert len(rows) == 50
assert len({r["bill_id"] for r in rows}) == 50

texts = [
    " ".join([r["name"], r["committee"], r["summary_text"]])
    for r in rows
]
gold_sets = [
    set(x.strip() for x in r["industry_labels"].split(";") if x.strip())
    for r in rows
]
industry_labels = sorted(set().union(*gold_sets))
gold_industry = np.array([
    [int(label in item) for label in industry_labels]
    for item in gold_sets
])
gold_direction = np.array([r["direction"].strip() for r in rows])

def pipeline():
    return make_pipeline(
        TfidfVectorizer(analyzer="char", ngram_range=(2, 4), min_df=1),
        LogisticRegression(max_iter=2000, class_weight="balanced"),
    )

# A-03: out-of-fold predictions
baseline_industry = np.zeros_like(gold_industry)
for train, test in KFold(n_splits=5, shuffle=True, random_state=42).split(texts):
    x_train = [texts[i] for i in train]
    x_test = [texts[i] for i in test]
    for j in range(len(industry_labels)):
        y_train = gold_industry[train, j]
        if len(np.unique(y_train)) == 1:
            model = make_pipeline(
                TfidfVectorizer(analyzer="char", ngram_range=(2, 4)),
                DummyClassifier(strategy="constant", constant=int(y_train[0])),
            )
        else:
            model = pipeline()
        model.fit(x_train, y_train)
        baseline_industry[test, j] = model.predict(x_test)

baseline_direction = np.empty(len(rows), dtype=object)
for train, test in StratifiedKFold(
    n_splits=4, shuffle=True, random_state=42
).split(texts, gold_direction):
    model = pipeline()
    model.fit([texts[i] for i in train], gold_direction[train])
    baseline_direction[test] = model.predict([texts[i] for i in test])

# A-04: local AI predictions
local_industry = np.zeros_like(gold_industry)
local_direction = []
citation_total = 0
citation_valid = 0
error_candidates = []

for i, r in enumerate(rows):
    output = analyze_text(r["name"], r["summary_text"])
    groups = output["affected_groups"] if output else []

    predicted_sectors = set()
    directions = []
    for group in groups:
        predicted_sectors.update(group.get("sector_codes", []))
        directions.append(group.get("direction", "불명"))

        evidence = group.get("evidence", "")
        citation_total += 1
        citation_valid += int(bool(evidence) and evidence in r["summary_text"])

    for j, label in enumerate(industry_labels):
        local_industry[i, j] = int(label in predicted_sectors)

    decided = [d for d in directions if d != "불명"]
    predicted_direction = (
        decided[0] if decided and len(set(decided)) == 1 else "불명"
    )
    local_direction.append(predicted_direction)

    missing = sorted(gold_sets[i] - predicted_sectors)
    extra = sorted(predicted_sectors - gold_sets[i])
    if missing or extra or predicted_direction != gold_direction[i]:
        error_candidates.append({
            "bill_id": r["bill_id"],
            "name": r["name"],
            "gold_industry": ";".join(sorted(gold_sets[i])),
            "local_industry": ";".join(sorted(predicted_sectors)),
            "gold_direction": gold_direction[i],
            "local_direction": predicted_direction,
            "missing_sectors": ";".join(missing),
            "extra_sectors": ";".join(extra),
        })

def metrics(gold, pred, average):
    return (
        precision_score(gold, pred, average=average, zero_division=0),
        recall_score(gold, pred, average=average, zero_division=0),
        f1_score(gold, pred, average=average, zero_division=0),
    )

comparison = []
for model_name, industry, direction in [
    ("A-03 TF-IDF baseline (OOF)", baseline_industry, baseline_direction),
    ("A-04 local AI (in-sample)", local_industry, np.array(local_direction)),
]:
    for task, gold, pred in [
        ("industry", gold_industry, industry),
        ("direction", gold_direction, direction),
    ]:
        for average in ("micro", "macro"):
            p, r, f1 = metrics(gold, pred, average)
            comparison.append((model_name, task, average, p, r, f1))

with (OUT / "comparison.csv").open("w", encoding="utf-8-sig", newline="") as f:
    writer = csv.writer(f)
    writer.writerow(["model", "task", "average", "precision", "recall", "f1"])
    for row in comparison:
        writer.writerow([row[0], row[1], row[2], *[f"{x:.4f}" for x in row[3:]]])

with (OUT / "error_cases.csv").open("w", encoding="utf-8-sig", newline="") as f:
    writer = csv.DictWriter(f, fieldnames=[
        "bill_id", "name", "gold_industry", "local_industry",
        "gold_direction", "local_direction", "missing_sectors", "extra_sectors"
    ])
    writer.writeheader()
    writer.writerows(error_candidates[:5])

citation_rate = citation_valid / citation_total if citation_total else 0

report = [
    "# A-05. Baseline vs Local AI Evaluation",
    "",
    "## Evaluation setup",
    "",
    "- Dataset: A-02 annotator A gold labels, 50 unique bills",
    "- A-03: TF-IDF + Logistic Regression, out-of-fold predictions",
    "- A-04: local TextRank + rule-based extraction, evaluated on the same bills",
    "- A-04 is not an external LLM; the original A-05 comparison is adapted accordingly",
    "- Industry: multi-label sector code precision, recall, F1",
    "- Direction: single bill-level label; local AI group directions are reduced to one label",
    "- Local AI bill direction is '불명' if no single consistent decided direction exists",
    "- A-03 is cross-validated; A-04 is evaluated directly without model fitting",
    "",
    "## Precision, Recall, F1",
    "",
    "| Model | Task | Average | Precision | Recall | F1 |",
    "|---|---|---:|---:|---:|---:|",
]
for model, task, avg, p, r, f1 in comparison:
    report.append(f"| {model} | {task} | {avg} | {p:.4f} | {r:.4f} | {f1:.4f} |")

report += [
    "",
    "## Citation fidelity",
    "",
    f"- Valid evidence citations: {citation_valid}/{citation_total}",
    f"- Exact substring match rate: {citation_rate:.2%}",
    "- This verifies only literal quotation presence, not semantic faithfulness.",
    "",
    "## Error cases",
    "",
    f"- {len(error_candidates)} bills have at least one local AI industry/direction error.",
    "- Five examples are saved in `outputs/a05/error_cases.csv`.",
    "",
    "## Limitations",
    "",
    "- Only 50 gold-labeled bills were evaluated.",
    "- Gold industry labels may contain codes not emitted by local AI.",
    "- Gold affected_groups is not sufficiently populated for group-name evaluation.",
    "- A-03 is cross-validated while A-04 is deterministic, so this is not a controlled model-vs-model experiment.",
    "- A-04 outputs are rule-based, not LLM-generated.",
    "- The summary quality is not evaluated semantically; citation substring matching is only a narrow fidelity check.",
]
REPORT.write_text("\n".join(report) + "\n", encoding="utf-8")

print("A-05 complete")
for model, task, avg, p, r, f1 in comparison:
    print(f"{model} | {task} | {avg} | P={p:.4f} R={r:.4f} F1={f1:.4f}")
print(f"Citation fidelity: {citation_valid}/{citation_total} ({citation_rate:.2%})")
print(f"Error cases saved: {min(len(error_candidates), 5)}")
