from __future__ import annotations

import hashlib
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .models import Appointment, Carrier, Dock, Load, Recommendation, RouteTelemetry

GENERATED_PREFIX = "REC-AI-"


@dataclass(frozen=True)
class CandidateAction:
    code: str
    title: str
    rationale: str
    action_type: str
    target_dock_id: str | None
    recovered_minutes: int
    cost_avoided: float
    loads_protected: int
    confidence: float


def _num(value, default: float = 0.0) -> float:
    return default if value is None else float(value)


def _minutes_late(a: Appointment) -> int:
    arrival = a.actual_arrival or a.estimated_arrival or a.scheduled_time
    return max(0, int(round((arrival - a.scheduled_time).total_seconds() / 60)))


def _stable_rec_id(appointment_id: str, action_code: str) -> str:
    digest = hashlib.sha1(f"{appointment_id}|{action_code}".encode()).hexdigest()[:16]
    return f"{GENERATED_PREFIX}{digest}"


def _cost(a: Appointment, load: Load, recovered: int) -> float:
    direct = recovered / 60.0 * max(0.0, _num(a.detention_cost_per_hour))
    exposure = max(0.0, _num(load.financial_exposure))
    protected = exposure * max(0.12, min(0.72, recovered / 45.0))
    return round(direct + min(exposure * 0.72, protected), 2)


def _confidence(risk: float, late: int, telemetry_fresh: bool, strength: float) -> float:
    value = 73 + min(13, risk * .12) + min(6, late * .08) + (3 if telemetry_fresh else 0) + strength
    return round(max(74, min(97, value)), 1)


