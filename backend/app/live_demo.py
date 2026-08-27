from __future__ import annotations

import asyncio
import math
import random
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from .database import SessionLocal
from .models import Alert, Appointment, Dock, Facility, Load, Recommendation, RouteTelemetry

TICK_SECONDS = 15

# Synthetic coordinates for the seeded distribution-center network.
# They are used only to make the demo telemetry move consistently toward
# the selected appointment destination.
FACILITY_COORDS: dict[str, tuple[float, float]] = {
    "FAC001": (33.7490, -84.3880),   # Atlanta
    "FAC002": (32.7767, -96.7970),   # Dallas
    "FAC003": (41.8781, -87.6298),   # Chicago
    "FAC004": (40.7357, -74.1724),   # Newark / New Jersey
    "FAC005": (34.0522, -118.2437),  # Los Angeles
    "FAC006": (25.7617, -80.1918),   # Miami
    "FAC007": (47.6062, -122.3321),  # Seattle
    "FAC008": (33.4484, -112.0740),  # Phoenix
    "FAC009": (39.7392, -104.9903),  # Denver
    "FAC010": (29.7604, -95.3698),   # Houston
}


def _risk(delay: int, traffic: int, weather: int) -> tuple[float, str, str]:
    score = max(5, min(99, 18 + delay * 1.35 + traffic * 0.85 + weather * 1.1))
    level = "Critical" if score >= 85 else "High" if score >= 70 else "Medium" if score >= 45 else "Low"
    cause = (
        "Weather slowdown"
        if weather >= 8
        else "Severe traffic incident"
        if traffic >= 20
        else "Late origin departure"
        if delay >= 15
        else "On schedule"
    )
    return round(score, 1), level, cause


def _move_toward(lat: float, lon: float, target_lat: float, target_lon: float, miles: float) -> tuple[float, float]:
    """Move a synthetic point toward the facility by approximately `miles`."""
    dlat = target_lat - lat
    dlon = target_lon - lon
    span = math.hypot(dlat, dlon)
    if span <= 1e-9:
        return target_lat, target_lon
    # ~69 statute miles per degree of latitude. This is sufficient for demo motion.
    degree_step = max(0.0, miles) / 69.0
    fraction = min(1.0, degree_step / span)
    return lat + dlat * fraction, lon + dlon * fraction


def _remaining_sla_minutes(appt: Appointment, now: datetime) -> int:
    if (appt.status or "").lower() == "completed":
        return 0
    deadline = appt.scheduled_time + timedelta(minutes=appt.sla_minutes or 0)
    remaining = math.ceil((deadline - now).total_seconds() / 60)
    return max(0, min(appt.sla_minutes or 0, remaining))


