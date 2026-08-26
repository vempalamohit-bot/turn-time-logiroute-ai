from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.database import get_db

router = APIRouter(prefix="/api/logiroute", tags=["LogiRoute AI"])


@router.get("/live-loads")
def live_loads(
    facility_id: str | None = Query(default=None),
    limit: int = Query(default=180, ge=1, le=500),
    db: Session = Depends(get_db),
) -> list[dict[str, object]]:
    rows = db.execute(
        text(
            """
            SELECT rt.load_id, rt.appt_id AS appointment_id,
                   COALESCE(c.carrier_name, 'Unassigned Carrier') AS carrier,
                   a.facility_id, f.facility_name, a.customer_name,
                   a.scheduled_time, rt.live_eta, rt.latitude, rt.longitude,
                   rt.speed_mph, rt.distance_remaining_miles,
                   rt.traffic_delay_minutes, rt.weather_delay_minutes,
                   rt.route_status, rt.current_location, rt.next_waypoint,
                   rt.last_ping, rt.eta_confidence, rt.signal_source,
                   GREATEST(0, EXTRACT(EPOCH FROM (rt.live_eta - a.scheduled_time)) / 60)::int AS late_minutes,
                   CASE
                     WHEN rt.live_eta > a.scheduled_time + interval '45 minutes' THEN 'Critical'
                     WHEN rt.live_eta > a.scheduled_time + interval '25 minutes' THEN 'High'
                     WHEN rt.live_eta > a.scheduled_time + interval '10 minutes' THEN 'Medium'
                     ELSE 'Low'
                   END AS risk_level
            FROM route_telemetry rt
            JOIN appointments a ON a.appt_id = rt.appt_id
            LEFT JOIN carriers c ON c.carrier_id = a.carrier_id
            LEFT JOIN facilities f ON f.facility_id = a.facility_id
            WHERE (:facility_id IS NULL OR a.facility_id = :facility_id)
            ORDER BY rt.live_eta, rt.appt_id
            LIMIT :limit
            """
        ),
        {"facility_id": facility_id, "limit": limit},
    ).mappings().all()
    return [serialize(dict(row)) for row in rows]


def serialize(row: dict[str, object]) -> dict[str, object]:
    for key, value in list(row.items()):
        if isinstance(value, datetime):
            row[key] = value.isoformat()
        elif hasattr(value, "as_tuple"):
            row[key] = float(value)  # Decimal
    return row
