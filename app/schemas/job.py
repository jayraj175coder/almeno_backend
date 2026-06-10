from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class JobUploadResponse(BaseModel):
    job_id: UUID
    status: str


class JobSummarySchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    total_spend_inr: Decimal | None = None
    total_spend_usd: Decimal | None = None
    top_merchants: list | None = None
    anomaly_count: int = 0
    narrative: str | None = None
    risk_level: str | None = None


class JobStatusResponse(BaseModel):
    job_id: UUID
    status: str
    summary: JobSummarySchema | dict = Field(default_factory=dict)


class TransactionSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    txn_id: str
    date: datetime | str
    merchant: str
    amount: Decimal
    currency: str
    status: str
    category: str
    account_id: str
    notes: str | None = None
    is_anomaly: bool
    anomaly_reason: str | None = None
    llm_category: str | None = None
    llm_failed: bool = False


class JobResultsResponse(BaseModel):
    cleaned_transactions: list[TransactionSchema]
    anomalies: list[TransactionSchema]
    category_breakdown: dict[str, int]
    llm_summary: JobSummarySchema | dict


class JobListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    filename: str
    status: str
    row_count_raw: int | None = None
    row_count_clean: int | None = None
    created_at: datetime
    completed_at: datetime | None = None


class PaginatedJobsResponse(BaseModel):
    items: list[JobListItem]
    total: int
    page: int
    page_size: int
    pages: int