def tick_live_state() -> None:
    now = datetime.now(timezone.utc)
    rng = random.Random(int(now.timestamp()) // TICK_SECONDS)

    with SessionLocal() as db:
        facilities = {f.facility_id: f for f in db.execute(select(Facility)).scalars().all()}
        rows = db.execute(
            select(Appointment, Load)
            .join(Load, Appointment.load_id == Load.load_id)
            .where(Appointment.scheduled_time.between(now - timedelta(hours=4), now + timedelta(hours=12)))
            .order_by(Appointment.scheduled_time)
            .limit(2000)
        ).all()

        appointment_ids = [a.appointment_id for a, _ in rows]
        recommendation_map: dict[str, list[Recommendation]] = {}
        if appointment_ids:
            recs = db.execute(
                select(Recommendation).where(Recommendation.appointment_id.in_(appointment_ids))
            ).scalars().all()
            for rec in recs:
                recommendation_map.setdefault(rec.appointment_id, []).append(rec)

        for appt, load in rows:
            latest = db.execute(
                select(RouteTelemetry)
                .where(RouteTelemetry.load_id == appt.load_id)
                .order_by(RouteTelemetry.recorded_at.desc())
                .limit(1)
            ).scalar_one_or_none()

            facility = facilities.get(appt.facility_id)
            target_lat, target_lon = FACILITY_COORDS.get(appt.facility_id, (33.7490, -84.3880))

            previous_lat = float(latest.latitude) if latest and latest.latitude is not None else target_lat + rng.uniform(-1.0, 1.0)
            previous_lon = float(latest.longitude) if latest and latest.longitude is not None else target_lon + rng.uniform(-1.0, 1.0)
            previous_distance = float(latest.distance_remaining_miles) if latest and latest.distance_remaining_miles is not None else max(3.0, float(load.distance_miles or 80) * 0.15)
            previous_speed = float(latest.speed_mph) if latest and latest.speed_mph is not None else rng.uniform(38, 64)
            previous_heading = int(latest.heading_degrees) if latest and latest.heading_degrees is not None else 30
            traffic = int(latest.traffic_delay_minutes) if latest and latest.traffic_delay_minutes is not None else 0
            weather = int(latest.weather_delay_minutes) if latest and latest.weather_delay_minutes is not None else 0

            traffic = max(0, min(45, traffic + rng.choice([-2, -1, 0, 0, 0, 1, 2])))
            weather = max(0, min(30, weather + rng.choice([-1, 0, 0, 0, 1])))

            arrived = appt.actual_arrival is not None
            completed = (appt.status or "").lower() == "completed"

            if completed:
                speed = 0.0
                distance = 0.0
                latitude, longitude = target_lat, target_lon
                eta = appt.actual_arrival or appt.estimated_arrival or appt.scheduled_time
                route_status = "arrived"
            elif arrived:
                speed = max(0.0, min(8.0, previous_speed + rng.uniform(-2.0, 2.0)))
                distance = 0.0
                latitude, longitude = target_lat, target_lon
                eta = appt.actual_arrival or now
                route_status = "arrived"
            else:
                speed = max(12.0, min(68.0, previous_speed + rng.uniform(-4.0, 4.0)))
                miles_moved = speed * (TICK_SECONDS / 3600.0)
                distance = max(0.0, previous_distance - miles_moved)
                latitude, longitude = _move_toward(previous_lat, previous_lon, target_lat, target_lon, miles_moved)

                # ETA is derived from *current* location/distance and current effective speed,
                # then adjusted by live traffic/weather conditions.
                effective_speed = max(12.0, speed * (1.0 - min(0.55, traffic / 100.0)))
                travel_minutes = (distance / effective_speed) * 60.0
                eta = now + timedelta(minutes=travel_minutes + traffic + weather)
                appt.estimated_arrival = eta
                load.estimated_arrival = eta

                if distance <= 0.35:
                    appt.actual_arrival = now
                    appt.estimated_arrival = now
                    load.estimated_arrival = now
                    appt.status = "arrived"
                    load.status = "at_facility"
                    distance = 0.0
                    latitude, longitude = target_lat, target_lon
                    eta = now
                    route_status = "arrived"
                else:
                    appt.status = "expected_late" if eta > appt.scheduled_time else "en_route"
                    load.status = "in_transit"
                    delay_now = max(0, int((eta - appt.scheduled_time).total_seconds() / 60))
                    provisional_score, provisional_level, _ = _risk(delay_now, traffic, weather)
                    route_status = (
                        "arriving" if distance <= 3
                        else "major_disruption" if provisional_level == "Critical"
                        else "delayed" if provisional_level == "High"
                        else "weather_watch" if weather >= 8
                        else "on_route"
                    )

            # Warehouse lifecycle continues after arrival.
            if appt.actual_arrival and not appt.service_start and appt.actual_arrival + timedelta(minutes=8) <= now:
                appt.service_start = appt.actual_arrival + timedelta(minutes=8)
                appt.status = "in_progress"
                load.status = "at_facility"
            if appt.service_start and not appt.service_end and appt.service_start + timedelta(minutes=appt.predicted_duration_minutes or 30) <= now:
                appt.service_end = appt.service_start + timedelta(minutes=appt.predicted_duration_minutes or 30)
                appt.departed_at = appt.service_end + timedelta(minutes=8)
                appt.status = "completed"
                load.status = "completed"
                route_status = "arrived"

            arrival_reference = appt.actual_arrival or appt.estimated_arrival or appt.scheduled_time
            delay = max(0, int((arrival_reference - appt.scheduled_time).total_seconds() / 60))
            score, level, cause = _risk(delay, traffic, weather)
            load.risk_score = score
            load.risk_level = level
            load.root_cause = cause

            predicted_duration = appt.predicted_duration_minutes or 30
            remaining_sla = _remaining_sla_minutes(appt, now)
            overrun_minutes = max(0, predicted_duration - remaining_sla)
            detention_rate = float(appt.detention_cost_per_hour or 0)
            load.financial_exposure = round((overrun_minutes / 60.0) * detention_rate * (1 + score / 100.0), 2)

            heading = (previous_heading + rng.randint(-4, 4)) % 360
            destination_label = f"{facility.city}, {facility.state}" if facility else "distribution center"
            current_location = "At facility" if distance <= 0.35 else f"{distance:.1f} mi from {destination_label}"
            next_waypoint = "Distribution center gate" if distance <= 5 else f"{destination_label} inbound corridor"

            # Keep one latest telemetry record per active load in this demo. This lets the
            # coordinates truly update behind the scenes without growing millions of rows/day.
            telemetry = latest or RouteTelemetry(load_id=appt.load_id)
            telemetry.latitude = round(latitude, 6)
            telemetry.longitude = round(longitude, 6)
            telemetry.speed_mph = round(speed, 1)
            telemetry.heading_degrees = heading
            telemetry.distance_remaining_miles = round(distance, 2)
            telemetry.traffic_delay_minutes = traffic
            telemetry.weather_delay_minutes = weather
            telemetry.route_status = route_status
            telemetry.current_location = current_location
            telemetry.next_waypoint = next_waypoint
            telemetry.recorded_at = now
            if latest is None:
                db.add(telemetry)

            # Recommendations continuously respond to the latest risk/exposure.
            for rec in recommendation_map.get(appt.appointment_id, []):
                rec.delay_recovered_minutes = max(5, min(60, int(delay * 0.55) + 8))
                rec.cost_avoided = round(max(250.0, float(load.financial_exposure or 0) * 0.72 + rec.delay_recovered_minutes * 18), 2)
                rec.confidence = round(max(70.0, min(98.0, 78.0 + score * 0.18 - traffic * 0.05)), 1)

            if level in {"Critical", "High"} and rng.random() < 0.02:
                recent = db.execute(
                    select(Alert)
                    .where(Alert.appointment_id == appt.appointment_id, Alert.created_at >= now - timedelta(hours=1))
                    .limit(1)
                ).scalar_one_or_none()
                if not recent:
                    db.add(Alert(
                        alert_id=f"ALT-AUTO-{int(now.timestamp())}-{appt.appointment_id[-6:]}",
                        appointment_id=appt.appointment_id,
                        severity=level.lower(),
                        title="Live ETA risk changed",
                        message=f"Truck is {distance:.1f} mi from destination. ETA/risk recalculated from current telemetry; root cause: {cause}.",
                        acknowledged=False,
                        created_at=now,
                    ))

        # Dock pulse is live at every facility.
        for dock in db.execute(select(Dock)).scalars().all():
            current_utilization = float(dock.utilization_pct or 40)
            new_utilization = max(5.0, min(98.0, current_utilization + rng.uniform(-2.2, 2.2)))
            dock.utilization_pct = round(new_utilization, 1)
            dock.status = "at_risk" if new_utilization >= 90 else "ready" if new_utilization <= 35 else "loading"

        db.commit()


async def live_demo_loop() -> None:
    # Run immediately at startup so the first page load already sees fresh data.
    while True:
        try:
            await asyncio.to_thread(tick_live_state)
        except Exception as exc:
            print(f"[live-demo] tick failed: {exc}")
        await asyncio.sleep(TICK_SECONDS)
