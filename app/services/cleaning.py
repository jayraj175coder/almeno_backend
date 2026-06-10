import re
from datetime import datetime

import pandas as pd

STATUS_MAP = {
    "success": "SUCCESS",
    "failed": "FAILED",
    "pending": "PENDING",
}

CURRENCY_MAP = {
    "inr": "INR",
    "usd": "USD",
}


def _parse_date(value: str) -> str | None:
    if pd.isna(value) or value is None:
        return None
    text = str(value).strip()
    if not text:
        return None

    for fmt in ("%d-%m-%Y", "%Y/%m/%d", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _strip_currency_symbols(amount: str | float) -> float | None:
    if pd.isna(amount):
        return None
    if isinstance(amount, (int, float)):
        return float(amount)
    cleaned = re.sub(r"[^\d.\-]", "", str(amount))
    if not cleaned:
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def clean_transactions_df(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = [c.strip().lower() for c in df.columns]

    df["date"] = df["date"].apply(_parse_date)
    df["amount"] = df["amount"].apply(_strip_currency_symbols)
    df["currency"] = df["currency"].astype(str).str.strip().str.lower().map(CURRENCY_MAP)
    df["status"] = df["status"].astype(str).str.strip().str.lower().map(STATUS_MAP)
    df["category"] = df["category"].fillna("").astype(str).str.strip()
    df["category"] = df["category"].replace("", "Uncategorised")
    df["merchant"] = df["merchant"].astype(str).str.strip()
    df["txn_id"] = df["txn_id"].astype(str).str.strip()
    df["account_id"] = df["account_id"].astype(str).str.strip()

    if "notes" not in df.columns:
        df["notes"] = None
    else:
        df["notes"] = df["notes"].where(df["notes"].notna(), None)

    df = df.dropna(subset=["date", "amount", "currency", "status", "txn_id", "account_id", "merchant"])
    df = df.drop_duplicates()

    return df.reset_index(drop=True)


def clean_transactions_from_csv(file_path: str) -> tuple[pd.DataFrame, int]:
    raw_df = pd.read_csv(file_path)
    raw_count = len(raw_df)
    cleaned = clean_transactions_df(raw_df)
    return cleaned, raw_count
