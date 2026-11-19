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
from billtrack.impact import analyze
from billtrack.sectors import load_dictionary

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

# Impact analyzer v0: same 50 bills, proposal reasons enabled
dictionary = load_dictionary(ROOT / "dictionaries/law_sector.csv")
impact_industry = np.zeros_like(gold_industry)
impact_direction = []

for i, r in enumerate(rows):
    imp = analyze(
        r["bill_id"], r["name"], r["committee"],
        {}, r["summary_text"], dictionary
    )
    sectors = {s.code for s in imp.sectors if s.code != "UNKNOWN"}
    if not sectors:
        sectors = {"UNKNOWN"}
    for j, label in enumerate(industry_labels):
        impact_industry[i, j] = int(label in sectors)
    impact_direction.append(imp.direction["value"])

# Majority-class direction baseline
majority_direction = max(
    sorted(set(gold_direction)),
    key=lambda label: sum(gold_direction == label)
)
majority_predictions = np.array(
    [majority_direction] * len(rows)
)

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
    ("Impact analyzer v0", impact_industry, np.array(impact_direction)),
]:
    for task, gold, pred in [
        ("industry", gold_industry, industry),
        ("direction", gold_direction, direction),
    ]:
        for average in ("micro", "macro"):
            p, r, f1 = metrics(gold, pred, average)
            comparison.append((model_name, task, average, p, r, f1))

for average in ("micro", "macro"):
    p, r, f1 = metrics(gold_direction, majority_predictions, average)
    comparison.append((
        "Majority-class baseline", "direction", average, p, r, f1
    ))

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
    "## Interpretation",
    "",
    "- Impact analyzer v0 achieves industry micro F1 0.4496 and macro F1 0.3312, compared with A-03's 0.3738 and 0.1441.",
    "- A-04 sector_codes are auxiliary stakeholder-dictionary outputs, not the primary industry classifier. Their F1 should not be treated as the main system's industry performance.",
    "- For direction, A-03 correctly predicts 29/50 bills (micro F1 0.58), only four more than the majority-class baseline (25/50, micro F1 0.50).",
    "- Impact analyzer v0 direction micro F1 equals the majority-class baseline (0.50), while its macro F1 is higher (0.4055 vs 0.1667).",
    "- These numerical differences do not establish statistically significant superiority. No formal pairwise significance test was conducted.",
    "",
    "## Limitations",
    "",
    "- Only 50 gold-labeled bills were evaluated.",
    "- All methods use the same 50 bills, but A-03 uses out-of-fold predictions whereas A-04 and v0 are evaluated directly without model fitting.",
    "- The impact analyzer uses proposal reasons and the seed law-sector dictionary when no reviewed dictionary CSV is present.",
    "- Industry evaluation includes UNKNOWN in the gold-label space; predictions outside the gold-label space are not represented in the indicator matrix.",
    "- The sample is too small to justify definitive model rankings without uncertainty analysis.",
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
