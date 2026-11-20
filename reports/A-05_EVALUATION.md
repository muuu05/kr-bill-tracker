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
| Impact analyzer v0 | industry | micro | 0.5472 | 0.3816 | 0.4496 |
| Impact analyzer v0 | industry | macro | 0.4315 | 0.4024 | 0.3312 |
| Impact analyzer v0 | direction | micro | 0.5000 | 0.5000 | 0.5000 |
| Impact analyzer v0 | direction | macro | 0.4129 | 0.4066 | 0.4055 |
| Majority-class baseline | direction | micro | 0.5000 | 0.5000 | 0.5000 |
| Majority-class baseline | direction | macro | 0.1250 | 0.2500 | 0.1667 |

## Citation fidelity

- Valid evidence citations: 52/52
- Exact substring match rate: 100.00%
- This verifies only literal quotation presence, not semantic faithfulness.

## Error cases

- 49 bills have at least one local AI industry/direction error.
- Five examples are saved in `outputs/a05/error_cases.csv`.

## Interpretation

- Impact analyzer v0 achieves industry micro F1 0.4496 and macro F1 0.3312, compared with A-03's 0.3738 and 0.1441.
- A-04 sector_codes are auxiliary stakeholder-dictionary outputs, not the primary industry classifier. Their F1 should not be treated as the main system's industry performance.
- For direction, A-03 correctly predicts 29/50 bills (micro F1 0.58), only four more than the majority-class baseline (25/50, micro F1 0.50).
- Impact analyzer v0 direction micro F1 equals the majority-class baseline (0.50), while its macro F1 is higher (0.4055 vs 0.1667).
- These numerical differences do not establish statistically significant superiority. No formal pairwise significance test was conducted.

## Limitations

- Only 50 gold-labeled bills were evaluated.
- All methods use the same 50 bills, but A-03 uses out-of-fold predictions whereas A-04 and v0 are evaluated directly without model fitting.
- The impact analyzer uses proposal reasons and the seed law-sector dictionary when no reviewed dictionary CSV is present.
- Industry evaluation includes UNKNOWN in the gold-label space; predictions outside the gold-label space are not represented in the indicator matrix.
- The sample is too small to justify definitive model rankings without uncertainty analysis.
- Gold industry labels may contain codes not emitted by local AI.
- Gold affected_groups is not sufficiently populated for group-name evaluation.
- A-03 is cross-validated while A-04 is deterministic, so this is not a controlled model-vs-model experiment.
- A-04 outputs are rule-based, not LLM-generated.
- The summary quality is not evaluated semantically; citation substring matching is only a narrow fidelity check.
