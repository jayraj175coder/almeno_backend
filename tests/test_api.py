import uuid
from datetime import datetime
from decimal import Decimal
from unittest.mock import MagicMock

from app.models import Job, JobStatus, JobSummary, Transaction


def test_upload_endpoint_accepts_csv(client, sample_csv_content) -> None:
    test_client, mock_task = client
    response = test_client.post(
        "/jobs/upload",
        files={"file": ("transactions.csv", sample_csv_content, "text/csv")},
    )
    assert response.status_code == 202
    data = response.json()
    assert "job_id" in data
    assert data["status"] == "pending"
    mock_task.delay.assert_called_once()


def test_upload_rejects_non_csv(client) -> None:
    test_client, _ = client
    response = test_client.post(
        "/jobs/upload",
        files={"file": ("data.txt", b"hello", "text/plain")},
    )
    assert response.status_code == 400


def test_status_endpoint_returns_job(client, mock_db_session) -> None:
    test_client, _ = client
    session, job = mock_db_session
    job.status = JobStatus.COMPLETED
    job.summary = JobSummary(
        id=uuid.uuid4(),
        job_id=job.id,
        total_spend_inr=Decimal("1000.00"),
        total_spend_usd=Decimal("50.00"),
        top_merchants=["Swiggy", "Amazon"],
        anomaly_count=1,
        narrative="Test narrative",
        risk_level="low",
    )
    session.query.return_value.options.return_value.filter.return_value.first.return_value = job

    response = test_client.get(f"/jobs/{job.id}/status")
    assert response.status_code == 200
    data = response.json()
    assert data["job_id"] == str(job.id)
    assert data["status"] == "completed"
    assert data["summary"]["anomaly_count"] == 1


def test_status_endpoint_404(client, mock_db_session) -> None:
    test_client, _ = client
    session, _ = mock_db_session
    session.query.return_value.options.return_value.filter.return_value.first.return_value = None
    response = test_client.get(f"/jobs/{uuid.uuid4()}/status")
    assert response.status_code == 404


def test_results_endpoint(client, mock_db_session) -> None:
    test_client, _ = client
    session, job = mock_db_session
    job.status = JobStatus.COMPLETED
    job.summary = JobSummary(
        id=uuid.uuid4(),
        job_id=job.id,
        anomaly_count=1,
        risk_level="medium",
    )

    txn = Transaction(
        id=uuid.uuid4(),
        job_id=job.id,
        txn_id="T001",
        date=datetime(2024, 3, 15).date(),
        merchant="Swiggy",
        amount=Decimal("450.00"),
        currency="INR",
        status="SUCCESS",
        category="Uncategorised",
        account_id="ACC1",
        is_anomaly=True,
        anomaly_reason="Domestic merchant using USD",
        llm_category="Food",
        llm_failed=False,
    )

    session.query.return_value.options.return_value.filter.return_value.first.return_value = job
    session.query.return_value.filter.return_value.all.return_value = [txn]

    response = test_client.get(f"/jobs/{job.id}/results")
    assert response.status_code == 200
    data = response.json()
    assert len(data["cleaned_transactions"]) == 1
    assert len(data["anomalies"]) == 1
    assert data["category_breakdown"]["Food"] == 1
