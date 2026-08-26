# Logistics Operations Control Tower

A standalone, GitHub-ready logistics decision-intelligence application combining route visibility with warehouse appointment and dock operations. It is a separate third use case and does not modify the Turn Time Management or LogiRoute AI projects.

## What is included

- Live operations dashboard and network KPIs
- Route and appointment risk prioritization
- Expected-late logic based on ETA versus scheduled time
- Dock utilization and availability
- Carrier reliability performance
- Financial exposure and recovery potential
- AI-style grounded operations brief
- Deterministic best-next-action recommendations
- What-if recovery simulation
- Accept/reject-ready recommendation workflow and activity audit log
- PostgreSQL schema with realistic seed data
- FastAPI REST API with Swagger documentation
- React + TypeScript responsive frontend
- Docker Compose, health checks, environment template and CI workflow
- Prebuilt frontend assets so local Docker startup does not depend on npm registry access
- 29 loads and appointments with live route telemetry, alerts and recovery actions

## Architecture

```mermaid
flowchart LR
  U[Operations user] --> W[React control tower]
  W --> A[FastAPI services]
  A --> D[(PostgreSQL)]
  A --> E[Risk and decision engine]
  E --> A
```

## Quick start with Docker

Prerequisites: Docker Desktop and Git.

```bash
git clone <your-github-repository-url>
cd logistics-operations-control-tower
cp .env.example .env
docker compose up --build
```

On Windows PowerShell, use `Copy-Item .env.example .env` instead of `cp`.

Open:

- Application: http://localhost:5185
- API documentation: http://localhost:8105/docs
- API health: http://localhost:8105/health
- PostgreSQL host port: `5544`

## Isolation from the original use cases

This repository runs independently and can stay open alongside Turn Time Management and LogiRoute AI.

| Resource | Logistics Control Tower |
|---|---|
| Browser URL | `http://localhost:5185` |
| API URL | `http://localhost:8105` |
| PostgreSQL host port | `5544` |
| Database | `loct_unified_ops` |
| Database user | `loct_app` |
| Containers | `loct-web`, `loct-api`, `loct-db` |
| Docker network | `loct_network` |
| Database volume | `loct_postgres_data` |

No container, database, volume, network, API endpoint or browser port is shared with the original applications. Do not copy an `.env` file from either original project into this repository.

Stop the application with `docker compose down`. To erase and recreate the database seed, run `docker compose down -v` and then `docker compose up --build`.

## Run without Docker

Start PostgreSQL and execute `database/init.sql`. Then:

```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
set DATABASE_URL=postgresql+psycopg://loct_app:loct_local_password@localhost:5544/loct_unified_ops
uvicorn app.main:app --reload --port 8105
```

In a second terminal:

```bash
cd frontend
npm install
npm run dev
```

## Test commands

```bash
cd backend && pytest
cd frontend && npm run build
docker compose config
```

## Project structure

```text
backend/       FastAPI application, services and tests
database/      PostgreSQL schema and seed data
frontend/      React + TypeScript application
docs/          Architecture, API and test guidance
.github/       GitHub Actions build workflow
```

The committed `frontend/dist` directory is the validated production frontend used by Docker. When changing frontend source, run `npm ci && npm run build` and commit the refreshed `dist` files.

## Demo upgrade or data reset

This release expands the database schema and seed data. When replacing an earlier download, recreate only this project's dedicated volume:

```powershell
docker compose down -v
docker compose up --build -d
docker compose ps
```

This does not affect Turn Time Management, LogiRoute AI, or their databases.

## GitHub upload

```bash
git init
git add .
git commit -m "Initial Logistics Operations Control Tower"
git branch -M main
git remote add origin <your-github-repository-url>
git push -u origin main
```

## Production integration boundary

The included seeded database makes this project independently runnable. For enterprise deployment, replace or augment ingestion with read-only APIs or event feeds from Turn Time Management and LogiRoute AI. Keep source-system ownership intact and map their records into this control tower's canonical load, appointment, dock, carrier, alert and recommendation contracts.
