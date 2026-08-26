# Complete parity and merged-use-case specification

Baseline: `anujbshukla/turn-time-management`, `master`, commit `f5df95849e44016568641d0eb6fed15ad4598cb8`.

## Turn Time capabilities preserved

- Operational Health KPIs and intelligent KPI expansion
- Outcome and Risk Intelligence with labeled charts and operating feed
- Recommendation Intelligence, savings, action cards, and human decisions
- Global AI Warehouse Copilot and appointment-scoped Copilot conversation
- Executive Operations Center and Watch Operating Conditions
- AI Prediction Center, predictive timeline, risk matrix, and confidence
- ML model health, drift, accuracy, and retraining governance
- Live What-If with loaders, forklifts, product pre-staging, visible simulation state, and reset
- Live Appointment Operations with search, cascading filters, sorting, pagination, and page size
- Start/end date and time filters, presets, and comparisons
- Create, edit, and reschedule appointment workflows
- Detail drawer, risk assessment, explainability, operational intelligence, recovery plan, and event history
- Shipment line items and product handling context
- Recovery action selection and Accept / Reject / Pending decisions
- AI Mission Center, simulation, execution tracking, and realized outcomes
- Delay and SLA Miss Reasons and Recovery Plan Performance tables
- Dock Utilization and Warehouse Risk Heat Map with interactive layers
- Multi-appointment optimizer and dock/resource feasibility
- Complete warehouse operational, prediction, recommendation, decision, alert, model, and outcome data domains

## LogiRoute additions

- Separate LogiRoute AI navigation tab
- PostgreSQL `route_telemetry` linked one-to-one with appointments
- GPS, traffic, weather, speed, distance, waypoint, freshness, and ETA-confidence data
- Live ETA updates the appointment record so Turn Time risk and expected-late calculations consume route intelligence
- Interactive map markers with mouse and keyboard tooltips
- Tooltips show truck, carrier, appointment, schedule, live ETA, late status, location, distance, and speed
- Truck click opens the existing Turn Time appointment drawer, even outside the current page

## Human-in-the-loop rule

What-If is isolated and performs no database writes. Recommendations do not silently execute. Accept, Reject, and Pending remain explicit operator decisions with audit history.
