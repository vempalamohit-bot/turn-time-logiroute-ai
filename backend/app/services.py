from datetime import datetime, timezone
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session
from .models import Appointment, Load, Recommendation

def summary(db:Session, facility_id:str|None=None):
    load_counts=db.execute(select(Load.status,func.count()).group_by(Load.status)).all(); counts=dict(load_counts)
    levels=dict(db.execute(select(Load.risk_level,func.count()).group_by(Load.risk_level)).all())
    exposure=float(db.scalar(select(func.coalesce(func.sum(Load.financial_exposure),0))) or 0)
    recovery=float(db.scalar(select(func.coalesce(func.sum(Recommendation.cost_avoided),0)).where(Recommendation.status=="pending")) or 0)
    actions=int(db.scalar(select(func.count()).select_from(Recommendation).where(Recommendation.status=="pending")) or 0)
    late=int(db.scalar(select(func.count()).select_from(Appointment).where(Appointment.status.in_(["expected_late","late"]))) or 0)
    total=int(db.scalar(select(func.count()).select_from(Appointment)) or 1)
    on_time=round(100*(total-late)/total,1)
    return {"network_health":84,"active_loads":sum(counts.values()),"in_transit":counts.get("in_transit",0),"at_facility":counts.get("at_facility",0),"at_risk":levels.get("Critical",0)+levels.get("High",0),"critical":levels.get("Critical",0),"high":levels.get("High",0),"total_exposure":exposure,"on_time_performance":on_time,"recovery_potential":recovery,"actions_available":actions}

def what_if(db:Session,appointment_id:str,target_dock_id:str|None,arrival_adjustment:int,service_reduction:int):
    appt=db.get(Appointment,appointment_id)
    if not appt:return None
    arrival=appt.estimated_arrival or appt.scheduled_time
    delay=max(0,int((arrival-appt.scheduled_time).total_seconds()/60)+arrival_adjustment)
    recovered=max(0,min(delay,service_reduction+(18 if target_dock_id and target_dock_id!=appt.dock_id else 0)))
    remaining=max(0,delay-recovered); probability=max(5,min(99,94-remaining*1.15))
    avoided=round(recovered/60*float(appt.detention_cost_per_hour)*2.2,2)
    return {"appointment_id":appointment_id,"current_dock":appt.dock_id,"proposed_dock":target_dock_id or appt.dock_id,"current_delay_minutes":delay,"recovered_minutes":recovered,"remaining_delay_minutes":remaining,"sla_recovery_probability":round(probability,1),"estimated_cost_avoided":avoided,"recommendation":"Apply scenario" if recovered else "Adjust scenario inputs"}

