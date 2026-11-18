"""A-03: TF-IDF + linear classifier baseline with cross-validation."""

import csv
from pathlib import Path

import numpy as np
from sklearn.dummy import DummyClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score
from sklearn.model_selection import KFold, StratifiedKFold
from sklearn.pipeline import make_pipeline

ROOT = Path(__file__).resolve().parents[1]
INPUT = ROOT / "labels/a02_gold_A_50.csv"
OUTPUT = ROOT / "outputs/a03/cv_f1_scores.csv"
REPORT = ROOT / "reports/A-03_BASELINE.md"

with INPUT.open(encoding="utf-8-sig", newline="") as f:
    rows = list(csv.DictReader(f))

assert len(rows) == 50
assert len({r["bill_id"] for r in rows}) == len(rows)

texts = [
    " ".join([r["name"], r["committee"], r["summary_text"]])
    for r in rows
]
industry_sets = [
    set(x.strip() for x in r["industry_labels"].split(";") if x.strip())
    for r in rows
]
directions = np.array([r["direction"].strip() for r in rows])

labels = sorted(set().union(*industry_sets))
results = []
industry_predictions = np.zeros((len(rows), len(labels)), dtype=int)
industry_truth = np.array([
    [int(label in item) for label in labels]
    for item in industry_sets
])

def pipeline():
    return make_pipeline(
        TfidfVectorizer(analyzer="char", ngram_range=(2, 4), min_df=1),
        LogisticRegression(max_iter=2000, class_weight="balanced"),
    )

# Industry: 5-fold multi-label classification
industry_cv = KFold(n_splits=5, shuffle=True, random_state=42)

for train, test in industry_cv.split(texts):
    x_train = [texts[i] for i in train]
    x_test = [texts[i] for i in test]

    for j in range(len(labels)):
        y_train = industry_truth[train, j]

        if len(np.unique(y_train)) == 1:
            model = make_pipeline(
                TfidfVectorizer(analyzer="char", ngram_range=(2, 4)),
                DummyClassifier(strategy="constant", constant=int(y_train[0])),
            )
        else:
            model = pipeline()

        model.fit(x_train, y_train)
        industry_predictions[test, j] = model.predict(x_test)

results.extend([
    ("industry", "micro", f1_score(
        industry_truth, industry_predictions, average="micro", zero_division=0
    )),
    ("industry", "macro", f1_score(
        industry_truth, industry_predictions, average="macro", zero_division=0
    )),
])

# Direction: stratified 4-fold classification
direction_predictions = np.empty(len(rows), dtype=object)
direction_cv = StratifiedKFold(
    n_splits=4, shuffle=True, random_state=42
)

for train, test in direction_cv.split(texts, directions):
    model = pipeline()
    model.fit([texts[i] for i in train], directions[train])
    direction_predictions[test] = model.predict([texts[i] for i in test])

results.extend([
    ("direction", "micro", f1_score(
        directions, direction_predictions, average="micro", zero_division=0
    )),
    ("direction", "macro", f1_score(
        directions, direction_predictions, average="macro", zero_division=0
    )),
])

OUTPUT.parent.mkdir(parents=True, exist_ok=True)
with OUTPUT.open("w", encoding="utf-8-sig", newline="") as f:
    writer = csv.writer(f)
    writer.writerow(["task", "average", "f1"])
    for task, avg, score in results:
        writer.writerow([task, avg, f"{score:.4f}"])

report = [
    "# A-03. TF-IDF + Linear Classifier Baseline",
    "",
    "## Experiment setup",
    "",
    "- Dataset: A-02 annotator A gold labels, 50 unique bills",
    "- Features: bill name + committee + proposal reason",
    "- TF-IDF: character 2-4 grams, fitted within each training fold",
    "- Model: class-weighted Logistic Regression",
    "- Industry: multi-label one-vs-rest binary classifiers, 5-fold KFold",
    "- Direction: single-label Logistic Regression, 4-fold StratifiedKFold",
    "- Random seed: 42",
    "",
    "## Cross-validation F1",
    "",
    "| Task | Averaging | Out-of-fold F1 |",
    "|---|---|---:|",
]
for task, avg, score in results:
    report.append(f"| {task} | {avg} | {score:.4f} |")

report += [
    "",
    "## Limitations",
    "",
    "- Industry labels are highly imbalanced; PUBLIC and EDUCATION each have one positive example.",
    "- Industry KFold is not multi-label stratified. Some folds lack positive training examples for rare labels.",
    "- Single-class training folds use a constant predictor instead of fitting Logistic Regression.",
    "- Annotator B labels overlap with A and are excluded to avoid duplicate bills.",
    "- These are pooled out-of-fold F1 scores, not mean per-fold F1.",
    "- Only 50 labeled bills were evaluated; generalization is uncertain.",
    "- No model integration into the impact analyzer is performed in A-03 (D-11 scope).",
    "",
]
REPORT.parent.mkdir(parents=True, exist_ok=True)
REPORT.write_text("\n".join(report), encoding="utf-8")

print("A-03 complete")
for task, avg, score in results:
    print(f"{task:10s} {avg:5s} F1 = {score:.4f}")
print("Saved:", OUTPUT)
print("Saved:", REPORT)
