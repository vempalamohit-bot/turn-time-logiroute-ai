# API reference

Interactive OpenAPI documentation is available at `/docs` when the API runs.

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/health` | Service health |
| GET | `/api/v1/dashboard/summary` | KPI summary |
| GET | `/api/v1/risks` | Ranked operational risks |
| GET | `/api/v1/appointments` | Appointment queue |
| GET | `/api/v1/docks` | Facility dock state |
| GET | `/api/v1/carriers` | Carrier performance |
| GET | `/api/v1/alerts` | Operational alerts |
| PATCH | `/api/v1/alerts/{id}/acknowledge` | Acknowledge alert |
| GET | `/api/v1/recommendations` | Recovery recommendations |
| PATCH | `/api/v1/recommendations/{id}/decision` | Accept, reject or reset a decision |
| POST | `/api/v1/what-if` | Simulate a dock/service recovery scenario |
| GET | `/api/v1/operations-brief` | Grounded executive operations brief |

