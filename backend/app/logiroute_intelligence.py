from __future__ import annotations

import math
import uuid
from datetime import datetime, timedelta, timezone
from statistics import mean, pstdev
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from .config import get_settings
from .database import get_db
from .models import (
    Alert,
    Appointment,
    Carrier,
    Dock,
    Facility,
    Load,
    LogiRouteApprovalWorkflow,
    LogiRouteAuditEvent,
    LogiRouteCostSnapshot,
    LogiRouteDeviationEvent,
    RouteTelemetry,
)


router = APIRouter(prefix="/api/v1/logiroute", tags=["LogiRoute AI"])
settings = get_settings()

GEOFENCE_RADIUS_MILES = 1.5
HOS_DRIVE_LIMIT_MINUTES = 11 * 60
DEVIATION_REASON_CODES = {
    "traffic",
    "road_closure",
    "accident",
    "weather",
    "emergency",
    "customer_request",
    "vehicle_issue",
    "navigation_issue",
    "dispatcher_instruction",
    "driver_selected_alternate_route",
    "other_operational_reason",
}


class RouteWhatIfRequest(BaseModel):
    load_id: str
    route_mode: str = "traffic_optimized"


class LogiRouteCopilotRequest(BaseModel):
    load_id: str
    question: str


class DeviationReasonRequest(BaseModel):
    reason_code: str
    reason_note: str | None = None
    reported_by: str = "dispatcher"


class ApprovalDecisionRequest(BaseModel):
    decision: str
    decided_by: str = "operations_manager"
    decision_note: str | None = None


def _f(value: Any, default: float = 0.0) -> float:
    if value is None:
        return default
    return float(value)


