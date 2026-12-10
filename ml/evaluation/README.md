# Fraud model evaluation

Run `python -m ml.pipelines.train` to train on 6,500 synthetic transactions by default. The calibration, validation, and held-out sets each contain 2,166 transactions from independent generator seeds. Every split uses a 6% target label rate. The model manifest and GitHub CI artifact contain the full measurements and the seeds.

## Phase 7 benchmark

| Model | Validation AP | Held-out AP | Held-out precision | Held-out recall | Held-out Brier |
| --- | ---: | ---: | ---: | ---: | ---: |
| Logistic Regression | 0.95450 | 0.96707 | 1.00000 | 0.89231 | 0.00570 |
| Random Forest | 0.99854 | 0.99815 | 1.00000 | 0.96923 | 0.00164 |
| XGBoost | 0.99954 | 0.99893 | 1.00000 | 0.96923 | 0.00156 |
| Isolation Forest | 0.91005 | 0.88585 | 0.50435 | 0.89231 | — |

Average precision compares fraud ranking across thresholds. Classifier precision and recall use a 0.50 probability cutoff. Isolation Forest reports precision and recall at its fitted anomaly threshold and has no probability Brier score. XGBoost had the highest validation average precision among the calibrated classifiers and was selected in this run. These results describe the synthetic sample and feature definitions.

The manifest records mean absolute SHAP contributions for the winning model in probability points. The individual score API stores the largest positive contributions against the same legitimate reference used by the benchmark. [Model serving and explanations](../../docs/model-governance.md)
