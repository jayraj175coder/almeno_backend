import logging
from uuid import UUID

from app.core.database import SessionLocal
from app.services.pipeline import process_job
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name="process_transaction_job", bind=True, max_retries=0)
def process_transaction_job(self, job_id: str, file_path: str) -> dict:
    db = SessionLocal()
    try:
        process_job(db, UUID(job_id), file_path)
        return {"job_id": job_id, "status": "completed"}
    except Exception as exc:
        logger.exception("Celery task failed for job %s", job_id)
        return {"job_id": job_id, "status": "failed", "error": str(exc)}
    finally:
        db.close()
