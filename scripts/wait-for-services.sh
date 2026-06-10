#!/bin/bash
set -e

echo "Waiting for PostgreSQL..."
until python -c "
import os, sys, time
import psycopg2
url = os.environ.get('DATABASE_URL', '')
for _ in range(60):
    try:
        psycopg2.connect(url)
        sys.exit(0)
    except Exception:
        time.sleep(1)
sys.exit(1)
"; do
  sleep 1
done
echo "PostgreSQL is ready."

echo "Waiting for Redis..."
until python -c "
import os, sys, time
import redis
url = os.environ.get('REDIS_URL', 'redis://redis:6379/0')
for _ in range(60):
    try:
        r = redis.from_url(url)
        r.ping()
        sys.exit(0)
    except Exception:
        time.sleep(1)
sys.exit(1)
"; do
  sleep 1
done
echo "Redis is ready."
