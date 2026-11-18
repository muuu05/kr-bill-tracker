# A-05. Baseline vs Local AI Evaluation

## Evaluation setup

- Dataset: A-02 annotator A gold labels, 50 unique bills
- A-03: TF-IDF + Logistic Regression, out-of-fold predictions
- A-04: local TextRank + rule-based extraction, evaluated on the same bills
- A-04 is not an external LLM; the original A-05 comparison is adapted accordingly
- Industry: multi-label sector code precision, recall, F1
- Direction: single bill-level label; local AI group directions are reduced to one label
- Local AI bill direction is '불명' if no single consistent decided direction exists
- A-03 is cross-validated; A-04 is evaluated directly without model fitting

## Precision, Recall, F1

| Model | Task | Average | Precision | Recall | F1 |
|---|---|---:|---:|---:|---:|
| A-03 TF-IDF baseline (OOF) | industry | micro | 0.6452 | 0.2632 | 0.3738 |
| A-03 TF-IDF baseline (OOF) | industry | macro | 0.2020 | 0.1199 | 0.1441 |
| A-03 TF-IDF baseline (OOF) | direction | micro | 0.5800 | 0.5800 | 0.5800 |
| A-03 TF-IDF baseline (OOF) | direction | macro | 0.4937 | 0.3582 | 0.3534 |
| A-04 local AI (in-sample) | industry | micro | 0.4231 | 0.1447 | 0.2157 |
| A-04 local AI (in-sample) | industry | macro | 0.3121 | 0.1626 | 0.1524 |
| A-04 local AI (in-sample) | direction | micro | 0.3800 | 0.3800 | 0.3800 |
| A-04 local AI (in-sample) | direction | macro | 0.3693 | 0.3482 | 0.2946 |

## Citation fidelity

- Valid evidence citations: 52/52
- Exact substring match rate: 100.00%
- This verifies only literal quotation presence, not semantic faithfulness.

## Error cases

- 49 bills have at least one local AI industry/direction error.
- Five examples are saved in `outputs/a05/error_cases.csv`.

## Limitations

- Only 50 gold-labeled bills were evaluated.
- Gold industry labels may contain codes not emitted by local AI.
- Gold affected_groups is not sufficiently populated for group-name evaluation.
- A-03 is cross-validated while A-04 is deterministic, so this is not a controlled model-vs-model experiment.
- A-04 outputs are rule-based, not LLM-generated.
- The summary quality is not evaluated semantically; citation substring matching is only a narrow fidelity check.
