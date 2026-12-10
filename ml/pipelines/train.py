import argparse
import json
from hashlib import sha256
from io import BytesIO
from pathlib import Path

import joblib
import numpy as np
from sklearn.calibration import CalibratedClassifierCV
from sklearn.ensemble import IsolationForest, RandomForestClassifier
from sklearn.frozen import FrozenEstimator
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, precision_score, recall_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from xgboost import XGBClassifier

from ml.datasets.synthetic import records
from services.fraud_engine.explanation import probability_shap
from services.fraud_engine.scoring import FEATURES, SHAP_ARTIFACT_FORMAT

FRAUD_RATE = 0.06
SPLIT_SEEDS = {"train": 180, "calibration": 181, "validation": 182, "held_out": 183}


def dataset(seed, observations):
    rows = [
        row for name, row in records(360, observations, FRAUD_RATE, seed) if name == "transactions"
    ]
    return (
        np.array([[row["features"][key] for key in FEATURES] for row in rows], dtype=float),
        np.array([bool(row["synthetic_scenario"]) for row in rows], dtype=int),
    )


def probability_metrics(actual, probability):
    flagged = probability >= 0.5
    return {
        "average_precision": float(average_precision_score(actual, probability)),
        "precision_at_0_5": float(precision_score(actual, flagged, zero_division=0)),
        "recall_at_0_5": float(recall_score(actual, flagged, zero_division=0)),
        "brier_score": float(brier_score_loss(actual, probability)),
    }


def anomaly_metrics(model, rows, actual):
    decision = model.decision_function(rows)
    flagged = decision < 0
    return {
        "average_precision": float(average_precision_score(actual, -decision)),
        "precision_at_contamination_threshold": float(
            precision_score(actual, flagged, zero_division=0)
        ),
        "recall_at_contamination_threshold": float(recall_score(actual, flagged, zero_division=0)),
        "brier_score": None,
    }


def train(output, observations):
    x, y = dataset(SPLIT_SEEDS["train"], observations)
    evaluation_size = max(500, observations // 3)
    calibration_x, calibration_y = dataset(SPLIT_SEEDS["calibration"], evaluation_size)
    evaluation = {
        name: dataset(SPLIT_SEEDS[name], evaluation_size) for name in ("validation", "held_out")
    }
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
    comparison = {split: {} for split in evaluation}
    calibrated = {}
    for name, estimator in estimators.items():
        estimator.fit(x, y)
        model = CalibratedClassifierCV(FrozenEstimator(estimator), method="sigmoid")
        model.fit(calibration_x, calibration_y)
        calibrated[name] = model
        for split, (rows, labels) in evaluation.items():
            comparison[split][name] = probability_metrics(labels, model.predict_proba(rows)[:, 1])

    def selection_key(name):
        validation = comparison["validation"][name]
        return validation["average_precision"], -validation["brier_score"]

    winner = max(calibrated, key=selection_key)
    legitimate = x[y == 0]
    isolation = IsolationForest(
        n_estimators=75, random_state=42, contamination=FRAUD_RATE, n_jobs=1
    ).fit(legitimate)
    for split, (rows, labels) in evaluation.items():
        comparison[split]["isolation_forest"] = anomaly_metrics(isolation, rows, labels)

    held_out_rows = evaluation["held_out"][0]
    explained_rows = held_out_rows[:64]
    baseline = np.median(legitimate, axis=0)
    explanation = probability_shap(calibrated[winner], explained_rows, baseline)
    artifact = {
        "format_version": SHAP_ARTIFACT_FORMAT,
        "model": calibrated[winner],
        "features": FEATURES,
        "baseline": baseline,
    }
    with BytesIO() as serialized:
        joblib.dump(artifact, serialized)
        version = f"{winner}-{sha256(serialized.getbuffer()).hexdigest()[:12]}"
    artifact["version"] = version
    output.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(artifact, output)
    manifest = {
        "version": version,
        "sha256": sha256(output.read_bytes()).hexdigest(),
        "winner": winner,
        "metrics": {
            **comparison,
            "winner_sample_mean_abs_shap_pp": dict(
                zip(
                    FEATURES,
                    (100 * np.abs(explanation.values).mean(axis=0)).round(5).tolist(),
                    strict=True,
                )
            ),
        },
        "card": {
            "population": "synthetic",
            "features": list(FEATURES),
            "seeds": SPLIT_SEEDS,
            "observations": {
                "train": observations,
                **dict.fromkeys(("calibration", "validation", "held_out"), evaluation_size),
            },
            "fraud_rate": FRAUD_RATE,
            "selection": "Highest validation average precision with lower Brier score as tiebreaker",
            "calibration": "Sigmoid calibration fitted on an independent synthetic sample",
            "explanation": {
                "method": "Exact SHAP on calibrated probability",
                "reference": "Per-feature median of legitimate synthetic training rows",
                "sample_size": len(explained_rows),
                "unit": "probability points on the 0 to 100 scale",
            },
            "limitations": "Synthetic labels and calibration describe the generated population.",
        },
    }
    output.with_suffix(".json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def main():
    parser = argparse.ArgumentParser(
        description="Train and evaluate fraud models on synthetic data"
    )
    parser.add_argument("--output", type=Path, default=Path("ml/models/fraud.joblib"))
    parser.add_argument("--observations", type=int, default=6500)
    options = parser.parse_args()
    if options.observations < 500:
        parser.error("Use at least 500 training transactions")
    if options.output.suffix != ".joblib":
        parser.error("The model output must use the .joblib extension")
    print(json.dumps(train(options.output, options.observations), indent=2))


if __name__ == "__main__":
    main()
