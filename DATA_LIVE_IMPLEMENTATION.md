# CT — TTM-Scale Data + Live Demo Patch

This patch preserves the current CT UI and adds TTM-scale data plus automatic live updates.

## Data volume

The seed creates:

- **150,000 historical appointments** across the previous **365 days**
- **22,000 planning appointments** across the next **45 days**
- **172,000 total appointments**
- 10 distribution centers
- 50 carriers
- 100 realistic customer identities
- 12 docks per facility
- correlated appointment/load characteristics
- shipment-item JSON on every appointment
- current-window LogiRoute telemetry
- current-window recommendations and alerts

The historical 150,000 / 365-day target and 45-day planning-horizon design match the TTM generator.

## Data quality model

The generator deliberately correlates:

- carrier reliability → arrival delay
- weekday + seasonality → facility volume
- facility peak periods → congestion
- congestion + pallets + product complexity → service duration
- arrival delay + service duration + SLA → financial exposure
- traffic/weather/delay → risk score and risk level
- appointment risk → alerts and recovery recommendations

This means fields are not independent random values.

## Live behavior

The API starts a demo live loop every **15 seconds**:

- ETA changes slightly as route conditions change
- traffic/weather delay evolves
- distance remaining decreases
- speed/route telemetry updates
- route status changes
- appointment status advances naturally:
  - en route
  - arrived
  - in progress
  - completed
- risk score/root cause/exposure recalculates
- dock utilization moves
- new alerts can be emitted for meaningful live risk changes
- old telemetry is pruned after two days

The React UI polls the operational API every **15 seconds** without showing the initial loading screen again.
Appointment workspace/details also refresh every 15 seconds.
TTM Analytics refreshes every 30 seconds.

## Performance safeguards

The browser does **not** download all 172,000 appointments.

- `/api/v1/appointments` defaults to Atlanta's current operating day.
- `/api/v1/risks` defaults to the current Atlanta operating day.
- `/api/v1/logiroute/live-loads` returns the latest telemetry row per active load.
- `/api/v1/analytics` and `/api/v1/analytics/ttm-parity` use SQL aggregation over the full database.
- database indexes are added for facility/date, status/date, risk/status and telemetry lookups.

The full dataset is therefore available for historical intelligence without making the live page slow.

## Apply

Extract this ZIP over the existing project root.

### 1. Rebuild the API and frontend

```powershell
cd frontend
npm run build
cd ..
docker compose build api web --no-cache
docker compose up -d
docker compose ps
```

Confirm `loct-db`, `loct-api`, and `loct-web` are running and API/DB are healthy.

### 2. Replace the small demo dataset with TTM-scale data

Run once:

```powershell
docker compose exec api python -m app.seed_ct_scale --replace
```

This may take a few minutes because it creates 172,000 appointments and matching loads.

**Do not delete the Postgres volume.**

### 3. Verify the full dataset

```powershell
Invoke-RestMethod http://localhost:8105/api/v1/data/profile
```

Expected approximate output:

```text
appointments        : 172000
historical           : around 150000 plus today's already-past appointments
future               : remaining planning appointments
live_tick_seconds    : 15
```

The exact historical/future split changes during the day because today's appointments cross from future to historical in real time.

### 4. Open CT

```text
http://localhost:5185
```

Hard refresh with `Ctrl + Shift + R`.

The Appointments page should show roughly the current Atlanta operating-day volume rather than 172,000 rows. Analytics uses the full 365-day history.

## Important

The seed operation intentionally replaces the existing small demo data in the CT database. It does not modify the original Turn Time Management repository.
