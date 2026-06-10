import pandas as pd

from app.services.anomaly import AMOUNT_ANOMALY_REASON, DOMESTIC_USD_REASON, detect_anomalies


def test_amount_exceeds_three_times_median() -> None:
    df = pd.DataFrame(
        [
            {"txn_id": "T1", "account_id": "A1", "amount": 100.0, "merchant": "Store", "currency": "INR"},
            {"txn_id": "T2", "account_id": "A1", "amount": 120.0, "merchant": "Store", "currency": "INR"},
            {"txn_id": "T3", "account_id": "A1", "amount": 500.0, "merchant": "Store", "currency": "INR"},
        ]
    )
    result = detect_anomalies(df)
    anomaly = result[result["txn_id"] == "T3"].iloc[0]
    assert bool(anomaly["is_anomaly"]) is True
    assert anomaly["anomaly_reason"] == AMOUNT_ANOMALY_REASON


def test_domestic_merchant_using_usd() -> None:
    df = pd.DataFrame(
        [
            {"txn_id": "T1", "account_id": "A1", "amount": 10.0, "merchant": "Swiggy", "currency": "USD"},
            {"txn_id": "T2", "account_id": "A1", "amount": 10.0, "merchant": "Ola", "currency": "USD"},
            {"txn_id": "T3", "account_id": "A1", "amount": 10.0, "merchant": "IRCTC", "currency": "USD"},
            {"txn_id": "T4", "account_id": "A1", "amount": 10.0, "merchant": "Swiggy", "currency": "INR"},
        ]
    )
    result = detect_anomalies(df)
    usd_rows = result[result["currency"] == "USD"]
    assert all(usd_rows["is_anomaly"])
    assert all(usd_rows["anomaly_reason"] == DOMESTIC_USD_REASON)
    assert bool(result[result["txn_id"] == "T4"]["is_anomaly"].iloc[0]) is False
