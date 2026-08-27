from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from statistics import mean, pstdev
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from .database import get_db
from .models import Appointment, Carrier, Dock, Facility, Load, RouteTelemetry


router = APIRouter(prefix="/api/v1/logiroute", tags=["LogiRoute AI"])

GEOFENCE_RADIUS_MILES = 1.5
HOS_DRIVE_LIMIT_MINUTES = 11 * 60


class RouteWhatIfRequest(BaseModel):
    load_id: str
    route_mode: str = "traffic_optimized"


class LogiRouteCopilotRequest(BaseModel):
    load_id: str
    question: str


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
    increase = distances[-1] - min(distances[:-1])
    detected = increase >= 2.5
    return {
        "detected": detected,
        "miles_away_from_progress": round(max(0.0, increase), 1),
        "reason": "Distance to facility increased across consecutive GPS updates" if detected else "Vehicle remains on the expected inbound progression",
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

    for config in modes:
        if config["mode"] == "current":
            delta_minutes = 0.0
            modeled_distance = distance
            travel_minutes = current_minutes
            eta = canonical_eta
        else:
            extra_distance = max(
                0.0,
                distance * float(config["distance_factor"]) - distance,
            )
            detour_penalty = extra_distance / speed * 60.0

            traffic_saved = traffic * float(config["traffic_reduction"])
            weather_saved = weather * float(config["weather_reduction"])
            avoidable_delay_saved = traffic_saved + weather_saved

            delta_minutes = detour_penalty - avoidable_delay_saved
            travel_minutes = max(0.0, current_minutes + delta_minutes)
            eta = reference_time + timedelta(minutes=travel_minutes)
            modeled_distance = distance * float(config["distance_factor"])

        late = max(
            0,
            int(round((eta - appointment.scheduled_time).total_seconds() / 60)),
        )

        result.append(
            {
                "mode": config["mode"],
                "label": config["label"],
                "description": config["description"],
                "distance_miles": round(modeled_distance, 1),
                "travel_minutes": int(round(travel_minutes)),
                "eta": eta,
                "late_minutes": late,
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

    # Fastest ETA wins. In a tie, preserve current route because rerouting
    # should require a measurable operational benefit.
    best = min(
        result,
        key=lambda x: (
            x["travel_minutes"],
            0 if x["mode"] == "current" else 1,
        ),
    )

    current = next(x for x in result if x["mode"] == "current")
    measurable_savings = current["travel_minutes"] - best["travel_minutes"]

    if best["mode"] != "current" and measurable_savings >= 3:
        best["is_recommended"] = True
        recommendation_mode = best["mode"]
        recommendation_label = best["label"]
        recommendation_reason = (
            f"{best['label']} is modeled to save {measurable_savings} minutes "
            f"and reduce projected lateness by "
            f"{max(0, current['late_minutes'] - best['late_minutes'])} minutes."
        )
    else:
        current["is_recommended"] = True
        recommendation_mode = "current"
        recommendation_label = "Keep current route"
        if traffic + weather <= 5:
            recommendation_reason = (
                "Current route remains best because active traffic/weather "
                "delay is too small to justify the added detour mileage."
            )
        else:
            recommendation_reason = (
                "No modeled alternative produces at least a 3-minute net "
                "benefit after accounting for detour mileage."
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

    # Avoided cost is proportional to time/SLA recovery. A slower alternative
    # cannot claim positive savings.
    recovery_ratio = min(
        0.85,
        max(
            saved / 60.0,
            late_reduction / 45.0,
        ),
    )
    cost_avoided = round(
        intelligence["financial_exposure"]
        * recovery_ratio
        if raw_delta < 0
        else 0.0,
        2,
    )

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
