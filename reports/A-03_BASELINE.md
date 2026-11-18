# A-03. TF-IDF + Linear Classifier Baseline

## Experiment setup

- Dataset: A-02 annotator A gold labels, 50 unique bills
- Features: bill name + committee + proposal reason
- TF-IDF: character 2-4 grams, fitted within each training fold
- Model: class-weighted Logistic Regression
- Industry: multi-label one-vs-rest binary classifiers, 5-fold KFold
- Direction: single-label Logistic Regression, 4-fold StratifiedKFold
- Random seed: 42

## Cross-validation F1

| Task | Averaging | Out-of-fold F1 |
|---|---|---:|
| industry | micro | 0.3738 |
| industry | macro | 0.1441 |
| direction | micro | 0.5800 |
| direction | macro | 0.3534 |

## Limitations

- Industry labels are highly imbalanced; PUBLIC and EDUCATION each have one positive example.
- Industry KFold is not multi-label stratified. Some folds lack positive training examples for rare labels.
- Single-class training folds use a constant predictor instead of fitting Logistic Regression.
- Annotator B labels overlap with A and are excluded to avoid duplicate bills.
- These are pooled out-of-fold F1 scores, not mean per-fold F1.
- Only 50 labeled bills were evaluated; generalization is uncertain.
- No model integration into the impact analyzer is performed in A-03 (D-11 scope).
