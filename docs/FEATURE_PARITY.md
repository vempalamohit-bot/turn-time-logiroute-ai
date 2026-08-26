# Turn Time Management feature parity

Audited against `anujbshukla/turn-time-management` `master` at commit `f5df958` on 2026-08-26. The merged implementation preserves the operational workflows while replacing historical-only arrival assumptions with live LogiRoute position and ETA signals.

| Capability | Implementation |
|---|---|
| Operational KPI dashboard | Appointments, expected late arrivals, remaining SLA context, recovery probability, detention exposure and on-time turns |
| Appointment intelligence | Searchable and filterable appointment queue with customer, carrier, type, pallet, schedule, live ETA, dock, SLA and risk data |
| Cascading filter context | Start/end date and time operating window, seeded-range/today presets, carrier, customer, appointment type, risk, pallet minimum and free-text filters; comparison toggle |
| Predictive turn risk | Low, Medium, High and Critical risk classification using route ETA and warehouse impact |
| Expected late arrivals | Live LogiRoute ETA compared with scheduled appointment time |
| Appointment workspace | Appointment context, SLA clock, route status, operational timeline, risk signals and impacted appointments API |
| Recovery recommendations | Dock reassignment and sequence-priority actions with confidence, minutes, cost and protected-load impact |
| Human decisions | Accept, Reject and Pending recommendation states persisted in PostgreSQL with activity audit |
| What-If | Dock/service intervention simulation with SLA recovery probability, remaining delay, minutes and cost avoided |
| Downstream impact | Three next appointments and projected impact minutes returned for the selected appointment |
| Dock visibility | Dock status, utilization, availability and assigned appointment queue |
| Carrier intelligence | Reliability score, on-time rate, total loads, current live loads and route exceptions |
| Alerts | Route, arrival, SLA and dock alerts with severity and acknowledgement workflow |
| Analytics | Risk distribution, route status, expected-late rate, traffic delay and financial exposure |
| AI Mission Center | Prioritized recovery missions with owner, due time, objective and appointment navigation |
| Global Copilot | Warehouse-wide questions for late arrivals, cost, docks, carriers and operating priorities |
| Appointment Copilot | Appointment-scoped explanation using current ETA, risk, dock and service context |
| AI operations brief | Grounded summary, priority and next action from current database values |
| LogiRoute AI | Separate vehicle workspace with location, coordinates, speed, distance, traffic, weather and live ETA; interactive truck tooltips and direct marker-to-appointment navigation |
| Data foundation | Independent PostgreSQL database with 29 appointments/loads, route telemetry, recommendations and alerts |
| Engineering foundation | React/TypeScript, FastAPI, PostgreSQL, Docker Compose, health checks, Swagger, tests and CI |
