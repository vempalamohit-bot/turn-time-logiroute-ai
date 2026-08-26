#!/bin/sh
set -eu
python - <<'PY'
import os, time
import psycopg
url = os.environ["DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://")
for attempt in range(60):
    try:
        with psycopg.connect(url):
            print("Database is ready")
            break
    except Exception:
        if attempt == 59: raise
        time.sleep(2)
PY
alembic upgrade head
appointment_count=$(python - <<'PY'
import os, psycopg
url = os.environ["DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://")
with psycopg.connect(url) as conn, conn.cursor() as cur:
    cur.execute("SELECT COUNT(*) FROM appointments")
    print(cur.fetchone()[0])
PY
)
if [ "$appointment_count" = "0" ]; then
  seed_url=$(printf '%s' "$DATABASE_URL" | sed 's/postgresql+psycopg:/postgresql:/')
  python /app/database/seed/generate_demo_data.py --database-url "$seed_url" --reset --history-days 120 --historical-count 12000 --future-days 45
fi
python /app/backend/scripts/seed_logiroute.py
exec uvicorn app.main:app --host 0.0.0.0 --port 8105
