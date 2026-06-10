# System Architecture & Design Documentation

## 1. draw.io Architecture Diagram Description

Use this description to recreate the diagram in [draw.io](https://app.diagrams.net/):

### Layers (top to bottom)

**Client Layer**
- Box: `Web/Mobile Client`
- Arrow down to `Load Balancer` (optional for scaled version)

**API Layer**
- Box: `FastAPI API Service` (port 8000)
- Sub-components inside:
  - `POST /jobs/upload`
  - `GET /jobs/{id}/status`
  - `GET /jobs/{id}/results`
  - `GET /jobs`
- Arrow right to `Shared Volume / S3` labeled "Store CSV"
- Arrow down to `Redis` labeled "Enqueue Celery Task"

**Message Queue Layer**
- Cylinder: `Redis Broker`
- Arrow down to `Celery Worker Pool`

**Worker Layer**
- Box: `Celery Worker(s)`
- Internal pipeline (left to right, connected boxes):
  1. `Step 1: Data Cleaning (Pandas)`
  2. `Step 2: Anomaly Detection`
  3. `Step 3: Gemini Batch Classification`
  4. `Step 4: Gemini Narrative Summary`
  5. `Step 5: Persist Results`
- Arrow from Step 3 & 4 to external box: `Google Gemini 1.5 Flash API`
- Arrow from Step 5 to `PostgreSQL`

**Data Layer**
- Cylinder: `PostgreSQL`
  - Tables: `jobs`, `transactions`, `job_summaries`
- Cylinder: `Redis` (also broker)
- Folder icon: `Upload Storage`

**Color coding suggestion**
- Blue: API layer
- Orange: Workers
- Green: Data stores
- Purple: External AI service

---

## 2. High-Level System Design

### Purpose

Ingest financial transaction CSVs asynchronously, normalize and enrich data with AI, detect spending anomalies, and expose queryable results via REST.

### Core Components

| Component | Responsibility |
|-----------|----------------|
| **API** | Request validation, job orchestration, read APIs |
| **Redis** | Celery message broker and result backend |
| **Celery Worker** | CPU/IO-bound pipeline execution |
| **PostgreSQL** | Durable storage for jobs, transactions, summaries |
| **Gemini API** | Category inference and narrative generation |

### Data Flow

```
CSV Upload → Job(pending) → Celery Task → Job(processing)
  → Clean → Anomaly → Classify (batched) → Summarize → Job(completed)
```

### Job State Machine

```
pending → processing → completed
                    ↘ failed
```

### Consistency Model

- **Strong consistency** for job status and persisted transactions (PostgreSQL ACID)
- **At-least-once** task delivery via Celery (idempotent job processing recommended for production)
- **Eventual consistency** between upload and results (async)

### Failure Handling

| Failure | Behavior |
|---------|----------|
| Invalid CSV | HTTP 400, no job created |
| Gemini timeout | 3 retries (2s, 4s, 8s), then `llm_failed=true`, job continues |
| Pipeline exception | Job `failed`, `error_message` stored |
| Worker crash | Celery redelivers task (with `task_acks_late`) |

---

## 3. Interview Explanation Notes

### Elevator pitch (30 seconds)

> "I built an async transaction processing pipeline. Users upload CSVs via FastAPI, which enqueues a Celery job on Redis. Workers clean data with Pandas, apply rule-based anomaly detection, batch-classify uncategorised rows with Gemini, and generate an AI narrative summary. Results are stored in PostgreSQL and exposed through paginated REST APIs. Everything runs in Docker Compose with zero manual setup."

### Key talking points

1. **Why async?** CSV + LLM processing can take seconds to minutes; HTTP shouldn't block.
2. **Why batch Gemini?** Cost, latency, and rate limits — one call per row doesn't scale.
3. **Why not fail on LLM errors?** Business value in cleaning + anomaly detection remains; partial success is better than total failure.
4. **Anomaly rules** — Simple, explainable rules (3× median, domestic USD) suitable for MVP; extensible to ML later.
5. **Schema design** — Separate `Job`, `Transaction`, `JobSummary` for normalization and fast status queries.

### Trade-offs made

- **Rule-based anomalies** vs ML: Chose rules for transparency and zero training data requirement.
- **Shared Docker volume** vs S3: Volume is simpler for Compose; S3 for production scale.
- **Single worker concurrency=2**: Balanced for demo; scale workers horizontally in prod.

---

## 4. How I Would Scale to 100× Traffic

### Traffic assumptions at 100×

- ~1000 uploads/minute (vs ~10 today)
- Larger CSVs, more concurrent Gemini calls
- Higher read QPS on status/results endpoints

### Scaling plan

#### Phase 1 — Horizontal scaling (quick wins)

```
                    ┌─── API Pod 1 ───┐
Client → ALB ──────┼─── API Pod 2 ───┼──→ PgBouncer → PostgreSQL Primary
                    └─── API Pod N ───┘         ↓
                                         Read Replicas (status/results)
                    
Redis Cluster ←── Celery Workers (auto-scaled on queue depth)
```

- **API**: 10–20 stateless replicas behind ALB
- **Workers**: K8s HPA on `celery queue length` metric
- **PgBouncer**: Pool connections, prevent DB exhaustion

#### Phase 2 — Decouple storage

- Move uploads to **S3** with pre-signed URLs (client uploads directly)
- API only receives metadata + S3 key
- Workers stream CSV from S3 (no shared volume)

#### Phase 3 — Optimize AI calls

- **Batch size tuning** based on token limits
- **Merchant-level cache**: `hash(merchant + notes) → category` in Redis (TTL 7 days)
- **Dedicated LLM queue** with rate limiter (token bucket)
- **Circuit breaker** on Gemini — fallback to rule-based category heuristics

#### Phase 4 — Database optimization

- Partition `transactions` by `created_at` or `job_id`
- Materialized view for `category_breakdown`
- Index: `(job_id)`, `(job_id, is_anomaly)`, `(status, created_at DESC)`

#### Phase 5 — Reliability & ops

- **DLQ** for poison messages
- **Idempotency**: `job_id` + content hash prevents duplicate processing
- **Observability**: RED metrics (Rate, Errors, Duration) per endpoint and task
- **Multi-AZ** Postgres (RDS) and Redis (ElastiCache)

#### Expected bottlenecks at scale

1. Gemini API rate limits → batching + caching + queue throttling
2. Postgres write throughput → batch inserts, connection pooling
3. Large result payloads → pagination on `/results`, cursor-based API

---

## 5. Common Reviewer Questions & Answers

### Q: Why Celery over FastAPI BackgroundTasks?

**A:** BackgroundTasks run in the API process — no horizontal scaling, no retry semantics, lost on restart. Celery provides distributed workers, retries, monitoring, and queue-based backpressure.

### Q: How do you prevent duplicate processing?

**A:** Current MVP uses unique job IDs per upload. Production would add content-hash idempotency and transactional outbox pattern for enqueue-after-commit.

### Q: What if the same CSV is uploaded twice?

**A:** Two separate jobs are created. Idempotency keys or dedup by file hash would be a natural enhancement.

### Q: Why PostgreSQL over MongoDB?

**A:** Relational model fits structured transactions; ACID for job state; strong querying for filters and aggregations; JSONB for flexible `top_merchants`.

### Q: How do you handle Gemini rate limits?

**A:** Batch requests, exponential backoff (2/4/8s), max 3 retries, then mark `llm_failed` and continue. At scale: dedicated rate-limited queue and caching.

### Q: Is anomaly detection enough for fraud?

**A:** No — these are heuristic flags for review, not fraud detection. Production would add velocity checks, geo mismatch, and ML models.

### Q: How would you secure this API?

**A:** API keys or OAuth2, rate limiting per tenant, virus scan on uploads, signed S3 URLs, secrets in Vault/SSM, network policies in K8s.

### Q: How do you test the pipeline end-to-end?

**A:** Unit tests for cleaning/anomaly; API tests with mocked DB/Celery; integration tests with testcontainers (Postgres + Redis); contract tests for Gemini responses with recorded fixtures.

### Q: What happens if the worker dies mid-job?

**A:** With `task_acks_late=True`, Redis redelivers the task. Job processing should be idempotent (delete + re-insert transactions for job_id) — which the current pipeline does.

### Q: Why Gemini 1.5 Flash?

**A:** Fast, cost-effective for classification and summarization at scale. Structured JSON output via `response_mime_type`.

### Q: How would you add real-time progress?

**A:** Store progress percentage in Redis (`job:{id}:progress`) updated per pipeline step; WebSocket or SSE endpoint for clients.

---

## Sequence Diagram (Mermaid)

```mermaid
sequenceDiagram
    participant C as Client
    participant API as FastAPI
    participant R as Redis
    participant W as Celery Worker
    participant G as Gemini API
    participant DB as PostgreSQL

    C->>API: POST /jobs/upload (CSV)
    API->>DB: Create Job (pending)
    API->>R: Enqueue process_transaction_job
    API-->>C: 202 {job_id, pending}

    R->>W: Deliver task
    W->>DB: Update Job (processing)
    W->>W: Clean & dedupe (Pandas)
    W->>W: Detect anomalies
    W->>G: Batch classify (JSON)
    G-->>W: Categories
    W->>G: Narrative summary (JSON)
    G-->>W: Summary
    W->>DB: Save transactions + JobSummary
    W->>DB: Update Job (completed)

    C->>API: GET /jobs/{id}/status
    API->>DB: Fetch job + summary
    API-->>C: {status, summary}

    C->>API: GET /jobs/{id}/results
    API->>DB: Fetch transactions
    API-->>C: {transactions, anomalies, breakdown}
```
