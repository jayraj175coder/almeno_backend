import json
import logging
from collections import Counter
from datetime import datetime
from decimal import Decimal
from uuid import UUID

import pandas as pd
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Job, JobStatus, JobSummary, Transaction
from app.services.anomaly import detect_anomalies
from app.services.cleaning import clean_transactions_from_csv
from app.services.gemini import classify_transactions_batch, generate_narrative_summary

logger = logging.getLogger(__name__)
settings = get_settings()


def _effective_category(row: pd.Series) -> str:
    if row.get("category") and row["category"] != "Uncategorised":
        return row["category"]
    if row.get("llm_category"):
        return row["llm_category"]
    return row.get("category") or "Uncategorised"


def _batch_classify(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["llm_category"] = None
    df["llm_raw_response"] = None
    df["llm_failed"] = False

    uncategorised_mask = df["category"] == "Uncategorised"
    uncategorised = df[uncategorised_mask]

    if uncategorised.empty:
        return df

    for start in range(0, len(uncategorised), settings.GEMINI_BATCH_SIZE):
        batch_df = uncategorised.iloc[start : start + settings.GEMINI_BATCH_SIZE]
        batch_payload = [
            {
                "txn_id": row["txn_id"],
                "merchant": row["merchant"],
                "amount": float(row["amount"]),
                "currency": row["currency"],
                "notes": row.get("notes"),
            }
            for _, row in batch_df.iterrows()
        ]

        classifications, raw_response, failed = classify_transactions_batch(batch_payload)
        indices = batch_df.index.tolist()

        if failed:
            for idx in indices:
                df.at[idx, "llm_failed"] = True
                if raw_response:
                    df.at[idx, "llm_raw_response"] = raw_response
            continue

        category_by_txn = {item["txn_id"]: item.get("category") for item in (classifications or [])}
        for idx, (_, row) in zip(indices, batch_df.iterrows()):
            category = category_by_txn.get(row["txn_id"])
            if category and category in settings.ALLOWED_CATEGORIES:
                df.at[idx, "llm_category"] = category
            else:
                df.at[idx, "llm_category"] = "Other"
            df.at[idx, "llm_raw_response"] = raw_response

    return df


def _build_summary_payload(df: pd.DataFrame) -> list[dict]:
    records = []
    for _, row in df.iterrows():
        records.append(
            {
                "txn_id": row["txn_id"],
                "merchant": row["merchant"],
                "amount": float(row["amount"]),
                "currency": row["currency"],
                "category": _effective_category(row),
                "is_anomaly": bool(row["is_anomaly"]),
            }
        )
    return records


def process_job(db: Session, job_id: UUID, file_path: str) -> None:
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise ValueError(f"Job {job_id} not found")

    job.status = JobStatus.PROCESSING
    db.commit()

    try:
        cleaned_df, raw_count = clean_transactions_from_csv(file_path)
        job.row_count_raw = raw_count
        job.row_count_clean = len(cleaned_df)

        cleaned_df = detect_anomalies(cleaned_df)
        cleaned_df = _batch_classify(cleaned_df)

        db.query(Transaction).filter(Transaction.job_id == job_id).delete()

        for _, row in cleaned_df.iterrows():
            txn = Transaction(
                job_id=job_id,
                txn_id=row["txn_id"],
                date=datetime.fromisoformat(row["date"]).date(),
                merchant=row["merchant"],
                amount=Decimal(str(row["amount"])),
                currency=row["currency"],
                status=row["status"],
                category=row["category"],
                account_id=row["account_id"],
                notes=row.get("notes"),
                is_anomaly=bool(row["is_anomaly"]),
                anomaly_reason=row.get("anomaly_reason"),
                llm_category=row.get("llm_category"),
                llm_raw_response=row.get("llm_raw_response"),
                llm_failed=bool(row.get("llm_failed", False)),
            )
            db.add(txn)

        db.flush()

        anomaly_count = int(cleaned_df["is_anomaly"].sum())
        summary_payload = _build_summary_payload(cleaned_df)
        llm_summary, narrative_raw, narrative_failed = generate_narrative_summary(summary_payload, anomaly_count)

        total_inr = float(cleaned_df.loc[cleaned_df["currency"] == "INR", "amount"].sum())
        total_usd = float(cleaned_df.loc[cleaned_df["currency"] == "USD", "amount"].sum())
        merchant_counts = Counter(cleaned_df["merchant"].tolist())
        top_merchants = [m for m, _ in merchant_counts.most_common(3)]

        if llm_summary and not narrative_failed:
            total_spend_inr = llm_summary.get("total_spend_by_currency", {}).get("INR", total_inr)
            total_spend_usd = llm_summary.get("total_spend_by_currency", {}).get("USD", total_usd)
            top_merchants = llm_summary.get("top_3_merchants", top_merchants)
            narrative = llm_summary.get("narrative", "")
            risk_level = llm_summary.get("risk_level", "low")
            anomaly_count = llm_summary.get("anomaly_count", anomaly_count)
        else:
            total_spend_inr = total_inr
            total_spend_usd = total_usd
            narrative = narrative_raw or "Summary generation failed; computed totals from cleaned data."
            risk_level = "medium" if anomaly_count > 0 else "low"

        existing_summary = db.query(JobSummary).filter(JobSummary.job_id == job_id).first()
        if existing_summary:
            db.delete(existing_summary)
            db.flush()

        summary = JobSummary(
            job_id=job_id,
            total_spend_inr=Decimal(str(total_spend_inr)),
            total_spend_usd=Decimal(str(total_spend_usd)),
            top_merchants=top_merchants,
            anomaly_count=anomaly_count,
            narrative=narrative,
            risk_level=risk_level,
        )
        db.add(summary)

        job.status = JobStatus.COMPLETED
        job.completed_at = datetime.utcnow()
        job.error_message = None
        db.commit()

    except Exception as exc:
        logger.exception("Job %s failed", job_id)
        db.rollback()
        job = db.query(Job).filter(Job.id == job_id).first()
        if job:
            job.status = JobStatus.FAILED
            job.error_message = str(exc)
            job.completed_at = datetime.utcnow()
            db.commit()
        raise
