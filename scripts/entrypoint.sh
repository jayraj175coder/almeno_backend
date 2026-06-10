#!/bin/bash
set -e

ROLE="${SERVICE_ROLE:-api}"

/app/scripts/wait-for-services.sh

if [ "$ROLE" = "api" ]; then
  echo "Running database migrations..."
  alembic upgrade head
  echo "Starting API server..."
  exec uvicorn app.main:app --host 0.0.0.0 --port 8000
elif [ "$ROLE" = "worker" ]; then
  echo "Starting Celery worker..."
  exec celery -A app.workers.celery_app worker --loglevel=info --concurrency=2
else
  echo "Unknown SERVICE_ROLE: $ROLE"
  exit 1
fi
