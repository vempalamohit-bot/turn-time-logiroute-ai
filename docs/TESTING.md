# Acceptance testing checklist

## Startup

- `docker compose up --build` completes successfully.
- Database, API and web containers become healthy/running.
- `/health` returns `healthy`; `/docs` loads.

## Dashboard

- KPI cards load from the API.
- Priority risks are ordered by risk score.
- Selecting a risk updates the Decision Center.
- Dock utilization displays all Atlanta docks.
- Generate Brief opens a data-grounded brief.

## Decisions

- Run what-if displays recovery probability, minutes and cost.
- Accept removes the pending recommendation.
- Refreshing preserves the accepted decision.
- The decision is recorded in `activity_log`.

## Data validation

- APP-1042 is expected late because ETA is after scheduled time.
- LD-9842 is the highest-ranked risk.
- D-02 is ready and is the proposed recovery dock.
- Carrier performance matches seeded values.

## Responsive and failure states

- Validate desktop, tablet and mobile layouts.
- Stop the API and confirm the frontend shows a recoverable error state.
- Restart the API and use Try Again.

