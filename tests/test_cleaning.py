import pandas as pd
import pytest

from app.services.cleaning import clean_transactions_df


@pytest.fixture
def raw_df() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "txn_id": "T1",
                "date": "15-03-2024",
                "merchant": " Swiggy ",
                "amount": "₹1,200.50",
                "currency": "inr",
                "status": "success",
                "category": "",
                "account_id": "ACC1",
                "notes": None,
            },
            {
                "txn_id": "T2",
                "date": "2024/03/16",
                "merchant": "Amazon",
                "amount": "$45.00",
                "currency": "usd",
                "status": "failed",
                "category": "Shopping",
                "account_id": "ACC2",
                "notes": "online",
            },
            {
                "txn_id": "T1",
                "date": "15-03-2024",
                "merchant": " Swiggy ",
                "amount": "₹1,200.50",
                "currency": "inr",
                "status": "success",
                "category": "",
                "account_id": "ACC1",
                "notes": None,
            },
        ]
    )


def test_clean_transactions_normalizes_fields(raw_df: pd.DataFrame) -> None:
    cleaned = clean_transactions_df(raw_df)

    assert len(cleaned) == 2
    assert cleaned.iloc[0]["date"] == "2024-03-15"
    assert cleaned.iloc[0]["amount"] == 1200.50
    assert cleaned.iloc[0]["currency"] == "INR"
    assert cleaned.iloc[0]["status"] == "SUCCESS"
    assert cleaned.iloc[0]["category"] == "Uncategorised"
    assert cleaned.iloc[0]["merchant"] == "Swiggy"

    assert cleaned.iloc[1]["date"] == "2024-03-16"
    assert cleaned.iloc[1]["currency"] == "USD"
    assert cleaned.iloc[1]["status"] == "FAILED"
    assert cleaned.iloc[1]["category"] == "Shopping"


def test_clean_transactions_removes_duplicates(raw_df: pd.DataFrame) -> None:
    cleaned = clean_transactions_df(raw_df)
    assert cleaned["txn_id"].nunique() == len(cleaned)
