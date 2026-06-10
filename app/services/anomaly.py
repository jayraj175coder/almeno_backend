import pandas as pd

from app.core.config import get_settings

settings = get_settings()

AMOUNT_ANOMALY_REASON = "Amount exceeds 3x median"
DOMESTIC_USD_REASON = "Domestic merchant using USD"


def detect_anomalies(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["is_anomaly"] = False
    df["anomaly_reason"] = None

    if df.empty:
        return df

    medians = df.groupby("account_id")["amount"].median()
    df["account_median"] = df["account_id"].map(medians)
    amount_mask = (df["account_median"] > 0) & (df["amount"] > 3 * df["account_median"])
    df.loc[amount_mask, "is_anomaly"] = True
    df.loc[amount_mask, "anomaly_reason"] = AMOUNT_ANOMALY_REASON

    domestic_mask = df["merchant"].isin(settings.DOMESTIC_MERCHANTS_USD) & (df["currency"] == "USD")
    df.loc[domestic_mask, "is_anomaly"] = True
    for idx in df.index[domestic_mask]:
        current = df.at[idx, "anomaly_reason"]
        if current and DOMESTIC_USD_REASON not in str(current):
            df.at[idx, "anomaly_reason"] = f"{current}; {DOMESTIC_USD_REASON}"
        elif not current:
            df.at[idx, "anomaly_reason"] = DOMESTIC_USD_REASON

    df = df.drop(columns=["account_median"])
    return df
