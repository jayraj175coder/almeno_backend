# AI-Powered Transaction Processing Pipeline

Production-ready async transaction processing system built with **FastAPI**, **PostgreSQL**, **Redis**, **Celery**, and **Gemini 1.5 Flash**. Upload CSV files, process them in the background, classify transactions with AI, detect anomalies, and retrieve structured reports via REST APIs.

## Architecture

```
┌──────────┐     POST /jobs/upload      ┌─────────────┐
│  Client  │ ─────────────────────────► │   FastAPI   │
└──────────┘                            │     API     │
     ▲                                  └──────┬──────┘
     │                                         │
     │ GET /jobs/{id}/status                   │ enqueue task
     │ GET /jobs/{id}/results                  ▼
     │                                  ┌─────────────┐
     └──────────────────────────────────│    Redis    │
                                        │   (broker)  │
                                        └──────┬──────┘
                                               │
                                               ▼
                                        ┌─────────────┐
                                        │   Celery    │
                                        │   Worker    │
                                        └──────┬──────┘
                                               │
                    ┌──────────────────────────┼──────────────────────────┐
                    ▼                          ▼                          ▼
             Data Cleaning            Anomaly Detection           Gemini AI
             (Pandas)                 (rule-based)            (batch classify + summary)
                    │                          │                          │
                    └──────────────────────────┴──────────────────────────┘
                                               │
                                               ▼
                                        ┌─────────────┐
                                        │ PostgreSQL  │
                                        └─────────────┘
```

### Processing Pipeline

1. **Upload** — CSV validated, stored, Job created (`pending`), Celery task enqueued
2. **Clean** — Normalize dates, currencies, statuses; deduplicate rows
3. **Anomaly Detection** — Flag amounts > 3× account median; domestic merchants in USD
4. **Gemini Classification** — Batch classify `Uncategorised` transactions (not one call per row)
5. **Gemini Summary** — Single narrative JSON summary stored in `JobSummary`
6. **Complete** — Job status set to `completed` (or `failed` on fatal errors)

## Quick Start

### Prerequisites

