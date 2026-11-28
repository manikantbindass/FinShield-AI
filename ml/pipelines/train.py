import argparse
import json
from hashlib import sha256
from pathlib import Path

import joblib
import numpy as np
import shap
from sklearn.ensemble import IsolationForest, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, precision_score, recall_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from xgboost import XGBClassifier

from ml.datasets.synthetic import records
from services.fraud_engine.scoring import FEATURES


def dataset(seed, observations):
    rows = [row for name, row in records(360, observations, 0.06, seed) if name == "transactions"]
    return (
        np.array([[row["features"][key] for key in FEATURES] for row in rows]),
        np.array([bool(row["synthetic_scenario"]) for row in rows], dtype=int),
    )


def metrics(actual, prediction, *, probability):
    dec = prediction >= 0.5
    return {
        "average_precision": round(float(average_precision_score(actual, prediction)), 5),
        "precision_at_0_5": round(float(precision_score(actual, dec, zero_division=0)), 5),
        "recall_at_0_5": round(float(recall_score(actual, dec, zero_division=0)), 5),
        "brier_score": round(float(brier_score_loss(actual, prediction)), 5)
        if probability
        else None,
    }


def main():
    parser = argparse.ArgumentParser(
        description="Train and evaluate fraud models on synthetic data"
    )
    parser.add_argument("--output", type=Path, default=Path("ml/models/fraud.joblib"))
    parser.add_argument("--observations", type=int, default=6500)
    options = parser.parse_args()
    if options.observations < 500:
        parser.error("Use at least 500 training transactions")
    x, y = dataset(180, options.observations)
    valid_x, valid_y = dataset(181, max(500, options.observations // 3))
    test_x, test_y = dataset(182, max(500, options.observations // 3))
    estimators = {
        "logistic": make_pipeline(
            StandardScaler(), LogisticRegression(max_iter=800, random_state=42)
        ),
        "random_forest": RandomForestClassifier(
            n_estimators=96, min_samples_leaf=6, random_state=42, n_jobs=1
        ),
        "xgboost": XGBClassifier(
            n_estimators=96, max_depth=4, learning_rate=0.10, random_state=42, n_jobs=1
        ),
    }
    valid, test = {}, {}
    for name, model in estimators.items():
        model.fit(x, y)
        valid[name] = metrics(valid_y, model.predict_proba(valid_x)[:, 1], probability=True)
        test[name] = metrics(test_y, model.predict_proba(test_x)[:, 1], probability=True)
    winner = max(valid, key=lambda key: valid[key]["average_precision"])
    isolation = IsolationForest(n_estimators=75, random_state=42, contamination=0.06).fit(x[y == 0])
    anomaly = isolation.predict(test_x) == -1
    test["isolation_forest"] = {
        "average_precision": round(
            float(average_precision_score(test_y, -isolation.score_samples(test_x))), 5
        ),
        "precision_at_contamination_threshold": round(float(precision_score(test_y, anomaly)), 5),
        "recall_at_contamination_threshold": round(float(recall_score(test_y, anomaly)), 5),
    }
    shap_values = shap.TreeExplainer(estimators["xgboost"])(test_x[:128]).values
    attribution = dict(
        zip(FEATURES, np.abs(shap_values).mean(axis=0).round(6).tolist(), strict=True)
    )
    signature = sha256(x.tobytes() + y.tobytes()).hexdigest()[:12]
    options.output.parent.mkdir(parents=True, exist_ok=True)
    version = f"{winner}-{signature}"
    joblib.dump(
        {
            "version": version,
            "model": estimators[winner],
            "features": FEATURES,
            "baseline": np.median(x[y == 0], axis=0).tolist(),
        },
        options.output,
    )
    digest = sha256(options.output.read_bytes()).hexdigest()
    manifest = {
        "version": version,
        "sha256": digest,
        "winner": winner,
        "metrics": {
            "validation": valid,
            "held_out": test,
            "xgboost_sample_mean_abs_shap": attribution,
        },
        "card": {
            "population": "synthetic",
            "train_seed": 180,
            "validation_seed": 181,
            "test_seed": 182,
            "observations": len(x),
            "held_out_observations": len(test_x),
            "limitations": "Synthetic labels approximate patterns and cannot establish real-world performance.",
            "probability": "Classifier probability has not been independently calibrated.",
        },
    }
    options.output.with_suffix(".json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
