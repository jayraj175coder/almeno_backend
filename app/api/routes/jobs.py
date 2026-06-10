import math
from collections import Counter
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy.orm import Session, joinedload

from app.api.deps import get_db
from app.models import Job, JobStatus, JobSummary, Transaction
from app.schemas import (
    JobListItem,
    JobResultsResponse,
    JobStatusResponse,
    JobSummarySchema,
    JobUploadResponse,
    PaginatedJobsResponse,
    TransactionSchema,
)
from app.utils.storage import validate_and_save_csv
from app.workers.tasks import process_transaction_job

router = APIRouter(prefix="/jobs", tags=["jobs"])


def _summary_to_dict(summary: JobSummary | None) -> dict | JobSummarySchema:
    if not summary:
        return {}
    return JobSummarySchema.model_validate(summary)


def _transaction_to_schema(txn: Transaction) -> TransactionSchema:
    effective_category = txn.category
    if txn.category == "Uncategorised" and txn.llm_category:
        effective_category = txn.llm_category

    return TransactionSchema(
        id=txn.id,
        txn_id=txn.txn_id,
        date=txn.date.isoformat(),
        merchant=txn.merchant,
        amount=txn.amount,
        currency=txn.currency,
        status=txn.status,
        category=effective_category,
        account_id=txn.account_id,
        notes=txn.notes,
        is_anomaly=txn.is_anomaly,
        anomaly_reason=txn.anomaly_reason,
        llm_category=txn.llm_category,
        llm_failed=txn.llm_failed,
    )


@router.post("/upload", response_model=JobUploadResponse, status_code=status.HTTP_202_ACCEPTED)
async def upload_job(file: UploadFile = File(...), db: Session = Depends(get_db)) -> JobUploadResponse:
    file_path, original_filename = await validate_and_save_csv(file)

    job = Job(filename=original_filename, status=JobStatus.PENDING)
    db.add(job)
    db.flush()
    db.commit()
    db.refresh(job)

    process_transaction_job.delay(str(job.id), file_path)

    return JobUploadResponse(job_id=job.id, status=job.status.value)


@router.get("/{job_id}/status", response_model=JobStatusResponse)
def get_job_status(job_id: UUID, db: Session = Depends(get_db)) -> JobStatusResponse:
    job = (
        db.query(Job)
        .options(joinedload(Job.summary))
        .filter(Job.id == job_id)
        .first()
    )
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")

    summary = _summary_to_dict(job.summary) if job.summary else {}
    return JobStatusResponse(job_id=job.id, status=job.status.value, summary=summary)


@router.get("/{job_id}/results", response_model=JobResultsResponse)
def get_job_results(job_id: UUID, db: Session = Depends(get_db)) -> JobResultsResponse:
    job = (
        db.query(Job)
        .options(joinedload(Job.summary))
        .filter(Job.id == job_id)
        .first()
    )
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")

    if job.status not in (JobStatus.COMPLETED, JobStatus.FAILED):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Job is not ready. Current status: {job.status.value}",
        )

    transactions = db.query(Transaction).filter(Transaction.job_id == job_id).all()
    cleaned = [_transaction_to_schema(t) for t in transactions]
    anomalies = [t for t in cleaned if t.is_anomaly]

    category_counter: Counter[str] = Counter()
    for txn in cleaned:
        category_counter[txn.category] += 1

    llm_summary = _summary_to_dict(job.summary) if job.summary else {}

    return JobResultsResponse(
        cleaned_transactions=cleaned,
        anomalies=anomalies,
        category_breakdown=dict(category_counter),
        llm_summary=llm_summary,
    )


@router.get("", response_model=PaginatedJobsResponse)
def list_jobs(
    status_filter: str | None = Query(None, alias="status"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> PaginatedJobsResponse:
    query = db.query(Job)

    if status_filter:
        try:
            status_enum = JobStatus(status_filter.lower())
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid status. Allowed: pending, processing, completed, failed",
            ) from exc
        query = query.filter(Job.status == status_enum)

    total = query.count()
    pages = max(1, math.ceil(total / page_size)) if total else 1
    items = (
        query.order_by(Job.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    return PaginatedJobsResponse(
        items=[JobListItem.model_validate(j) for j in items],
        total=total,
        page=page,
        page_size=page_size,
        pages=pages,
    )