- Docker & Docker Compose
- Gemini API key ([Google AI Studio](https://aistudio.google.com/apikey))

### Run the entire stack

```bash
cd backend
cp .env.example .env
# Edit .env and set GEMINI_API_KEY

docker compose up --build
```

API available at: **http://localhost:8000**  
Interactive docs: **http://localhost:8000/docs**

No manual database setup, migration, or worker startup required.

## Environment Variables

| Variable | Description | Default |
|----------|-------------|---------|
| `DATABASE_URL` | PostgreSQL connection string | `postgresql://postgres:postgres@postgres:5432/transactions` |
| `REDIS_URL` | Redis broker URL | `redis://redis:6379/0` |
| `GEMINI_API_KEY` | Google Gemini API key | *(required for LLM features)* |
| `GEMINI_MODEL` | Gemini model name | `gemini-1.5-flash` |
| `GEMINI_BATCH_SIZE` | Rows per classification batch | `25` |
| `GEMINI_MAX_RETRIES` | Max Gemini retry attempts | `3` |
| `GEMINI_RETRY_BASE_DELAY` | Base backoff seconds (2, 4, 8) | `2.0` |
| `UPLOAD_DIR` | CSV storage path | `/app/uploads` |
| `MAX_UPLOAD_SIZE_MB` | Max upload size | `50` |

## API Documentation

### `POST /jobs/upload`

Upload a CSV file for async processing.

**Response (202):**
```json
{
  "job_id": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
  "status": "pending"
}
```

### `GET /jobs/{job_id}/status`

**Response:**
```json
{
  "job_id": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
  "status": "completed",
  "summary": {
    "total_spend_inr": "12000.00",
    "total_spend_usd": "37.50",
    "top_merchants": ["Swiggy", "Amazon", "IRCTC"],
    "anomaly_count": 2,
    "narrative": "...",
    "risk_level": "medium"
  }
}
```

### `GET /jobs/{job_id}/results`

**Response:**
```json
{
  "cleaned_transactions": [...],
  "anomalies": [...],
  "category_breakdown": {"Food": 3, "Shopping": 1},
  "llm_summary": {...}
}
```

### `GET /jobs`

Paginated job list with optional status filter.

Query params: `?status=pending|processing|completed|failed&page=1&page_size=20`

## cURL Examples

```bash
# Health check
curl http://localhost:8000/health

# Upload CSV
curl -X POST http://localhost:8000/jobs/upload \
  -F "file=@tests/sample_transactions.csv"

# Check status
curl http://localhost:8000/jobs/{job_id}/status

# Get results
curl http://localhost:8000/jobs/{job_id}/results

# List completed jobs
curl "http://localhost:8000/jobs?status=completed&page=1&page_size=10"
```

## Folder Structure

```
backend/
├── app/
│   ├── api/routes/jobs.py      # REST endpoints
│   ├── core/                   # Config, database
│   ├── models/                 # SQLAlchemy models
│   ├── schemas/                # Pydantic schemas
│   ├── services/               # Business logic
│   │   ├── cleaning.py
│   │   ├── anomaly.py
│   │   ├── gemini.py
│   │   └── pipeline.py
│   ├── workers/                # Celery app & tasks
│   ├── utils/storage.py        # CSV validation & storage
│   └── main.py
├── alembic/                    # Database migrations
├── scripts/                    # Docker entrypoints
├── tests/                      # Pytest suite
├── Dockerfile
├── docker-compose.yml
└── requirements.txt
```

## Design Decisions

| Decision | Rationale |
|----------|-----------|
| **Celery + Redis** | Decouples long-running AI/ETL from HTTP; enables horizontal worker scaling |
| **Batch Gemini calls** | Reduces latency, cost, and rate-limit exposure vs per-row calls |
| **Retry with exponential backoff** | Resilient to transient Gemini failures without failing the job |
| `llm_failed` flag | Partial success model — pipeline continues if AI is unavailable |
| **Pandas for cleaning** | Fast vectorized transforms for CSV normalization |
| **Alembic migrations** | Reproducible schema versioning in production |
| **Shared upload volume** | API and worker access the same CSV files in Docker |

## Running Tests

```bash
cd backend
pip install -r requirements.txt
pytest -v
```

Tests cover:
- CSV upload endpoint
- Job status endpoint
- Data cleaning logic
- Anomaly detection rules

## Scaling Discussion

### Current architecture (single-node Compose)

Suitable for demos and moderate workloads. Bottlenecks: single Celery worker, single Postgres instance, synchronous Gemini batches per job.

### Scaling to 100× traffic

See `drawio_architecture.md` for detailed scaling strategy, interview notes, and reviewer Q&A.

**High-level approach:**

1. **API tier** — Multiple FastAPI replicas behind a load balancer (nginx/ALB)
2. **Workers** — Auto-scale Celery workers based on Redis queue depth
3. **Redis** — Redis Cluster or Amazon ElastiCache for HA broker
4. **PostgreSQL** — Read replicas for `GET` endpoints; connection pooling (PgBouncer)
5. **Object storage** — Move CSV uploads to S3/GCS instead of shared volumes
6. **Gemini** — Dedicated rate-limit queue; circuit breaker; optional caching by merchant fingerprint
7. **Observability** — Prometheus metrics, structured logging, distributed tracing (OpenTelemetry)

## Future Improvements

- [ ] Webhook/notification on job completion
- [ ] Idempotency keys for upload deduplication
- [ ] Admin dashboard for job monitoring
- [ ] Pluggable anomaly rules engine
- [ ] S3-compatible object storage adapter
- [ ] Dead-letter queue for permanently failed tasks
- [ ] API authentication (JWT/API keys)
- [ ] Streaming CSV parser for very large files

## License

MIT
