from collections import Counter

from ml.datasets.synthetic import SCENARIOS, records
from services.document_engine.parsing import parse_document
from services.fraud_engine.scoring import FraudFeatures, score_fraud


def test_generator_reproducibility_and_rate():
    data = list(records(90, 1000, 0.1, 42))
    assert data == list(records(90, 1000, 0.1, 42))
    scenarios = Counter(row["synthetic_scenario"] for table, row in data if table == "transactions")
    assert scenarios.pop(None) == 900
    assert set(scenarios) == set(SCENARIOS)
    assert all(
        row["address"].startswith("2001:db8:") for table, row in data if table == "ip_addresses"
    )


def test_fraud_reasons_and_range():
    rows = [row for table, row in records(30, 200, 0.4, 10) if table == "transactions"]
    results = [(row, score_fraud(FraudFeatures.model_validate(row["features"]))) for row in rows]
    assert all(0 <= result["risk_score"] <= 100 for _, result in results)
    assert any(result["risk_level"] == "CRITICAL" and result["reasons"] for _, result in results)
    assert all(result["confidence"] is None for _, result in results)


def test_document_overlap_without_repeating_last_window():
    digest, chunks = parse_document(" ".join(f"word{i}" for i in range(280)).encode(), "text/plain")
    assert len(digest) == 64
    assert len(chunks) == 3
    assert chunks[0]["content"].split()[-25:] == chunks[1]["content"].split()[:25]
    assert chunks[-1]["content"].split()[-1] == "word279"
