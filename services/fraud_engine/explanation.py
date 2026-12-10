def probability_shap(model, rows, baseline):
    """Attribute the served fraud probability against one legitimate reference row."""
    import numpy as np
    from shap import ExactExplainer

    def fraud_probability(values):
        return model.predict_proba(values)[:, 1]

    reference = np.asarray([baseline], dtype=float)
    explainer = ExactExplainer(fraud_probability, reference)
    return explainer(np.asarray(rows, dtype=float), silent=True)
