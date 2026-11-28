# Model governance

> **FinShield AI is an independent open-source reference implementation. It is not affiliated with, endorsed by, or operated by the Reserve Bank of India (RBI), the Government of India, or any financial institution. The project uses synthetic/demo data and publicly available information for research, education, and engineering purposes.**

1. Train with `python -m ml.pipelines.train`. Independent synthetic generator seeds produce training, selection, and held-out samples. Stratification comes from the fixed rate per sample. UUIDs and scenario labels are excluded from the feature matrix.
2. Compare average precision, precision and recall at the selected threshold, and Brier score for probability outputs. Isolation Forest reports its anomaly threshold separately. The benchmark also emits mean absolute SHAP attributions for the XGBoost model.
3. Register the generated artifact with `python -m scripts.register_model --organization <uuid> --artifact ml/models/fraud.joblib`. The model card records its SHA-256.
4. A role with `model:write` can approve or reject a candidate and must record limitations and mitigations. An approved model can subsequently be retired.
5. Serve a vetted artifact by configuring `MODEL_PATH` to the read-only local file and restarting the API. The service checks the registered SHA-256 against a human-approved version in the organization before deserializing the model. Historical scores stay associated with their original method. Load artifacts only from trusted operator-controlled storage because the joblib format executes Python deserialization.

Rule scores are weighted indicators. They carry no confidence probability. Classifier scores derive from model probabilities and report the same probability as the API confidence field. Local feature comparisons describe model sensitivity, while the separate SHAP evaluation summarizes XGBoost feature attribution on a sample. Neither measure establishes causal relationships or performance on real banking activity.