def _candidates(
    a: Appointment,
    load: Load,
    carrier: Carrier | None,
    telemetry: RouteTelemetry | None,
    docks: list[Dock],
    downstream: list[Appointment],
    now: datetime,
) -> list[CandidateAction]:
    late = _minutes_late(a)
    risk = _num(load.risk_score)
    level = (load.risk_level or "Low").title()
    service = int(a.predicted_duration_minutes or 30)

    traffic = int(telemetry.traffic_delay_minutes or 0) if telemetry else 0
    weather = int(telemetry.weather_delay_minutes or 0) if telemetry else 0
    route_disrupted = bool(
        telemetry and telemetry.route_status in {"major_disruption", "delayed", "weather_watch"}
    )
    fresh = bool(telemetry and telemetry.recorded_at >= now - timedelta(minutes=3))

    conflicts = [x for x in downstream if a.dock_id and x.dock_id == a.dock_id]
    alternatives = [
        d for d in docks
        if d.dock_id != a.dock_id
        and d.status not in {"inactive", "at_risk"}
        and _num(d.utilization_pct) <= 72
    ]
    alternatives.sort(key=lambda d: _num(d.utilization_pct))
    alt = alternatives[0] if alternatives else None

    reliability = _num(carrier.reliability_score, 90) if carrier else 90
    carrier_name = carrier.carrier_name if carrier else "The assigned carrier"
    root = load.root_cause or "operational pressure"

    needs_action = any([
        late >= 8,
        a.status == "expected_late",
        level in {"Medium", "High", "Critical"},
        risk >= 45,
        bool(conflicts),
        route_disrupted,
        service >= 55,
    ])
    if not needs_action:
        return []

    actions: list[CandidateAction] = []

    if conflicts and alt:
        recovered = max(10, min(38, 10 + late // 3 + len(conflicts) * 5))
        actions.append(CandidateAction(
            "dock",
            f"Reassign to {alt.dock_id} on arrival",
            f"Live ETA creates {len(conflicts)} downstream same-dock conflict"
            f"{'' if len(conflicts)==1 else 's'} on {a.dock_id}. "
            f"{alt.dock_id} is currently modeled at {_num(alt.utilization_pct):.0f}% utilization.",
            "dock_reassignment",
            alt.dock_id,
            recovered,
            _cost(a, load, recovered),
            max(1, min(4, len(conflicts) + 1)),
            _confidence(risk, late, fresh, 3),
        ))

    if late >= 8 or a.status == "expected_late" or route_disrupted:
        recovered = max(8, min(34, 8 + int(late * .28) + int((traffic + weather) * .18)))
        protected = max(1, min(3, len(downstream)))
        actions.append(CandidateAction(
            "sequence",
            "Prioritize unload sequence inside the recovery window",
            f"Live arrival forecast is {late} minutes beyond schedule. "
            f"Current route signals include {traffic} minutes traffic delay and "
            f"{weather} minutes weather delay. Priority sequencing limits propagation "
            f"into the next {protected} turn{'' if protected==1 else 's'}.",
            "sequence_priority",
            a.dock_id,
            recovered,
            _cost(a, load, recovered),
            protected,
            _confidence(risk, late, fresh, 2),
        ))

    if service >= 50 or level in {"High", "Critical"} or risk >= 70:
        recovered = max(7, min(28, int(max(8, (service - 30) * .42))))
        actions.append(CandidateAction(
            "labor",
            "Pre-stage labor and material-handling equipment",
            f"Predicted service time is {service} minutes with turn risk {risk:.0f}/100. "
            "Pre-staging the receiving team and equipment can compress service-start "
            "delay and protect the SLA recovery window.",
            "labor_pre_stage",
            a.dock_id,
            recovered,
            _cost(a, load, recovered),
            max(1, min(2, len(downstream))),
            _confidence(risk, late, fresh, 1.5),
        ))

    if route_disrupted or reliability < 86 or root in {
        "Traffic congestion", "Weather slowdown", "Carrier reliability", "Late origin departure"
    }:
        recovered = max(6, min(
            22,
            int(6 + (traffic + weather) * .30 + max(0, 88 - reliability) * .25),
        ))
        actions.append(CandidateAction(
            "slot",
            "Protect a contingency arrival slot",
            f"The dominant operating signal is {root.lower()}. {carrier_name} currently "
            f"has a {reliability:.1f} reliability score. A contingency receiving window "
            "reduces the chance that further ETA movement creates another dock-plan disruption.",
            "slot_protection",
            a.dock_id,
            recovered,
            _cost(a, load, recovered),
            max(1, min(3, len(downstream))),
            _confidence(risk, late, fresh, .5),
        ))

    actions.sort(key=lambda x: (x.recovered_minutes, x.confidence), reverse=True)
    return actions[:3]


def ensure_recommendations_for_appointment(
    db: Session,
    appointment: Appointment,
    *,
    commit: bool = False,
) -> list[Recommendation]:
    # Single-appointment path used by the appointment workspace.
    load = db.get(Load, appointment.load_id)
    if not load:
        return []

    carrier = db.get(Carrier, load.carrier_id) if load.carrier_id else None
    now = datetime.now(timezone.utc)

    telemetry = (
        db.execute(
            select(RouteTelemetry)
            .where(RouteTelemetry.load_id == appointment.load_id)
            .order_by(RouteTelemetry.recorded_at.desc())
            .limit(1)
        ).scalars().first()
    )
    docks = db.execute(
        select(Dock).where(Dock.facility_id == appointment.facility_id)
    ).scalars().all()
    downstream = db.execute(
        select(Appointment)
        .where(
            Appointment.facility_id == appointment.facility_id,
            Appointment.appointment_id != appointment.appointment_id,
            Appointment.scheduled_time > appointment.scheduled_time,
            Appointment.scheduled_time <= appointment.scheduled_time + timedelta(hours=2),
            Appointment.status.notin_(["completed", "cancelled"]),
        )
        .order_by(Appointment.scheduled_time)
        .limit(12)
    ).scalars().all()

    _reconcile_one(
        db, appointment,
        _candidates(appointment, load, carrier, telemetry, docks, downstream, now),
    )
    if commit:
        db.commit()
    else:
        db.flush()

    return db.execute(
        select(Recommendation)
        .where(Recommendation.appointment_id == appointment.appointment_id)
        .order_by(Recommendation.confidence.desc())
    ).scalars().all()


def _reconcile_one(
    db: Session,
    appointment: Appointment,
    candidates: list[CandidateAction],
    existing: list[Recommendation] | None = None,
) -> None:
    if existing is None:
        existing = db.execute(
            select(Recommendation)
            .where(Recommendation.appointment_id == appointment.appointment_id)
        ).scalars().all()

    by_id = {r.recommendation_id: r for r in existing}
    desired = {
        _stable_rec_id(appointment.appointment_id, c.code)
        for c in candidates
    }

    stale = [
        r.recommendation_id for r in existing
        if r.recommendation_id.startswith(GENERATED_PREFIX)
        and r.status == "pending"
        and r.recommendation_id not in desired
    ]
    if stale:
        db.execute(delete(Recommendation).where(Recommendation.recommendation_id.in_(stale)))

    for c in candidates:
        rec_id = _stable_rec_id(appointment.appointment_id, c.code)
        current = by_id.get(rec_id)
        if current and current.status in {"accepted", "rejected"}:
            continue

        values = dict(
            title=c.title,
            rationale=c.rationale,
            action_type=c.action_type,
            target_dock_id=c.target_dock_id,
            delay_recovered_minutes=c.recovered_minutes,
            cost_avoided=Decimal(str(c.cost_avoided)),
            loads_protected=c.loads_protected,
            confidence=Decimal(str(c.confidence)),
        )
        if current:
            for field, value in values.items():
                setattr(current, field, value)
            current.status = "pending"
        else:
            db.add(Recommendation(
                recommendation_id=rec_id,
                appointment_id=appointment.appointment_id,
                status="pending",
                decided_at=None,
                **values,
            ))


def ensure_recommendations_for_facility(
    db: Session,
    facility_id: str,
    *,
    commit: bool = False,
    window_hours_back: int = 4,
    window_hours_forward: int = 24,
    max_appointments: int = 180,
) -> int:
    """
    Batched facility reconciliation.

    Fixed query count instead of N+1:
      1 active appointment/load query
      1 carrier query
      1 latest-telemetry query
      1 dock query
      1 downstream-window query
      1 existing-recommendation query
      + batched INSERT/UPDATE/DELETE on flush/commit
    """
    now = datetime.now(timezone.utc)
    start = now - timedelta(hours=window_hours_back)
    end = now + timedelta(hours=window_hours_forward)

    rows = db.execute(
        select(Appointment, Load)
        .join(Load, Appointment.load_id == Load.load_id)
        .where(
            Appointment.facility_id == facility_id,
            Appointment.scheduled_time >= start,
            Appointment.scheduled_time <= end,
            Appointment.status.notin_(["completed", "cancelled"]),
        )
        .order_by(Load.risk_score.desc(), Appointment.scheduled_time)
        .limit(max_appointments)
    ).all()

    if not rows:
        return 0

    appointments = [a for a, _ in rows]
    loads = {load.load_id: load for _, load in rows}
    appointment_ids = [a.appointment_id for a in appointments]
    load_ids = list(loads)
    carrier_ids = list({load.carrier_id for load in loads.values() if load.carrier_id})

    carriers = {
        c.carrier_id: c
        for c in db.execute(
            select(Carrier).where(Carrier.carrier_id.in_(carrier_ids))
        ).scalars().all()
    } if carrier_ids else {}

    # PostgreSQL window function: one latest telemetry row per load.
    ranked = (
        select(
            RouteTelemetry.telemetry_id.label("telemetry_id"),
            func.row_number().over(
                partition_by=RouteTelemetry.load_id,
                order_by=RouteTelemetry.recorded_at.desc(),
            ).label("rn"),
        )
        .where(RouteTelemetry.load_id.in_(load_ids))
        .subquery()
    )
    latest_telemetry = {
        t.load_id: t
        for t in db.execute(
            select(RouteTelemetry)
            .join(ranked, RouteTelemetry.telemetry_id == ranked.c.telemetry_id)
            .where(ranked.c.rn == 1)
        ).scalars().all()
    }

    docks = db.execute(
        select(Dock).where(Dock.facility_id == facility_id)
    ).scalars().all()

    # One downstream query covers all active appointments. Each appointment
    # receives only rows scheduled in its own following 120-minute window.
    min_sched = min(a.scheduled_time for a in appointments)
    max_sched = max(a.scheduled_time for a in appointments) + timedelta(hours=2)
    downstream_all = db.execute(
        select(Appointment)
        .where(
            Appointment.facility_id == facility_id,
            Appointment.scheduled_time > min_sched,
            Appointment.scheduled_time <= max_sched,
            Appointment.status.notin_(["completed", "cancelled"]),
        )
        .order_by(Appointment.scheduled_time)
    ).scalars().all()

    existing_by_appt: dict[str, list[Recommendation]] = defaultdict(list)
    for rec in db.execute(
        select(Recommendation).where(Recommendation.appointment_id.in_(appointment_ids))
    ).scalars().all():
        existing_by_appt[rec.appointment_id].append(rec)

    for a in appointments:
        load = loads[a.load_id]
        downstream = [
            x for x in downstream_all
            if x.appointment_id != a.appointment_id
            and x.scheduled_time > a.scheduled_time
            and x.scheduled_time <= a.scheduled_time + timedelta(hours=2)
        ][:12]

        actions = _candidates(
            a,
            load,
            carriers.get(load.carrier_id),
            latest_telemetry.get(a.load_id),
            docks,
            downstream,
            now,
        )
        _reconcile_one(db, a, actions, existing_by_appt.get(a.appointment_id, []))

    if commit:
        db.commit()
    else:
        db.flush()

    return len(appointments)
