# Solution architecture

## Bounded contexts

| Context | Responsibility |
|---|---|
| Network operations | Loads, lanes, ETAs, route exceptions and financial exposure |
| Facility operations | Appointments, docks, SLA timing and service duration |
| Decision intelligence | Risk ordering, recommendations, cascade protection and simulations |
| Governance | Decisions, alert acknowledgement and activity history |

## Key logic

- **Expected late:** `estimated_arrival > scheduled_time` when no actual arrival exists.
- **Risk priority:** seeded risk score orders exceptions; production can replace this with an ML score without changing the API contract.
- **Recovery:** dock reassignment and service-time reduction estimate recovered minutes, remaining delay, SLA recovery probability and avoidable detention cost.
- **Grounded brief:** generated only from current API/database values. No external LLM is required for the runnable version.

## Integration pattern

Do not write into either source application. Use APIs, CDC or scheduled ingestion to populate canonical records. Preserve source IDs in `load_id` and `appointment_id` or add dedicated external ID columns when multiple sources can issue the same ID.

## Production hardening after acceptance testing

- Add SSO/OIDC and role-based facility access.
- Move secrets to the deployment platform's secret manager.
- Add Alembic migrations before changing the schema after initial release.
- Introduce a message bus for real-time route and warehouse events.
- Replace deterministic risk scores with governed model endpoints when labeled data is available.
- Add distributed traces, metrics and centralized logs.

