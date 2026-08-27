from datetime import datetime, timedelta, timezone
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from .models import Appointment, Load, Recommendation


def summary(db: Session, facility_id: str | None = "FAC001"):
    now = datetime.now(timezone.utc)
    start = datetime.combine(now.date(), datetime.min.time(), timezone.utc)
    end = start + timedelta(days=1)
    appt_filter = [Appointment.scheduled_time >= start, Appointment.scheduled_time < end]
    if facility_id:
        appt_filter.append(Appointment.facility_id == facility_id)

    total = int(db.scalar(select(func.count()).select_from(Appointment).where(*appt_filter)) or 0)
    late = int(db.scalar(select(func.count()).select_from(Appointment).where(*appt_filter, Appointment.status.in_(["expected_late", "late"]))) or 0)
    load_ids = select(Appointment.load_id).where(*appt_filter)
    active_loads = int(db.scalar(select(func.count()).select_from(Load).where(Load.load_id.in_(load_ids))) or 0)
    in_transit = int(db.scalar(select(func.count()).select_from(Load).where(Load.load_id.in_(load_ids), Load.status == "in_transit")) or 0)
    at_facility = int(db.scalar(select(func.count()).select_from(Load).where(Load.load_id.in_(load_ids), Load.status == "at_facility")) or 0)
    critical = int(db.scalar(select(func.count()).select_from(Load).where(Load.load_id.in_(load_ids), Load.risk_level == "Critical")) or 0)
    high = int(db.scalar(select(func.count()).select_from(Load).where(Load.load_id.in_(load_ids), Load.risk_level == "High")) or 0)
    exposure = float(db.scalar(select(func.coalesce(func.sum(Load.financial_exposure), 0)).where(Load.load_id.in_(load_ids))) or 0)
    recovery = float(db.scalar(select(func.coalesce(func.sum(Recommendation.cost_avoided), 0)).where(Recommendation.status == "pending", Recommendation.appointment_id.in_(select(Appointment.appointment_id).where(*appt_filter)))) or 0)
    actions = int(db.scalar(select(func.count()).select_from(Recommendation).where(Recommendation.status == "pending", Recommendation.appointment_id.in_(select(Appointment.appointment_id).where(*appt_filter)))) or 0)
    on_time = round(100 * (total - late) / total, 1) if total else 100.0
    health = round(max(0, min(100, 96 - (critical * 4 + high * 1.8) / max(total, 1) * 10 - late / max(total, 1) * 8)))
    return {"network_health": health, "active_loads": active_loads, "in_transit": in_transit, "at_facility": at_facility, "at_risk": critical + high, "critical": critical, "high": high, "total_exposure": exposure, "on_time_performance": on_time, "recovery_potential": recovery, "actions_available": actions}


def what_if(db: Session, appointment_id: str, target_dock_id: str | None, arrival_adjustment: int, service_reduction: int, extra_loaders: int = 0, extra_forklifts: int = 0, pre_stage_products: bool = False):
    appt = db.get(Appointment, appointment_id)
    if not appt:
        return None
    arrival = appt.estimated_arrival or appt.scheduled_time
    delay = max(0, int((arrival - appt.scheduled_time).total_seconds() / 60) + arrival_adjustment)
    resource_recovery = extra_loaders * 8 + extra_forklifts * 6 + (7 if pre_stage_products else 0)
    recovered = max(0, min(delay + max(0, appt.predicted_duration_minutes - appt.sla_minutes), service_reduction + resource_recovery + (18 if target_dock_id and target_dock_id != appt.dock_id else 0)))
    remaining = max(0, delay - recovered)
    probability = max(5, min(99, 94 - remaining * 1.15 + resource_recovery * .35))
    avoided = round(recovered / 60 * float(appt.detention_cost_per_hour) * 2.2, 2)
    return {"appointment_id": appointment_id, "current_dock": appt.dock_id, "proposed_dock": target_dock_id or appt.dock_id, "current_delay_minutes": delay, "recovered_minutes": recovered, "remaining_delay_minutes": remaining, "sla_recovery_probability": round(probability, 1), "estimated_cost_avoided": avoided, "recommendation": "Apply scenario" if recovered else "Adjust scenario inputs"}