def _haversine(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius = 3958.7613
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * radius * math.asin(math.sqrt(a))


def _facility_point(db: Session, facility_id: str) -> tuple[float, float]:
    row = db.execute(
        text(
            """
            SELECT latitude, longitude
            FROM facilities
            WHERE facility_id=:facility_id
            """
        ),
        {"facility_id": facility_id},
    ).first()
    if row and row[0] is not None and row[1] is not None:
        return float(row[0]), float(row[1])

    fallback = {
        "FAC001": (33.7490, -84.3880),
        "FAC002": (32.7767, -96.7970),
        "FAC003": (41.8781, -87.6298),
        "FAC004": (40.7357, -74.1724),
        "FAC005": (34.0522, -118.2437),
        "FAC006": (25.7617, -80.1918),
        "FAC007": (47.6062, -122.3321),
        "FAC008": (33.4484, -112.0740),
        "FAC009": (39.7392, -104.9903),
        "FAC010": (29.7604, -95.3698),
    }
    return fallback.get(facility_id, fallback["FAC001"])


def _load_context(db: Session, load_id: str):
    row = db.execute(
        select(Load, Appointment, Carrier, Facility)
        .join(Appointment, Appointment.load_id == Load.load_id)
        .join(Carrier, Carrier.carrier_id == Load.carrier_id)
        .join(Facility, Facility.facility_id == Appointment.facility_id)
        .where(Load.load_id == load_id)
        .limit(1)
    ).first()
    if not row:
        raise HTTPException(404, "Load not found")
    return row


def _telemetry(db: Session, load_id: str, limit: int = 240) -> list[RouteTelemetry]:
    return list(
        reversed(
            db.execute(
                select(RouteTelemetry)
                .where(RouteTelemetry.load_id == load_id)
                .order_by(RouteTelemetry.recorded_at.desc())
                .limit(limit)
            )
            .scalars()
            .all()
        )
    )


def _eta_for_point(point: RouteTelemetry) -> datetime:
    speed = max(18.0, _f(point.speed_mph, 45.0))
    remaining = max(0.0, _f(point.distance_remaining_miles))
    drive_minutes = remaining / speed * 60
    delays = int(point.traffic_delay_minutes or 0) + int(point.weather_delay_minutes or 0)
    return point.recorded_at + timedelta(minutes=drive_minutes + delays)


def _eta_confidence(points: list[RouteTelemetry], latest: RouteTelemetry | None) -> float:
    if not latest:
        return 0.0
    recent = points[-16:]
    speeds = [_f(p.speed_mph) for p in recent if _f(p.speed_mph) > 0]
    speed_cv = (pstdev(speeds) / mean(speeds)) if len(speeds) >= 2 and mean(speeds) else 0.0
    stale_minutes = max(
        0.0,
        (datetime.now(timezone.utc) - latest.recorded_at).total_seconds() / 60,
    )
    disruption = (
        int(latest.traffic_delay_minutes or 0) * 0.004
        + int(latest.weather_delay_minutes or 0) * 0.005
    )
    distance_penalty = min(0.07, _f(latest.distance_remaining_miles) / 1800)
    score = 0.975 - min(0.12, speed_cv * 0.22) - min(0.10, stale_minutes * 0.012) - disruption - distance_penalty
    return round(max(0.65, min(0.98, score)), 3)


def _dwell(points: list[RouteTelemetry]) -> dict[str, Any]:
    if not points:
        return {"active": False, "minutes": 0, "severity": "none"}
    run: list[RouteTelemetry] = []
    for p in reversed(points):
        if _f(p.speed_mph) <= 4.0:
            run.append(p)
        else:
            break
    if len(run) < 2:
        return {"active": False, "minutes": 0, "severity": "none"}
    minutes = abs((run[0].recorded_at - run[-1].recorded_at).total_seconds()) / 60
    return {
        "active": minutes >= 5,
        "minutes": round(minutes, 1),
        "severity": "high" if minutes >= 20 else "medium" if minutes >= 10 else "low",
    }


def _route_deviation(points: list[RouteTelemetry]) -> dict[str, Any]:
    recent = points[-10:]
    if len(recent) < 4:
        return {"detected": False, "miles_away_from_progress": 0.0, "reason": "Insufficient history"}

    distances = [_f(p.distance_remaining_miles) for p in recent]
    min_regression = max(0.5, float(settings.route_deviation_min_progress_regression_miles))
    noise = max(0.0, float(settings.route_deviation_noise_tolerance_miles))
    needed_increases = max(1, int(settings.route_deviation_min_consecutive_increases))

    increase = distances[-1] - min(distances[:-1])
    progressive_increases = 0
    for idx in range(1, len(distances)):
        if (distances[idx] - distances[idx - 1]) > noise:
            progressive_increases += 1

    detected = increase >= min_regression and progressive_increases >= needed_increases
    return {
        "detected": detected,
        "miles_away_from_progress": round(max(0.0, increase), 1),
        "reason": "Distance to facility increased beyond policy threshold across consecutive GPS updates" if detected else "Vehicle remains on the expected inbound progression",
        "policy": {
            "min_progress_regression_miles": min_regression,
            "noise_tolerance_miles": noise,
            "min_consecutive_increases": needed_increases,
            "observed_increases": progressive_increases,
        },
    }


def ensure_logiroute_enterprise_schema(db: Session) -> None:
    statements = [
        """
        CREATE TABLE IF NOT EXISTS logiroute_cost_snapshots (
            snapshot_id BIGSERIAL PRIMARY KEY,
            load_id varchar(20) NOT NULL REFERENCES loads(load_id),
            appointment_id varchar(20) NOT NULL REFERENCES appointments(appointment_id),
            planned_distance_miles numeric(10,2) NOT NULL DEFAULT 0,
            current_estimated_distance_miles numeric(10,2) NOT NULL DEFAULT 0,
            planned_cost_usd numeric(12,2) NOT NULL DEFAULT 0,
            estimated_cost_usd numeric(12,2) NOT NULL DEFAULT 0,
            actual_cost_usd numeric(12,2),
            cost_variance_usd numeric(12,2) NOT NULL DEFAULT 0,
            cost_variance_pct numeric(7,2) NOT NULL DEFAULT 0,
            fuel_cost_usd numeric(12,2) NOT NULL DEFAULT 0,
            toll_cost_usd numeric(12,2) NOT NULL DEFAULT 0,
            driver_cost_usd numeric(12,2) NOT NULL DEFAULT 0,
            maintenance_cost_usd numeric(12,2) NOT NULL DEFAULT 0,
            detention_cost_usd numeric(12,2) NOT NULL DEFAULT 0,
            load_factor_cost_usd numeric(12,2) NOT NULL DEFAULT 0,
            last_recalculated_at timestamptz NOT NULL DEFAULT now()
        )
        """,
        "ALTER TABLE logiroute_cost_snapshots ADD COLUMN IF NOT EXISTS detention_cost_usd numeric(12,2) NOT NULL DEFAULT 0",
        "ALTER TABLE logiroute_cost_snapshots ADD COLUMN IF NOT EXISTS load_factor_cost_usd numeric(12,2) NOT NULL DEFAULT 0",
        """
        CREATE TABLE IF NOT EXISTS logiroute_deviation_events (
            event_id BIGSERIAL PRIMARY KEY,
            load_id varchar(20) NOT NULL REFERENCES loads(load_id),
            appointment_id varchar(20) NOT NULL REFERENCES appointments(appointment_id),
            detected_at timestamptz NOT NULL DEFAULT now(),
            status varchar(30) NOT NULL DEFAULT 'open',
            classification varchar(60) NOT NULL DEFAULT 'unauthorized_unexplained_route_deviation',
            deviation_miles numeric(8,2) NOT NULL DEFAULT 0,
            additional_minutes integer NOT NULL DEFAULT 0,
            additional_cost_usd numeric(12,2) NOT NULL DEFAULT 0,
            probable_reason varchar(80),
            reason_code varchar(80),
            reason_note text,
            reason_reported_by varchar(40),
            reason_reported_at timestamptz,
            approved_by varchar(120),
            approved_at timestamptz
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS logiroute_approval_workflows (
            approval_id BIGSERIAL PRIMARY KEY,
            load_id varchar(20) NOT NULL REFERENCES loads(load_id),
            appointment_id varchar(20) NOT NULL REFERENCES appointments(appointment_id),
            deviation_event_id bigint REFERENCES logiroute_deviation_events(event_id),
            status varchar(30) NOT NULL DEFAULT 'pending',
            required boolean NOT NULL DEFAULT false,
            reason text NOT NULL,
            requested_cost_impact_usd numeric(12,2) NOT NULL DEFAULT 0,
            requested_at timestamptz NOT NULL DEFAULT now(),
            decided_by varchar(120),
            decided_at timestamptz,
            decision_note text
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS logiroute_audit_events (
            audit_id BIGSERIAL PRIMARY KEY,
            load_id varchar(20) NOT NULL REFERENCES loads(load_id),
            appointment_id varchar(20) NOT NULL REFERENCES appointments(appointment_id),
            event_type varchar(60) NOT NULL,
            detail jsonb,
            created_at timestamptz NOT NULL DEFAULT now()
        )
        """,
        "CREATE INDEX IF NOT EXISTS ix_lr_cost_load ON logiroute_cost_snapshots(load_id, last_recalculated_at DESC)",
        "CREATE INDEX IF NOT EXISTS ix_lr_dev_load ON logiroute_deviation_events(load_id, detected_at DESC)",
        "CREATE INDEX IF NOT EXISTS ix_lr_approval_load ON logiroute_approval_workflows(load_id, status, requested_at DESC)",
        "CREATE INDEX IF NOT EXISTS ix_lr_audit_load ON logiroute_audit_events(load_id, created_at DESC)",
    ]
    for stmt in statements:
        db.execute(text(stmt))
    db.commit()


def _cost_components(
    distance_miles: float,
    drive_minutes: float,
    traffic: int,
    weather: int,
    dwell_minutes: float = 0.0,
    pallet_count: int = 0,
    total_weight_lbs: float = 0.0,
) -> dict[str, float]:
    """Full real-world trip cost: fuel + tolls + driver time + truck operating
    (maintenance) cost + waiting/detention + material/load factor + route
    disruption (route cost factor from traffic/weather/deviation).
    """
    fuel = distance_miles * settings.route_cost_fuel_per_mile_usd
    toll = distance_miles * settings.route_cost_toll_per_mile_usd
    driver = (drive_minutes / 60.0) * settings.route_cost_driver_per_hour_usd
    maintenance = distance_miles * settings.route_cost_maintenance_per_mile_usd
    disruption = max(0.0, (traffic * 1.1) + (weather * 1.3))
    detention = max(0.0, dwell_minutes) / 60.0 * settings.route_cost_detention_per_hour_usd
    weight_ratio = max(0.0, total_weight_lbs) / 40000.0
    load_factor = (distance_miles * weight_ratio * settings.route_cost_load_factor_per_mile_usd) + (
        max(0, pallet_count) * settings.route_cost_per_pallet_handling_usd
    )
    total = fuel + toll + driver + maintenance + disruption + detention + load_factor
    return {
        "fuel": round(fuel, 2),
        "toll": round(toll, 2),
        "driver": round(driver, 2),
        "maintenance": round(maintenance, 2),
        "disruption": round(disruption, 2),
        "detention": round(detention, 2),
        "load_factor": round(load_factor, 2),
        "total": round(total, 2),
    }


def _audit(
    db: Session,
    load_id: str,
    appointment_id: str,
    event_type: str,
    detail: dict[str, Any],
) -> None:
    db.add(
        LogiRouteAuditEvent(
            load_id=load_id,
            appointment_id=appointment_id,
            event_type=event_type,
            detail=detail,
            created_at=datetime.now(timezone.utc),
        )
    )


def _notify_warehouse(
    db: Session,
    load_id: str,
    appointment_id: str,
    severity: str,
    title: str,
    message: str,
) -> None:
    """Push an AI-generated ETA/cost-change explanation into the same alerts
    feed the warehouse already monitors (Turn Time Alerts), instead of only
    logging it to the LogiRoute audit trail.
    """
    now = datetime.now(timezone.utc)
    alert_id = f"ALT-LR-{uuid.uuid4().hex[:16]}"
    db.add(
        Alert(
            alert_id=alert_id,
            appointment_id=appointment_id,
            severity=severity,
            title=title,
            message=message,
            acknowledged=False,
            created_at=now,
        )
    )
    _audit(db, load_id, appointment_id, "WAREHOUSE_NOTIFIED", {"alert_id": alert_id, "title": title, "message": message})


def _classify_deviation(traffic_delay: int, weather_delay: int, reason_code: str | None) -> tuple[str, str | None]:
    if reason_code:
        return "legitimate_reason_provided", reason_code
    if weather_delay >= int(settings.route_legitimate_weather_delay_minutes):
        return "likely_legitimate_operational_deviation", "weather"
    if traffic_delay >= int(settings.route_legitimate_traffic_delay_minutes):
        return "likely_legitimate_operational_deviation", "traffic"
    return "unauthorized_unexplained_route_deviation", None


def _run_route_update_cycle(
    db: Session,
    load: Load,
    appointment: Appointment,
    latest: RouteTelemetry | None,
    deviation: dict[str, Any],
    dwell: dict[str, Any] | None = None,
) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    planned_distance = max(1.0, _f(load.distance_miles, 1.0))
    speed = max(18.0, _f(latest.speed_mph, 45.0)) if latest else 45.0
    traffic = int(latest.traffic_delay_minutes or 0) if latest else 0
    weather = int(latest.weather_delay_minutes or 0) if latest else 0

    baseline_minutes = planned_distance / 45.0 * 60.0
    modeled_minutes = max(
        baseline_minutes,
        (planned_distance / speed * 60.0) + traffic + weather,
    )
    deviation_miles = max(0.0, _f(deviation.get("miles_away_from_progress", 0.0))) if deviation.get("detected") else 0.0
    estimated_distance = planned_distance + deviation_miles
    estimated_minutes = modeled_minutes + (deviation_miles / speed * 60.0)
    dwell_minutes = _f((dwell or {}).get("minutes", 0.0))
    pallet_count = int(appointment.pallet_count or 0)
    total_weight_lbs = _f(appointment.total_weight_lbs)

    planned_cost = _cost_components(planned_distance, baseline_minutes, 0, 0, 0.0, pallet_count, total_weight_lbs)
    estimated_cost = _cost_components(
        estimated_distance, estimated_minutes, traffic, weather, dwell_minutes, pallet_count, total_weight_lbs
    )

    actual_cost_value: float | None = None
    if (appointment.status or "").lower() == "completed" and load.actual_departure and appointment.departed_at:
        actual_minutes = max(1.0, (appointment.departed_at - load.actual_departure).total_seconds() / 60.0)
        actual_cost_value = _cost_components(
            estimated_distance, actual_minutes, traffic, weather, dwell_minutes, pallet_count, total_weight_lbs
        )["total"]

    variance = round(estimated_cost["total"] - planned_cost["total"], 2)
    variance_pct = round((variance / planned_cost["total"] * 100.0) if planned_cost["total"] else 0.0, 2)

    snapshot = db.execute(
        select(LogiRouteCostSnapshot)
        .where(LogiRouteCostSnapshot.load_id == load.load_id)
        .order_by(LogiRouteCostSnapshot.last_recalculated_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    if not snapshot:
        snapshot = LogiRouteCostSnapshot(load_id=load.load_id, appointment_id=appointment.appointment_id)
        db.add(snapshot)

    snapshot.appointment_id = appointment.appointment_id
    snapshot.planned_distance_miles = round(planned_distance, 2)
    snapshot.current_estimated_distance_miles = round(estimated_distance, 2)
    snapshot.planned_cost_usd = planned_cost["total"]
    snapshot.estimated_cost_usd = estimated_cost["total"]
    snapshot.actual_cost_usd = actual_cost_value
    snapshot.cost_variance_usd = variance
    snapshot.cost_variance_pct = variance_pct
    snapshot.fuel_cost_usd = estimated_cost["fuel"]
    snapshot.toll_cost_usd = estimated_cost["toll"]
    snapshot.driver_cost_usd = estimated_cost["driver"]
    snapshot.maintenance_cost_usd = estimated_cost["maintenance"]
    snapshot.detention_cost_usd = estimated_cost["detention"]
    snapshot.load_factor_cost_usd = estimated_cost["load_factor"]
    snapshot.last_recalculated_at = now

    open_event = db.execute(
        select(LogiRouteDeviationEvent)
        .where(
            LogiRouteDeviationEvent.load_id == load.load_id,
            LogiRouteDeviationEvent.status.in_(["open", "pending_review", "reason_submitted"]),
        )
        .order_by(LogiRouteDeviationEvent.detected_at.desc())
        .limit(1)
    ).scalar_one_or_none()

    deviation_event = open_event
    additional_minutes = int(round((deviation_miles / speed) * 60.0)) if speed > 0 else 0
    additional_cost = round(max(0.0, variance), 2)

    if deviation.get("detected"):
        reason_code = open_event.reason_code if open_event else None
        classification, probable_reason = _classify_deviation(traffic, weather, reason_code)

        if not open_event:
            deviation_event = LogiRouteDeviationEvent(
                load_id=load.load_id,
                appointment_id=appointment.appointment_id,
                detected_at=now,
                status="open",
                classification=classification,
                deviation_miles=round(deviation_miles, 2),
                additional_minutes=additional_minutes,
                additional_cost_usd=additional_cost,
                probable_reason=probable_reason,
            )
            db.add(deviation_event)
            _audit(
                db,
                load.load_id,
                appointment.appointment_id,
                "DEVIATION_DETECTED",
                {
                    "classification": classification,
                    "deviation_miles": round(deviation_miles, 2),
                    "additional_minutes": additional_minutes,
                    "additional_cost_usd": additional_cost,
                    "probable_reason": probable_reason,
                },
            )
            eta_note = (
                f" Current tracked ETA is {appointment.estimated_arrival.strftime('%-I:%M %p')}."
                if appointment.estimated_arrival
                else ""
            )
            reason_note = (
                f"Probable cause: {probable_reason.replace('_', ' ')}."
                if probable_reason
                else "No reason has been provided yet by the driver/dispatcher."
            )
            _notify_warehouse(
                db,
                load.load_id,
                appointment.appointment_id,
                severity="critical" if classification == "unauthorized_unexplained_route_deviation" and additional_cost >= float(settings.route_cost_material_impact_usd) else "high" if classification == "unauthorized_unexplained_route_deviation" else "medium",
                title=f"AI route update — {load.load_id} route deviation detected",
                message=(
                    f"LogiRoute AI detected a {classification.replace('_', ' ')} on {load.load_id} "
                    f"({round(deviation_miles, 1)} mi off the planned route). Recalculated impact: "
                    f"+{additional_minutes} min ETA and +${additional_cost:,.2f} estimated cost."
                    f"{eta_note} {reason_note}"
                ),
            )
        else:
            open_event.classification = classification
            open_event.deviation_miles = round(deviation_miles, 2)
            open_event.additional_minutes = additional_minutes
            open_event.additional_cost_usd = additional_cost
            open_event.probable_reason = probable_reason
            open_event.status = "reason_submitted" if open_event.reason_code else "open"
    elif open_event and open_event.status in {"open", "pending_review"}:
        open_event.status = "closed"
        _audit(
            db,
            load.load_id,
            appointment.appointment_id,
            "DEVIATION_CLOSED",
            {"reason": "No active route deviation in latest cycle"},
        )

    material = (
        abs(variance) >= float(settings.route_cost_material_impact_usd)
        or abs(variance_pct) >= float(settings.route_approval_material_variance_pct)
    )
    unapproved_unexplained = bool(
        deviation_event
        and deviation_event.classification == "unauthorized_unexplained_route_deviation"
        and deviation_event.status in {"open", "pending_review", "reason_submitted"}
    )
    approval_required = material or unapproved_unexplained

    cooldown_start = now - timedelta(minutes=max(1, int(settings.route_approval_cooldown_minutes)))
    recent_approval = db.execute(
        select(LogiRouteApprovalWorkflow)
        .where(
            LogiRouteApprovalWorkflow.load_id == load.load_id,
            LogiRouteApprovalWorkflow.requested_at >= cooldown_start,
        )
        .order_by(LogiRouteApprovalWorkflow.requested_at.desc())
        .limit(1)
    ).scalar_one_or_none()

    pending_approval = db.execute(
        select(LogiRouteApprovalWorkflow)
        .where(
            LogiRouteApprovalWorkflow.load_id == load.load_id,
            LogiRouteApprovalWorkflow.status == "pending",
        )
        .order_by(LogiRouteApprovalWorkflow.requested_at.desc())
        .limit(1)
    ).scalar_one_or_none()

    if approval_required and not pending_approval and not recent_approval:
        reason = (
            "Material cost/risk impact detected from route change"
            if material
            else "Unexplained route deviation requires manager review"
        )
        pending_approval = LogiRouteApprovalWorkflow(
            load_id=load.load_id,
            appointment_id=appointment.appointment_id,
            deviation_event_id=deviation_event.event_id if deviation_event else None,
            status="pending",
            required=True,
            reason=reason,
            requested_cost_impact_usd=abs(variance),
            requested_at=now,
        )
        db.add(pending_approval)
        _audit(
            db,
            load.load_id,
            appointment.appointment_id,
            "APPROVAL_REQUESTED",
            {
                "reason": reason,
                "requested_cost_impact_usd": abs(variance),
            },
        )
        _notify_warehouse(
            db,
            load.load_id,
            appointment.appointment_id,
            severity="critical" if abs(variance) >= float(settings.route_cost_material_impact_usd) * 2 else "high",
            title=f"AI cost/ETA update — {load.load_id} requires management approval",
            message=(
                f"LogiRoute AI recalculated the route for {load.load_id}: estimated cost moved "
                f"{'up' if variance >= 0 else 'down'} ${abs(variance):,.2f} ({variance_pct:+.1f}%) to "
                f"${estimated_cost['total']:,.2f} (planned ${planned_cost['total']:,.2f}). {reason}."
            ),
        )

    _audit(
        db,
        load.load_id,
        appointment.appointment_id,
        "ROUTE_UPDATE_CYCLE",
        {
            "route_update_interval_minutes": settings.route_update_interval_minutes,
            "deviation_detected": bool(deviation.get("detected")),
            "estimated_cost_usd": estimated_cost["total"],
            "cost_variance_usd": variance,
            "cost_variance_pct": variance_pct,
            "approval_required": approval_required,
            "approval_cooldown_active": bool(recent_approval),
        },
    )
    db.commit()

    recent_audit = db.execute(
        select(LogiRouteAuditEvent)
        .where(LogiRouteAuditEvent.load_id == load.load_id)
        .order_by(LogiRouteAuditEvent.created_at.desc())
        .limit(8)
    ).scalars().all()

    return {
        "cost_snapshot": snapshot,
        "deviation_event": deviation_event,
        "pending_approval": pending_approval,
        "approval_required": approval_required,
        "recent_approval": recent_approval,
        "recent_audit": recent_audit,
    }


def _hos(load: Load, now: datetime) -> dict[str, Any]:
    start = load.actual_departure or load.planned_departure
    if not start:
        return {
            "modeled": True,
            "drive_minutes_used": 0,
            "drive_minutes_remaining": HOS_DRIVE_LIMIT_MINUTES,
            "risk": "unknown",
        }
    used = max(0, int((now - start).total_seconds() / 60))
    remaining = max(0, HOS_DRIVE_LIMIT_MINUTES - used)
    risk = "critical" if remaining <= 30 else "high" if remaining <= 60 else "medium" if remaining <= 120 else "low"
    return {
        "modeled": True,
        "drive_minutes_used": used,
        "drive_minutes_remaining": remaining,
        "risk": risk,
    }


def _events(points: list[RouteTelemetry], facility_lat: float, facility_lon: float) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    previous_status = None
    was_inside = False

    for point in points[-120:]:
        lat, lon = _f(point.latitude), _f(point.longitude)
        geofence_distance = _haversine(lat, lon, facility_lat, facility_lon)
        inside = geofence_distance <= GEOFENCE_RADIUS_MILES

        if point.route_status != previous_status:
            if previous_status is not None:
                result.append(
                    {
                        "type": "route_status",
                        "severity": "high" if point.route_status in {"major_disruption", "delayed"} else "info",
                        "title": f"Route status changed to {point.route_status.replace('_', ' ')}",
                        "recorded_at": point.recorded_at,
                        "latitude": lat,
                        "longitude": lon,
                        "detail": f"Traffic {point.traffic_delay_minutes or 0} min · weather {point.weather_delay_minutes or 0} min",
                    }
                )
            previous_status = point.route_status

        if inside and not was_inside:
            result.append(
                {
                    "type": "geofence_entry",
                    "severity": "info",
                    "title": "Facility geofence entered",
                    "recorded_at": point.recorded_at,
                    "latitude": lat,
                    "longitude": lon,
                    "detail": f"Vehicle entered the {GEOFENCE_RADIUS_MILES:.1f}-mile facility arrival zone",
                }
            )
        was_inside = inside

    return result[-20:]


def _alternatives(
    latest: RouteTelemetry | None,
    appointment: Appointment,
    confidence: float,
    canonical_eta: datetime,
) -> list[dict[str, Any]]:
    """
    Build route alternatives from the same canonical live ETA used by the
    rest of Turn Time / LogiRoute.

    We deliberately do NOT calculate a second independent "current ETA" here.

    Alternative ETA =
        canonical current ETA
        + additional detour travel time
        - avoidable traffic/weather delay

    This keeps every UI surface numerically reconciled while still letting
    route conditions change the value of a modeled alternative.
    """
    if not latest:
        return []

    speed = max(22.0, _f(latest.speed_mph, 45.0))
    distance = max(0.0, _f(latest.distance_remaining_miles))
    traffic = max(0, int(latest.traffic_delay_minutes or 0))
    weather = max(0, int(latest.weather_delay_minutes or 0))
    reference_time = latest.recorded_at

    current_minutes = max(
        0.0,
        (canonical_eta - reference_time).total_seconds() / 60.0,
    )

    modes = [
        {
            "mode": "current",
            "label": "Current route",
            "distance_factor": 1.00,
            "traffic_reduction": 0.00,
            "weather_reduction": 0.00,
            "confidence_delta": 0.00,
            "description": "Current live ETA used across Turn Time and LogiRoute",
        },
        {
            "mode": "traffic_optimized",
            "label": "Traffic-optimized",
            "distance_factor": 1.04,
            "traffic_reduction": 0.55,
            "weather_reduction": 0.00,
            "confidence_delta": -0.01,
            "description": "Modeled detour trading a small mileage increase for lower traffic exposure",
        },
        {
            "mode": "reliability_first",
            "label": "Reliability-first",
            "distance_factor": 1.08,
            "traffic_reduction": 0.28,
            "weather_reduction": 0.35,
            "confidence_delta": 0.02,
            "description": "Modeled corridor favoring more stable traffic and weather conditions",
        },
    ]

    result: list[dict[str, Any]] = []
    pallet_count = int(appointment.pallet_count or 0)
    total_weight_lbs = _f(appointment.total_weight_lbs)

    for config in modes:
        if config["mode"] == "current":
            delta_minutes = 0.0
            modeled_distance = distance
            travel_minutes = current_minutes
            eta = canonical_eta
            residual_traffic = traffic
            residual_weather = weather
        else:
            extra_distance = max(
                0.0,
                distance * float(config["distance_factor"]) - distance,
            )
            detour_penalty = extra_distance / speed * 60.0

            traffic_saved = traffic * float(config["traffic_reduction"])
            weather_saved = weather * float(config["weather_reduction"])
            avoidable_delay_saved = traffic_saved + weather_saved
            residual_traffic = max(0, round(traffic - traffic_saved))
            residual_weather = max(0, round(weather - weather_saved))

            delta_minutes = detour_penalty - avoidable_delay_saved
            travel_minutes = max(0.0, current_minutes + delta_minutes)
            eta = reference_time + timedelta(minutes=travel_minutes)
            modeled_distance = distance * float(config["distance_factor"])

        late = max(
            0,
            int(round((eta - appointment.scheduled_time).total_seconds() / 60)),
        )
        estimated_cost_usd = _cost_components(
            modeled_distance, travel_minutes, residual_traffic, residual_weather, 0.0, pallet_count, total_weight_lbs
        )["total"]

        result.append(
            {
                "mode": config["mode"],
                "label": config["label"],
                "description": config["description"],
                "distance_miles": round(modeled_distance, 1),
                "travel_minutes": int(round(travel_minutes)),
                "eta": eta,
                "late_minutes": late,
                "estimated_cost_usd": round(estimated_cost_usd, 2),
                "eta_confidence": round(
                    max(
                        0.64,
                        min(
                            0.98,
                            confidence + float(config["confidence_delta"]),
                        ),
                    ),
                    3,
                ),
                "delta_minutes_vs_current": int(round(delta_minutes)),
                "minutes_saved_vs_current": max(
                    0,
                    int(round(-delta_minutes)),
                ),
                "is_recommended": False,
            }
        )

    # AI route selection weighs three factors together instead of picking the
    # fastest ETA alone: travel time, SLA/risk exposure (late minutes weighted
    # higher), and total trip cost (converted to a minute-equivalent using the
    # modeled driver cost rate so cost and time are directly comparable).
    cost_to_minutes = 60.0 / max(1.0, settings.route_cost_driver_per_hour_usd)

    def _composite_score(route: dict[str, Any]) -> float:
        return (
            route["travel_minutes"] * 1.0
            + route["late_minutes"] * 1.5
            + route["estimated_cost_usd"] * cost_to_minutes * 0.4
        )

    for route in result:
        route["composite_score"] = round(_composite_score(route), 1)

    best = min(
        result,
        key=lambda x: (
            x["composite_score"],
            0 if x["mode"] == "current" else 1,
        ),
    )

    current = next(x for x in result if x["mode"] == "current")
    measurable_savings = current["composite_score"] - best["composite_score"]
    cost_delta = best["estimated_cost_usd"] - current["estimated_cost_usd"]

    if best["mode"] != "current" and measurable_savings >= 3:
        best["is_recommended"] = True
        recommendation_mode = best["mode"]
        recommendation_label = best["label"]
        recommendation_reason = (
            f"{best['label']} is modeled to reduce projected lateness by "
            f"{max(0, current['late_minutes'] - best['late_minutes'])} minutes with a "
            f"{'lower' if cost_delta <= 0 else 'higher'} estimated trip cost "
            f"({'-' if cost_delta <= 0 else '+'}${abs(cost_delta):,.2f} vs current), "
            f"considering cost, ETA, traffic and risk together."
        )
    else:
        current["is_recommended"] = True
        recommendation_mode = "current"
        recommendation_label = "Keep current route"
        if traffic + weather <= 5:
            recommendation_reason = (
                "Current route remains best because active traffic/weather "
                "delay is too small to justify the added detour mileage and cost."
            )
        else:
            recommendation_reason = (
                "No modeled alternative produces a measurable combined cost, ETA "
                "and risk benefit after accounting for detour mileage."
            )

    for route in result:
        route["recommended_mode"] = recommendation_mode
        route["recommended_label"] = recommendation_label
        route["recommendation_reason"] = recommendation_reason

    return result

def _dock_orchestration(db: Session, appointment: Appointment) -> dict[str, Any]:
    window_start = (appointment.estimated_arrival or appointment.scheduled_time) - timedelta(minutes=35)
    window_end = (appointment.estimated_arrival or appointment.scheduled_time) + timedelta(minutes=50)

    conflicts = db.execute(
        select(Appointment)
        .where(
            Appointment.facility_id == appointment.facility_id,
            Appointment.appointment_id != appointment.appointment_id,
            Appointment.scheduled_time >= window_start,
            Appointment.scheduled_time <= window_end,
            Appointment.status.notin_(["completed", "cancelled"]),
        )
        .order_by(Appointment.scheduled_time)
        .limit(25)
    ).scalars().all()

    same_dock = [x for x in conflicts if x.dock_id == appointment.dock_id]

    docks = db.execute(
        select(Dock)
        .where(Dock.facility_id == appointment.facility_id)
        .order_by(Dock.utilization_pct.asc())
    ).scalars().all()

    alternative = next(
        (
            d
            for d in docks
            if d.dock_id != appointment.dock_id
            and _f(d.utilization_pct) < 72
            and d.status not in {"at_risk", "inactive"}
        ),
        None,
    )

    return {
        "assigned_dock": appointment.dock_id,
        "conflict_count": len(same_dock),
        "network_convergence_count": len(conflicts),
        "conflicts": [
            {
                "appointment_id": x.appointment_id,
                "dock_id": x.dock_id,
                "scheduled_time": x.scheduled_time,
                "estimated_arrival": x.estimated_arrival,
                "status": x.status,
            }
            for x in same_dock[:8]
        ],
        "recommended_dock": alternative.dock_id if alternative else appointment.dock_id,
        "recommended_dock_utilization": round(_f(alternative.utilization_pct), 1) if alternative else None,
        "recommendation": (
            f"Move arrival to {alternative.dock_id} if the current ETA holds"
            if alternative and same_dock
            else "Current dock plan remains feasible"
        ),
    }


def _arrival_sequence(db: Session, appointment: Appointment) -> list[dict[str, Any]]:
    start = datetime.now(timezone.utc) - timedelta(hours=2)
    end = datetime.now(timezone.utc) + timedelta(hours=8)
    rows = db.execute(
        select(Appointment, Load, Carrier)
        .join(Load, Load.load_id == Appointment.load_id)
        .join(Carrier, Carrier.carrier_id == Load.carrier_id)
        .where(
            Appointment.facility_id == appointment.facility_id,
            Appointment.scheduled_time >= start,
            Appointment.scheduled_time <= end,
            Appointment.status.notin_(["completed", "cancelled"]),
        )
        .order_by(func.coalesce(Appointment.estimated_arrival, Appointment.scheduled_time), Load.risk_score.desc())
        .limit(30)
    ).all()

    result = []
    for rank, (a, l, c) in enumerate(rows, 1):
        result.append(
            {
                "rank": rank,
                "appointment_id": a.appointment_id,
                "load_id": a.load_id,
                "carrier": c.carrier_name,
                "eta": a.estimated_arrival or a.scheduled_time,
                "dock_id": a.dock_id,
                "risk_level": l.risk_level,
                "risk_score": round(_f(l.risk_score), 1),
                "selected": a.appointment_id == appointment.appointment_id,
            }
        )
    return result[:12]


def build_intelligence(db: Session, load_id: str) -> dict[str, Any]:
    load, appointment, carrier, facility = _load_context(db, load_id)
    points = _telemetry(db, load_id)
    latest = points[-1] if points else None
    facility_lat, facility_lon = _facility_point(db, appointment.facility_id)
    now = datetime.now(timezone.utc)

    total_distance = max(1.0, _f(load.distance_miles, 1.0))
    remaining = _f(latest.distance_remaining_miles, total_distance) if latest else total_distance
    progress = max(0.0, min(1.0, 1 - remaining / total_distance))
    geofence_distance = (
        _haversine(_f(latest.latitude), _f(latest.longitude), facility_lat, facility_lon)
        if latest
        else remaining
    )
    inside_geofence = geofence_distance <= GEOFENCE_RADIUS_MILES
    confidence = _eta_confidence(points, latest)

    # One canonical ETA for the entire CT:
    # Appointment.estimated_arrival is maintained by the existing live engine
    # and is already consumed by /live-loads and Turn Time appointment logic.
    # Every LogiRoute calculation is anchored to this exact value.
    current_eta = (
        appointment.estimated_arrival
        or (_eta_for_point(latest) if latest else appointment.scheduled_time)
    )

    eta_history = []
    sample_points = points[-96:]
    step = max(1, len(sample_points) // 12)

    sampled = list(sample_points[::step])
    if latest and (not sampled or sampled[-1].recorded_at != latest.recorded_at):
        sampled.append(latest)

    # Telemetry can describe the *shape* of ETA drift, but the latest point
    # must reconcile with the canonical appointment ETA. Offset the inferred
    # series by the latest forecast difference instead of publishing a second
    # competing ETA.
    anchor_offset = timedelta(0)
    if latest:
        latest_inferred = _eta_for_point(latest)
        anchor_offset = current_eta - latest_inferred

    for p in sampled:
        anchored_eta = _eta_for_point(p) + anchor_offset
        if latest and p.recorded_at == latest.recorded_at:
            anchored_eta = current_eta

        eta_history.append(
            {
                "recorded_at": p.recorded_at,
                "eta": anchored_eta,
                "traffic_delay_minutes": int(p.traffic_delay_minutes or 0),
                "weather_delay_minutes": int(p.weather_delay_minutes or 0),
                "distance_remaining_miles": round(
                    _f(p.distance_remaining_miles),
                    1,
                ),
            }
        )

    first_eta = (
        eta_history[0]["eta"]
        if eta_history
        else current_eta
    )
    eta_drift = int(
        round(
            (current_eta - first_eta).total_seconds()
            / 60
        )
    )

    dwell = _dwell(points)
    deviation = _route_deviation(points)
    speed_anomaly = bool(latest and (_f(latest.speed_mph) < 12 or _f(latest.speed_mph) > 72) and not inside_geofence)

    latest_snapshot = db.execute(
        select(LogiRouteCostSnapshot)
        .where(LogiRouteCostSnapshot.load_id == load_id)
        .order_by(LogiRouteCostSnapshot.last_recalculated_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    interval = max(1, int(settings.route_update_interval_minutes))
    cycle_due = (
        latest_snapshot is None
        or latest_snapshot.last_recalculated_at is None
        or (now - latest_snapshot.last_recalculated_at) >= timedelta(minutes=interval)
    )

    cycle = _run_route_update_cycle(db, load, appointment, latest, deviation, dwell) if cycle_due else {
        "cost_snapshot": latest_snapshot,
        "deviation_event": db.execute(
            select(LogiRouteDeviationEvent)
            .where(LogiRouteDeviationEvent.load_id == load_id)
            .order_by(LogiRouteDeviationEvent.detected_at.desc())
            .limit(1)
        ).scalar_one_or_none(),
        "pending_approval": db.execute(
            select(LogiRouteApprovalWorkflow)
            .where(
                LogiRouteApprovalWorkflow.load_id == load_id,
                LogiRouteApprovalWorkflow.status == "pending",
            )
            .order_by(LogiRouteApprovalWorkflow.requested_at.desc())
            .limit(1)
        ).scalar_one_or_none(),
        "approval_required": False,
        "recent_approval": db.execute(
            select(LogiRouteApprovalWorkflow)
            .where(
                LogiRouteApprovalWorkflow.load_id == load_id,
                LogiRouteApprovalWorkflow.requested_at >= now - timedelta(minutes=max(1, int(settings.route_approval_cooldown_minutes))),
            )
            .order_by(LogiRouteApprovalWorkflow.requested_at.desc())
            .limit(1)
        ).scalar_one_or_none(),
        "recent_audit": db.execute(
            select(LogiRouteAuditEvent)
            .where(LogiRouteAuditEvent.load_id == load_id)
            .order_by(LogiRouteAuditEvent.created_at.desc())
            .limit(8)
        ).scalars().all(),
    }

    snapshot = cycle["cost_snapshot"]
    latest_deviation = cycle["deviation_event"]
    approval = cycle["pending_approval"]
    recent_approval = cycle.get("recent_approval")

    breadcrumb = [
        {
            "latitude": _f(p.latitude),
            "longitude": _f(p.longitude),
            "recorded_at": p.recorded_at,
            "speed_mph": round(_f(p.speed_mph), 1),
            "route_status": p.route_status,
        }
        for p in points[-120:]
    ]

    dock = _dock_orchestration(db, appointment)
    sequence = _arrival_sequence(db, appointment)
    alternatives = _alternatives(latest, appointment, confidence, current_eta)
    hos = _hos(load, now)

    alerts = []
    if deviation["detected"]:
        alerts.append({"type": "off_route", "severity": "high", "title": "Possible route deviation detected", "detail": deviation["reason"]})
    if dwell["active"]:
        alerts.append({"type": "dwell", "severity": dwell["severity"], "title": "Unexpected stop / dwell detected", "detail": f"Vehicle has been nearly stationary for {dwell['minutes']} minutes"})
    if speed_anomaly:
        alerts.append({"type": "speed", "severity": "medium", "title": "Speed anomaly", "detail": f"Current modeled speed is {_f(latest.speed_mph):.1f} mph"})
    if hos["risk"] in {"critical", "high"}:
        alerts.append({"type": "hos", "severity": hos["risk"], "title": "Hours-of-Service risk", "detail": f"{hos['drive_minutes_remaining']} modeled driving minutes remain"})
    if latest_deviation and latest_deviation.status in {"open", "pending_review", "reason_submitted"}:
        alerts.append(
            {
                "type": "deviation_review",
                "severity": "high" if latest_deviation.classification == "unauthorized_unexplained_route_deviation" else "medium",
                "title": "Route deviation requires review",
                "detail": latest_deviation.classification.replace("_", " "),
            }
        )

    return {
        "load_id": load.load_id,
        "appointment_id": appointment.appointment_id,
        "facility_id": appointment.facility_id,
        "facility_name": facility.facility_name,
        "carrier": carrier.carrier_name,
        "origin": f"{load.origin_name or ''}, {load.origin_city or ''}, {load.origin_state or ''}".strip(", "),
        "destination": f"{load.destination_name or ''}, {load.destination_city or ''}, {load.destination_state or ''}".strip(", "),
        "route_progress_pct": round(progress * 100, 1),
        "total_distance_miles": round(total_distance, 1),
        "distance_remaining_miles": round(remaining, 1),
        "drive_time_remaining_minutes": (
            round(remaining / max(18, _f(latest.speed_mph, 45)) * 60) if latest else None
        ),
        "live_eta": current_eta,
        "scheduled_time": appointment.scheduled_time,
        "canonical_late_minutes": max(
            0,
            int(
                round(
                    (current_eta - appointment.scheduled_time).total_seconds()
                    / 60
                )
            ),
        ),
        "eta_source": "appointment.estimated_arrival",
        "eta_drift_minutes": eta_drift,
        "eta_confidence": confidence,
        "geofence": {
            "radius_miles": GEOFENCE_RADIUS_MILES,
            "distance_to_facility_miles": round(geofence_distance, 2),
            "inside": inside_geofence,
            "automatic_arrival_eligible": inside_geofence and appointment.actual_arrival is None,
            "facility_latitude": facility_lat,
            "facility_longitude": facility_lon,
        },
        "dwell": dwell,
        "route_deviation": deviation,
        "speed_anomaly": speed_anomaly,
        "hos": hos,
        "breadcrumb": breadcrumb,
        "eta_history": eta_history,
        "events": _events(points, facility_lat, facility_lon),
        "alerts": alerts,
        "route_update_policy": {
            "interval_minutes": interval,
            "last_evaluated_at": snapshot.last_recalculated_at if snapshot else None,
            "next_evaluation_at": (
                (snapshot.last_recalculated_at + timedelta(minutes=interval)) if snapshot and snapshot.last_recalculated_at else None
            ),
            "cycle_due_now": cycle_due,
            "material_impact_threshold_usd": float(settings.route_cost_material_impact_usd),
            "material_impact_threshold_pct": float(settings.route_approval_material_variance_pct),
            "approval_cooldown_minutes": int(settings.route_approval_cooldown_minutes),
            "deviation_threshold_miles": float(settings.route_deviation_min_progress_regression_miles),
            "deviation_noise_tolerance_miles": float(settings.route_deviation_noise_tolerance_miles),
            "deviation_min_consecutive_increases": int(settings.route_deviation_min_consecutive_increases),
            "legitimate_traffic_delay_minutes": int(settings.route_legitimate_traffic_delay_minutes),
            "legitimate_weather_delay_minutes": int(settings.route_legitimate_weather_delay_minutes),
        },
        "cost_intelligence": {
            "planned_cost_usd": round(_f(snapshot.planned_cost_usd), 2) if snapshot else 0.0,
            "current_estimated_cost_usd": round(_f(snapshot.estimated_cost_usd), 2) if snapshot else 0.0,
            "actual_cost_usd": round(_f(snapshot.actual_cost_usd), 2) if snapshot and snapshot.actual_cost_usd is not None else None,
            "cost_variance_usd": round(_f(snapshot.cost_variance_usd), 2) if snapshot else 0.0,
            "cost_variance_pct": round(_f(snapshot.cost_variance_pct), 2) if snapshot else 0.0,
            "planned_distance_miles": round(_f(snapshot.planned_distance_miles), 2) if snapshot else round(total_distance, 2),
            "current_estimated_distance_miles": round(_f(snapshot.current_estimated_distance_miles), 2) if snapshot else round(remaining, 2),
            "components": {
                "fuel_usd": round(_f(snapshot.fuel_cost_usd), 2) if snapshot else 0.0,
                "toll_usd": round(_f(snapshot.toll_cost_usd), 2) if snapshot else 0.0,
                "driver_usd": round(_f(snapshot.driver_cost_usd), 2) if snapshot else 0.0,
                "maintenance_usd": round(_f(snapshot.maintenance_cost_usd), 2) if snapshot else 0.0,
                "detention_usd": round(_f(snapshot.detention_cost_usd), 2) if snapshot else 0.0,
                "load_factor_usd": round(_f(snapshot.load_factor_cost_usd), 2) if snapshot else 0.0,
            },
        },
        "deviation_management": {
            "event_id": latest_deviation.event_id if latest_deviation else None,
            "status": latest_deviation.status if latest_deviation else "none",
            "classification": latest_deviation.classification if latest_deviation else "none",
            "deviation_miles": round(_f(latest_deviation.deviation_miles), 2) if latest_deviation else 0.0,
            "additional_minutes": int(latest_deviation.additional_minutes) if latest_deviation else 0,
            "additional_cost_usd": round(_f(latest_deviation.additional_cost_usd), 2) if latest_deviation else 0.0,
            "probable_reason": latest_deviation.probable_reason if latest_deviation else None,
            "reason_code": latest_deviation.reason_code if latest_deviation else None,
            "reason_note": latest_deviation.reason_note if latest_deviation else None,
            "reason_reported_by": latest_deviation.reason_reported_by if latest_deviation else None,
            "reason_reported_at": latest_deviation.reason_reported_at if latest_deviation else None,
            "reason_required": bool(latest_deviation and latest_deviation.status in {"open", "pending_review"}),
        },
        "approval_workflow": {
            "approval_id": approval.approval_id if approval else None,
            "required": bool(cycle.get("approval_required") or (approval and approval.required)),
            "status": (
                approval.status
                if approval
                else "cooldown_active"
                if recent_approval and cycle.get("approval_required")
                else "not_required"
            ),
            "reason": approval.reason if approval else None,
            "requested_cost_impact_usd": round(_f(approval.requested_cost_impact_usd), 2) if approval else 0.0,
            "requested_at": approval.requested_at if approval else None,
            "decided_by": approval.decided_by if approval else None,
            "decided_at": approval.decided_at if approval else None,
        },
        "audit_trail": [
            {
                "audit_id": event.audit_id,
                "event_type": event.event_type,
                "created_at": event.created_at,
                "detail": event.detail,
            }
            for event in cycle["recent_audit"]
        ],
        "alternative_routes": alternatives,
        "route_recommendation": {
            "mode": next(
                (
                    route["recommended_mode"]
                    for route in alternatives
                ),
                "current",
            ),
            "label": next(
                (
                    route["recommended_label"]
                    for route in alternatives
                ),
                "Keep current route",
            ),
            "reason": next(
                (
                    route["recommendation_reason"]
                    for route in alternatives
                ),
                "Current route remains the operational baseline.",
            ),
        },
        "dock_orchestration": dock,
        "arrival_sequence": sequence,
        "root_cause": load.root_cause,
        "risk_level": load.risk_level,
        "risk_score": round(_f(load.risk_score), 1),
        "financial_exposure": round(_f(load.financial_exposure), 2),
        "last_ping": latest.recorded_at if latest else None,
    }


@router.get("/intelligence/{load_id}")
def load_intelligence(load_id: str, db: Session = Depends(get_db)):
    return build_intelligence(db, load_id)


@router.post("/route-what-if")
def route_what_if(payload: RouteWhatIfRequest, db: Session = Depends(get_db)):
    intelligence = build_intelligence(db, payload.load_id)
    alternative = next(
        (x for x in intelligence["alternative_routes"] if x["mode"] == payload.route_mode),
        None,
    )
    if not alternative:
        raise HTTPException(400, "Unknown route mode")

    current = next(
        (
            x
            for x in intelligence["alternative_routes"]
            if x["mode"] == "current"
        ),
        alternative,
    )

    raw_delta = int(
        alternative["travel_minutes"]
        - current["travel_minutes"]
    )
    saved = max(0, -raw_delta)
    late_reduction = max(
        0,
        int(
            current["late_minutes"]
            - alternative["late_minutes"]
        ),
    )

    # Avoided cost is the direct difference between the modeled full trip
    # cost of the current route and the alternative (fuel, tolls, driver
    # time, truck operating cost, and route/disruption cost factor).
    cost_delta = round(alternative["estimated_cost_usd"] - current["estimated_cost_usd"], 2)
    cost_avoided = round(max(0.0, -cost_delta), 2)

    recommended_mode = intelligence[
        "route_recommendation"
    ]["mode"]

    if payload.route_mode == recommended_mode:
        verdict = (
            "recommended"
            if recommended_mode != "current"
            else "keep_current"
        )
    elif raw_delta > 0:
        verdict = "worse_than_current"
    elif raw_delta == 0:
        verdict = "no_material_change"
    else:
        verdict = "improves_but_not_best"

    return {
        **alternative,
        "load_id": payload.load_id,
        "delta_minutes_vs_current": raw_delta,
        "minutes_saved_vs_current": saved,
        "late_minutes_reduced": late_reduction,
        "cost_delta_vs_current_usd": cost_delta,
        "estimated_cost_avoided": cost_avoided,
        "verdict": verdict,
        "recommended_mode": recommended_mode,
        "recommended_label": intelligence[
            "route_recommendation"
        ]["label"],
        "recommendation_reason": intelligence[
            "route_recommendation"
        ]["reason"],
        "modeled": True,
        "note": (
            "Decision-support scenario only. Connect a production routing "
            "provider to execute road-level rerouting."
        ),
    }


@router.get("/network-intelligence")
def network_intelligence(facility_id: str = "FAC001", db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    load_ids = select(Appointment.load_id).where(Appointment.facility_id == facility_id)

    lane_rows = db.execute(
        select(
            Load.origin_city,
            Load.origin_state,
            func.count(Load.load_id),
            func.avg(Load.risk_score),
            func.avg(Load.distance_miles),
        )
        .where(Load.load_id.in_(load_ids))
        .group_by(Load.origin_city, Load.origin_state)
        .order_by(func.count(Load.load_id).desc())
        .limit(12)
    ).all()

    completed = db.execute(
        select(Appointment)
        .where(
            Appointment.facility_id == facility_id,
            Appointment.actual_arrival.is_not(None),
            Appointment.estimated_arrival.is_not(None),
            Appointment.scheduled_time >= now - timedelta(days=90),
        )
        .limit(5000)
    ).scalars().all()
    errors = [
        abs((a.actual_arrival - a.estimated_arrival).total_seconds()) / 60
        for a in completed
        if a.actual_arrival and a.estimated_arrival
    ]

    recent_latest_ids = (
        select(func.max(RouteTelemetry.telemetry_id).label("id"))
        .where(RouteTelemetry.load_id.in_(load_ids))
        .group_by(RouteTelemetry.load_id)
        .subquery()
    )
    telemetry_rows = db.execute(
        select(RouteTelemetry).where(RouteTelemetry.telemetry_id.in_(select(recent_latest_ids.c.id)))
    ).scalars().all()

    geofence_count = 0
    dwell_count = 0
    facility_lat, facility_lon = _facility_point(db, facility_id)
    for p in telemetry_rows:
        if _haversine(_f(p.latitude), _f(p.longitude), facility_lat, facility_lon) <= GEOFENCE_RADIUS_MILES:
            geofence_count += 1
        if _f(p.speed_mph) <= 4:
            dwell_count += 1

    return {
        "facility_id": facility_id,
        "tracked_loads": len(telemetry_rows),
        "inside_geofence": geofence_count,
        "low_speed_or_stopped": dwell_count,
        "eta_accuracy": {
            "sample_size": len(errors),
            "mae_minutes": round(mean(errors), 1) if errors else None,
            "within_10_minutes_pct": round(sum(1 for e in errors if e <= 10) * 100 / len(errors), 1) if errors else None,
            "label": "90-day forecast error proxy",
        },
        "lanes": [
            {
                "origin": f"{city}, {state}",
                "loads": int(count),
                "average_risk_score": round(_f(avg_risk), 1),
                "average_distance_miles": round(_f(avg_distance), 1),
            }
            for city, state, count, avg_risk, avg_distance in lane_rows
        ],
    }


@router.post("/deviations/{event_id}/reason")
def submit_deviation_reason(
    event_id: int,
    payload: DeviationReasonRequest,
    db: Session = Depends(get_db),
):
    if payload.reason_code not in DEVIATION_REASON_CODES:
        raise HTTPException(422, "Unsupported reason_code")

    event = db.get(LogiRouteDeviationEvent, event_id)
    if not event:
        raise HTTPException(404, "Deviation event not found")

    event.reason_code = payload.reason_code
    event.reason_note = payload.reason_note
    event.reason_reported_by = payload.reported_by
    event.reason_reported_at = datetime.now(timezone.utc)
    event.status = "reason_submitted"
    event.classification = "legitimate_reason_provided"

    _audit(
        db,
        event.load_id,
        event.appointment_id,
        "DEVIATION_REASON_SUBMITTED",
        {
            "event_id": event.event_id,
            "reason_code": payload.reason_code,
            "reported_by": payload.reported_by,
        },
    )
    db.commit()
    return {
        "event_id": event.event_id,
        "status": event.status,
        "classification": event.classification,
        "reason_code": event.reason_code,
    }


@router.patch("/approvals/{approval_id}")
def decide_route_approval(
    approval_id: int,
    payload: ApprovalDecisionRequest,
    db: Session = Depends(get_db),
):
    decision = payload.decision.lower()
    if decision not in {"approved", "rejected", "needs_info"}:
        raise HTTPException(422, "Decision must be approved, rejected, or needs_info")

    approval = db.get(LogiRouteApprovalWorkflow, approval_id)
    if not approval:
        raise HTTPException(404, "Approval workflow not found")

    approval.status = decision
    approval.decided_by = payload.decided_by
    approval.decided_at = datetime.now(timezone.utc)
    approval.decision_note = payload.decision_note

    if approval.deviation_event_id:
        event = db.get(LogiRouteDeviationEvent, approval.deviation_event_id)
        if event:
            event.status = "approved" if decision == "approved" else "pending_review" if decision == "needs_info" else "rejected"
            event.approved_by = payload.decided_by if decision == "approved" else None
            event.approved_at = datetime.now(timezone.utc) if decision == "approved" else None

    _audit(
        db,
        approval.load_id,
        approval.appointment_id,
        "APPROVAL_DECIDED",
        {
            "approval_id": approval.approval_id,
            "decision": decision,
            "decided_by": payload.decided_by,
            "decision_note": payload.decision_note,
        },
    )
    db.commit()
    return {
        "approval_id": approval.approval_id,
        "status": approval.status,
        "decided_by": approval.decided_by,
        "decided_at": approval.decided_at,
    }


@router.get("/audit/{load_id}")
def load_audit_trail(load_id: str, limit: int = 50, db: Session = Depends(get_db)):
    rows = db.execute(
        select(LogiRouteAuditEvent)
        .where(LogiRouteAuditEvent.load_id == load_id)
        .order_by(LogiRouteAuditEvent.created_at.desc())
        .limit(max(1, min(limit, 250)))
    ).scalars().all()
    return [
        {
            "audit_id": row.audit_id,
            "load_id": row.load_id,
            "appointment_id": row.appointment_id,
            "event_type": row.event_type,
            "detail": row.detail,
            "created_at": row.created_at,
        }
        for row in rows
    ]


@router.post("/copilot")
def logiroute_copilot(payload: LogiRouteCopilotRequest, db: Session = Depends(get_db)):
    intel = build_intelligence(db, payload.load_id)
    q = payload.question.lower()

    if "why" in q and ("late" in q or "risk" in q):
        answer = (
            f"{payload.load_id} is {intel['risk_level'].lower()} risk. "
            f"The dominant signal is {intel['root_cause'] or 'route variability'}. "
            f"ETA drift is {intel['eta_drift_minutes']} minutes, "
            f"with {intel['distance_remaining_miles']} miles remaining and "
            f"{intel['eta_confidence'] * 100:.0f}% modeled ETA confidence."
        )
    elif "dock" in q or "conflict" in q:
        dock = intel["dock_orchestration"]
        answer = (
            f"The current dock is {dock['assigned_dock']} with {dock['conflict_count']} direct conflict(s). "
            f"{dock['recommendation']}."
        )
    elif "reroute" in q or "route" in q:
        recommendation = intel["route_recommendation"]
        recommended = next(
            (
                route
                for route in intel["alternative_routes"]
                if route["mode"] == recommendation["mode"]
            ),
            None,
        )
        if recommended:
            answer = (
                f"Recommendation: {recommendation['label']}. "
                f"{recommendation['reason']} "
                f"The canonical live ETA is "
                f"{intel['live_eta'].strftime('%-I:%M %p')}; "
                f"the recommended scenario ETA is "
                f"{recommended['eta'].strftime('%-I:%M %p')}. "
                "Route alternatives are decision-support models; a production "
                "routing provider is required to execute a road-level reroute."
            )
        else:
            answer = "No route alternatives are currently available."
    elif "hos" in q or "driver" in q or "hours" in q:
        hos = intel["hos"]
        answer = (
            f"Modeled Hours-of-Service status is {hos['risk']}. "
            f"{hos['drive_minutes_remaining']} driving minutes remain in the modeled 11-hour window."
        )
    else:
        answer = (
            f"{payload.load_id} is {intel['route_progress_pct']}% through its route, "
            f"{intel['distance_remaining_miles']} miles from the facility. "
            f"Current ETA confidence is {intel['eta_confidence'] * 100:.0f}%. "
            f"Dock conflicts: {intel['dock_orchestration']['conflict_count']}; "
            f"route alerts: {len(intel['alerts'])}."
        )

    return {
        "answer": answer,
        "load_id": payload.load_id,
        "generated_at": datetime.now(timezone.utc),
        "suggested_questions": [
            "Why is this truck at risk?",
            "What dock conflicts will this ETA create?",
            "Should we reroute this truck?",
            "Is the driver approaching an HOS limit?",
        ],
    }
