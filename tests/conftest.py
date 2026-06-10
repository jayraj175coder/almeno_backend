import io
import uuid
from datetime import datetime
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models import Job, JobStatus


@pytest.fixture
def sample_csv_content() -> bytes:
    return (
        "txn_id,date,merchant,amount,currency,status,category,account_id,notes\n"
        "T001,15-03-2024,Swiggy,₹450,inr,success,,ACC1,food order\n"
        "T002,2024/03/16,Amazon,$25.50,usd,success,Shopping,ACC1,\n"
        "T003,15-03-2024,Swiggy,₹450,inr,success,,ACC1,duplicate\n"
    ).encode()


@pytest.fixture
def mock_db_session():
    session = MagicMock()
    job = Job(
        id=uuid.uuid4(),
        filename="test.csv",
        status=JobStatus.PENDING,
        created_at=datetime.utcnow(),
    )
    def assign_id_on_add(obj: Job) -> None:
        if getattr(obj, "id", None) is None:
            obj.id = uuid.uuid4()

    session.add = MagicMock(side_effect=assign_id_on_add)
    session.flush = MagicMock()
    session.commit = MagicMock()
    session.refresh = MagicMock(side_effect=lambda obj: None)
    session.query.return_value.options.return_value.filter.return_value.first.return_value = job
    return session, job


@pytest.fixture
def client(mock_db_session):
    session, _ = mock_db_session

    def override_get_db():
        yield session

    from app.api.deps import get_db

    app.dependency_overrides[get_db] = override_get_db

    with patch("app.api.routes.jobs.process_transaction_job") as mock_task:
        mock_task.delay = MagicMock()
        with TestClient(app) as test_client:
            yield test_client, mock_task

    app.dependency_overrides.clear()
