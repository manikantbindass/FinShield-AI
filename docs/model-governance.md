# Fraud model governance

> **FinShield AI is an independent open-source reference implementation. It is not affiliated with, endorsed by, or operated by the Reserve Bank of India (RBI), the Government of India, or any financial institution. The project uses synthetic/demo data and publicly available information for research, education, and engineering purposes.**

## Train and compare

```bash
python -m ml.pipelines.train --observations 6500
```

Logistic Regression, Random Forest, and XGBoost produce classifier probabilities. A sigmoid calibrator fits each classifier's outputs on a separate synthetic sample. Isolation Forest learns from legitimate training rows and contributes anomaly rankings to the comparison. The pipeline ranks probability models by validation average precision, with lower Brier score breaking ties. The held-out sample measures the selected model and the other candidates. [Benchmark and metrics](../ml/evaluation/README.md) · [Probability calibration](https://scikit-learn.org/stable/modules/calibration.html)

The feature order is fixed across training and inference. The amount input is the transaction amount relative to its expected baseline, `amount_ratio`. The other inputs are hourly transaction count, account age, beneficiary age, device age, login anomaly, IP anomaly, time anomaly, location anomaly, velocity relative to baseline, historical risk, and network risk. Ages are in days and anomaly and risk inputs are bounded from 0 to 1. UUIDs and synthetic labels stay outside the model features.

## Register and serve

1. Register the artifact with `python -m scripts.register_model --organization <uuid> --artifact ml/models/fraud.joblib`. The generated manifest includes split details, metrics, explanation metadata, and the artifact SHA-256.
2. A role with `model:write` can approve or reject a candidate and records limitations and mitigations. The same workflow can retire a previously approved version.
3. Set `MODEL_PATH` in the API process to the vetted, read-only artifact and restart the API. Keep joblib artifacts in trusted operator-controlled storage because deserialization executes Python code. FinShield verifies the SHA-256 and organization approval before loading the artifact.
4. Record a transaction through `POST /v1/fraud/transactions` and score it through `POST /v1/fraud/transactions/{transaction_id}/score` with a session that has `fraud:score`. The score and its explanations are persisted on the first successful request. Later requests return the original score and model version.

## Score and reasons

The API returns `transaction_id`, `risk_score`, `risk_level`, `confidence`, and `reasons`, plus `method` and numerical `factors` for audit and display. The confidence is the probability calibrated on the synthetic population, and the risk score is that value rounded to a 0–100 scale. The levels are `LOW` (0–34), `MEDIUM` (35–59), `HIGH` (60–79), and `CRITICAL` (80–100).

For Phase 7 artifacts, exact SHAP explains the served probability against the median feature profile of legitimate synthetic training rows. The API saves up to five risk-increasing reasons. A factor reports the contribution in percentage points, with a minimum of one point for display. The benchmark also reports mean absolute SHAP values on 64 held-out transactions. [SHAP ExactExplainer](https://shap.readthedocs.io/en/latest/generated/shap.ExactExplainer.html)

An API with no configured model uses the weighted rules and returns `null` confidence. Previously registered artifacts continue to use their original feature-sensitivity explanation. Treat scores and attributions as inputs to analyst review. The benchmark measures performance on generated banking scenarios.
