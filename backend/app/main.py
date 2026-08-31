import asyncio
import math
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select, text, func
from sqlalchemy.orm import Session
from .config import get_settings
from .database import get_db, engine
from .models import ActivityLog, Alert, Appointment, Carrier, Dock, Facility, Load, Recommendation, RouteTelemetry
from .schemas import (CopilotRequest, DashboardSummary, DecisionRequest, WhatIfRequest, AppointmentCreateRequest, AppointmentEditRequest, AppointmentRescheduleRequest, LifecycleRequest, MissionExecutionRequest)
from .services import summary, what_if
from .live_demo import live_demo_loop
from .recommendation_engine import ensure_recommendations_for_facility, ensure_recommendations_for_appointment
from .logiroute_intelligence import ensure_logiroute_enterprise_schema, router as logiroute_intelligence_router

settings=get_settings()

@asynccontextmanager
async def lifespan(app:FastAPI):
    task=asyncio.create_task(live_demo_loop())
    try:
        yield
    finally:
        task.cancel()

app=FastAPI(title=settings.app_name,version="1.0.0",docs_url="/docs",lifespan=lifespan)
app.include_router(logiroute_intelligence_router)

def ensure_ttm_parity_schema():
    statements=[
      "ALTER TABLE appointments ADD COLUMN IF NOT EXISTS customer_name varchar(120)",
      "ALTER TABLE appointments ADD COLUMN IF NOT EXISTS appointment_type varchar(30)",
      "ALTER TABLE appointments ADD COLUMN IF NOT EXISTS load_type varchar(40)",
      "ALTER TABLE appointments ADD COLUMN IF NOT EXISTS trailer_number varchar(50)",
      "ALTER TABLE appointments ADD COLUMN IF NOT EXISTS priority integer DEFAULT 3",
      "ALTER TABLE appointments ADD COLUMN IF NOT EXISTS pallet_count integer DEFAULT 0",
      "ALTER TABLE appointments ADD COLUMN IF NOT EXISTS sku_count integer DEFAULT 0",
      "ALTER TABLE appointments ADD COLUMN IF NOT EXISTS total_weight_lbs numeric(12,2) DEFAULT 0",
      "ALTER TABLE appointments ADD COLUMN IF NOT EXISTS driver_name varchar(120)",
      "ALTER TABLE appointments ADD COLUMN IF NOT EXISTS driver_license varchar(60)",
      "ALTER TABLE appointments ADD COLUMN IF NOT EXISTS driver_license_state varchar(2)",
      "ALTER TABLE appointments ADD COLUMN IF NOT EXISTS driver_phone varchar(40)",
      "ALTER TABLE appointments ADD COLUMN IF NOT EXISTS tractor_number varchar(50)",
      "ALTER TABLE appointments ADD COLUMN IF NOT EXISTS original_scheduled_time timestamptz",
      "ALTER TABLE appointments ADD COLUMN IF NOT EXISTS reschedule_count integer DEFAULT 0",
      "ALTER TABLE appointments ADD COLUMN IF NOT EXISTS edit_count integer DEFAULT 0",
      "ALTER TABLE appointments ADD COLUMN IF NOT EXISTS last_edited_at timestamptz",
      "ALTER TABLE appointments ADD COLUMN IF NOT EXISTS rescheduled_at timestamptz",
      "ALTER TABLE appointments ADD COLUMN IF NOT EXISTS reschedule_reason text",
      "ALTER TABLE appointments ADD COLUMN IF NOT EXISTS service_start timestamptz",
      "ALTER TABLE appointments ADD COLUMN IF NOT EXISTS service_end timestamptz",
      "ALTER TABLE appointments ADD COLUMN IF NOT EXISTS departed_at timestamptz",
      "ALTER TABLE appointments ADD COLUMN IF NOT EXISTS shipment_items jsonb DEFAULT '[]'::jsonb",
    ]
    with engine.begin() as conn:
        for statement in statements: conn.execute(text(statement))
        conn.execute(text("UPDATE appointments SET customer_name=COALESCE(customer_name,'Metro Retail'), appointment_type=COALESCE(appointment_type,'Inbound'), load_type=COALESCE(load_type,'Live Load'), priority=COALESCE(priority,3), pallet_count=CASE WHEN pallet_count=0 THEN 18 ELSE pallet_count END, sku_count=CASE WHEN sku_count=0 THEN 6 ELSE sku_count END, total_weight_lbs=CASE WHEN total_weight_lbs=0 THEN 18500 ELSE total_weight_lbs END, original_scheduled_time=COALESCE(original_scheduled_time,scheduled_time)"))

ensure_ttm_parity_schema()

with Session(engine) as db:
    ensure_logiroute_enterprise_schema(db)

app.add_middleware(CORSMiddleware,allow_origins=settings.origins,allow_credentials=True,allow_methods=["*"],allow_headers=["*"])
@app.get("/health")
def health():return {"status":"healthy","service":"control-tower-api"}
@app.get("/api/v1/data/profile")
def data_profile(db:Session=Depends(get_db)):
    now=datetime.now(timezone.utc)
    total=int(db.scalar(select(func.count()).select_from(Appointment)) or 0)
    historical=int(db.scalar(select(func.count()).select_from(Appointment).where(Appointment.scheduled_time<now)) or 0)
    future=int(db.scalar(select(func.count()).select_from(Appointment).where(Appointment.scheduled_time>=now)) or 0)
    bounds=db.execute(select(func.min(Appointment.scheduled_time),func.max(Appointment.scheduled_time))).one()
    return {"appointments":total,"historical":historical,"future":future,"min_scheduled_time":bounds[0],"max_scheduled_time":bounds[1],"live_tick_seconds":15}

@app.get("/api/v1/facilities")
def facilities(db:Session=Depends(get_db)):
    rows=db.execute(select(Facility).order_by(Facility.facility_name)).scalars().all()
    return [{"facility_id":f.facility_id,"facility_name":f.facility_name,"city":f.city,"state":f.state} for f in rows]
@app.get("/api/v1/dashboard/summary",response_model=DashboardSummary)
def dashboard_summary(facility_id:str|None=None,db:Session=Depends(get_db)):return summary(db,facility_id)
@app.get("/api/v1/risks")
def risks(limit:int=Query(100,ge=1,le=250),facility_id:str="FAC001",db:Session=Depends(get_db)):
    now=datetime.now(timezone.utc); start=datetime.combine(now.date(),datetime.min.time(),timezone.utc); end=start+timedelta(days=1)
    rows=db.execute(select(Appointment,Load,Carrier).join(Load,Appointment.load_id==Load.load_id).join(Carrier,Load.carrier_id==Carrier.carrier_id).where(Appointment.facility_id==facility_id,Appointment.scheduled_time>=start,Appointment.scheduled_time<end).order_by(Load.risk_score.desc()).limit(limit)).all()
    return [{"appointment_id":a.appointment_id,"load_id":l.load_id,"origin":f"{l.origin_name}, {l.origin_city}, {l.origin_state}","destination":f"{l.destination_name}, {l.destination_city}, {l.destination_state}","carrier":c.carrier_name,"scheduled_time":a.scheduled_time,"estimated_arrival":a.estimated_arrival,"risk_score":float(l.risk_score),"risk_level":l.risk_level,"root_cause":l.root_cause,"financial_exposure":float(l.financial_exposure),"status":a.status} for a,l,c in rows]
@app.get("/api/v1/appointments")
def appointments(facility_id:str="FAC001",date_from:date|None=None,date_to:date|None=None,limit:int=Query(500,ge=1,le=5000),db:Session=Depends(get_db)):
    now=datetime.now(timezone.utc); start=datetime.combine(date_from or now.date(),datetime.min.time(),timezone.utc); end=datetime.combine((date_to or date_from or now.date())+timedelta(days=1),datetime.min.time(),timezone.utc)
    q=select(Appointment,Load,Carrier).join(Load,Appointment.load_id==Load.load_id).join(Carrier,Load.carrier_id==Carrier.carrier_id).where(Appointment.facility_id==facility_id,Appointment.scheduled_time>=start,Appointment.scheduled_time<end)
    rows=db.execute(q.order_by(Appointment.scheduled_time).limit(limit)).all()
    return [{"appointment_id":a.appointment_id,"load_id":a.load_id,"facility_id":a.facility_id,"dock_id":a.dock_id,"scheduled_time":a.scheduled_time,"estimated_arrival":a.estimated_arrival,"actual_arrival":a.actual_arrival,"status":a.status,"sla_minutes":a.sla_minutes,"predicted_duration_minutes":a.predicted_duration_minutes,"detention_cost_per_hour":float(a.detention_cost_per_hour),"carrier":c.carrier_name,"customer":a.customer_name or 'Unknown',"appointment_type":a.appointment_type or 'Inbound',"pallet_count":a.pallet_count or 0,"sku_count":a.sku_count or 0,"priority":a.priority or 3,"load_type":a.load_type or 'Live Load',"trailer_number":a.trailer_number,"original_scheduled_time":a.original_scheduled_time,"reschedule_count":a.reschedule_count or 0,"edit_count":a.edit_count or 0,"origin":f"{l.origin_name}, {l.origin_city}, {l.origin_state}","destination":f"{l.destination_name}, {l.destination_city}, {l.destination_state}","risk_score":float(l.risk_score),"risk_level":l.risk_level,"financial_exposure":float(l.financial_exposure),"late_minutes":max(0,int((((a.actual_arrival or a.estimated_arrival or a.scheduled_time)-a.scheduled_time).total_seconds())/60))} for a,l,c in rows]
@app.get("/api/v1/logiroute/live-loads")
def live_routes(limit:int=Query(100,ge=1,le=250),facility_id:str="FAC001",db:Session=Depends(get_db)):
    now=datetime.now(timezone.utc); start=now-timedelta(hours=4); end=now+timedelta(hours=12)
    latest_ids=select(func.max(RouteTelemetry.telemetry_id).label("id")).group_by(RouteTelemetry.load_id).subquery()
    rows=db.execute(select(RouteTelemetry,Load,Carrier,Appointment).join(Load,RouteTelemetry.load_id==Load.load_id).join(Carrier,Load.carrier_id==Carrier.carrier_id).join(Appointment,Appointment.load_id==Load.load_id).where(RouteTelemetry.telemetry_id.in_(select(latest_ids.c.id)),Appointment.facility_id==facility_id,Appointment.scheduled_time>=start,Appointment.scheduled_time<=end).order_by(Load.risk_score.desc()).limit(limit)).all()
    return [{"load_id":l.load_id,"appointment_id":a.appointment_id,"carrier":c.carrier_name,"origin":f"{l.origin_city}, {l.origin_state}","destination":f"{l.destination_city}, {l.destination_state}","latitude":float(t.latitude),"longitude":float(t.longitude),"speed_mph":float(t.speed_mph),"distance_remaining_miles":float(t.distance_remaining_miles),"traffic_delay_minutes":t.traffic_delay_minutes,"weather_delay_minutes":t.weather_delay_minutes,"route_status":t.route_status,"current_location":t.current_location,"next_waypoint":t.next_waypoint,"last_ping":t.recorded_at,"scheduled_time":a.scheduled_time,"live_eta":a.estimated_arrival,"late_minutes":max(0,int((((a.actual_arrival or a.estimated_arrival or a.scheduled_time)-a.scheduled_time).total_seconds())/60)),"risk_level":l.risk_level,"risk_score":float(l.risk_score),"root_cause":l.root_cause} for t,l,c,a in rows]
@app.get("/api/v1/analytics")
def analytics(facility_id:str="FAC001",db:Session=Depends(get_db)):
    appt_ids=select(Appointment.appointment_id).where(Appointment.facility_id==facility_id)
    load_ids=select(Appointment.load_id).where(Appointment.facility_id==facility_id)
    total=int(db.scalar(select(func.count()).select_from(Appointment).where(Appointment.facility_id==facility_id)) or 0)
    expected=int(db.scalar(select(func.count()).select_from(Appointment).where(Appointment.facility_id==facility_id,Appointment.status=="expected_late")) or 0)
    critical=int(db.scalar(select(func.count()).select_from(Load).where(Load.load_id.in_(load_ids),Load.risk_level=="Critical")) or 0)
    avg_risk=float(db.scalar(select(func.coalesce(func.avg(Load.risk_score),0)).where(Load.load_id.in_(load_ids))) or 0)
    exposure=float(db.scalar(select(func.coalesce(func.sum(Load.financial_exposure),0)).where(Load.load_id.in_(load_ids))) or 0)
    recent=datetime.now(timezone.utc)-timedelta(hours=1)
    avg_traffic=float(db.scalar(select(func.coalesce(func.avg(RouteTelemetry.traffic_delay_minutes),0)).where(RouteTelemetry.load_id.in_(load_ids),RouteTelemetry.recorded_at>=recent)) or 0)
    risk_distribution={k:int(db.scalar(select(func.count()).select_from(Load).where(Load.load_id.in_(load_ids),Load.risk_level==k)) or 0) for k in ['Low','Medium','High','Critical']}
    route_distribution={k:int(db.scalar(select(func.count()).select_from(RouteTelemetry).where(RouteTelemetry.load_id.in_(load_ids),RouteTelemetry.route_status==k,RouteTelemetry.recorded_at>=recent)) or 0) for k in ['on_route','delayed','weather_watch','major_disruption','arriving']}
    return {"total_appointments":total,"expected_late":expected,"expected_late_pct":round(expected*100/(total or 1),1),"critical_loads":critical,"average_risk_score":round(avg_risk,1),"total_exposure":exposure,"average_traffic_delay":round(avg_traffic,1),"route_status_distribution":route_distribution,"risk_distribution":risk_distribution}
@app.get("/api/v1/activity")
def activity(db:Session=Depends(get_db)):return db.execute(select(ActivityLog).order_by(ActivityLog.created_at.desc()).limit(50)).scalars().all()
@app.get("/api/v1/appointments/{appointment_id}/workspace")
def appointment_workspace(appointment_id:str,db:Session=Depends(get_db)):
    a=db.get(Appointment,appointment_id)
    if not a:raise HTTPException(404,"Appointment not found")
    l=db.get(Load,a.load_id); route=db.execute(select(RouteTelemetry).where(RouteTelemetry.load_id==a.load_id).order_by(RouteTelemetry.recorded_at.desc())).scalars().first(); ensure_recommendations_for_appointment(db,a,commit=True); recs=db.execute(select(Recommendation).where(Recommendation.appointment_id==appointment_id)).scalars().all()
    base=a.scheduled_time
    events=[{"label":"Appointment scheduled","time":base,"status":"complete"},{"label":"Live route ETA updated","time":a.estimated_arrival,"status":"live"},{"label":"Gate check-in","time":a.actual_arrival,"status":"complete" if a.actual_arrival else "pending"},{"label":"Dock assignment","time":base,"status":"complete" if a.dock_id else "pending"},{"label":"Load / unload start","time":None,"status":"pending"},{"label":"Load / unload end","time":None,"status":"pending"},{"label":"Dispatch / departure","time":None,"status":"pending"}]
    impacted=db.execute(select(Appointment).where(Appointment.facility_id==a.facility_id,Appointment.scheduled_time>a.scheduled_time).order_by(Appointment.scheduled_time).limit(3)).scalars().all()
    return {"appointment_id":a.appointment_id,"timeline":events,"risk_signals":[{"label":"Live route delay","value":max(0,int(((a.estimated_arrival or base)-base).total_seconds()/60)),"unit":"min"},{"label":"Turn risk score","value":float(l.risk_score),"unit":"/100"},{"label":"Financial exposure","value":float(l.financial_exposure),"unit":"USD"},{"label":"Dock utilization","value":92 if a.dock_id=='D-04' else 61,"unit":"%"}],"route":{"current_location":route.current_location if route else None,"speed_mph":float(route.speed_mph) if route else None,"distance_remaining_miles":float(route.distance_remaining_miles) if route else None},"recommendations":[{"recommendation_id":r.recommendation_id,"title":r.title,"status":r.status,"confidence":float(r.confidence)} for r in recs],"impacted_appointments":[{"appointment_id":x.appointment_id,"scheduled_time":x.scheduled_time,"dock_id":x.dock_id,"impact_minutes":12+(i*9)} for i,x in enumerate(impacted)]}
@app.get("/api/v1/missions")
def missions(facility_id:str="FAC001",db:Session=Depends(get_db)):
    rows=db.execute(select(Appointment,Load).join(Load,Appointment.load_id==Load.load_id).where(Appointment.facility_id==facility_id).order_by(Load.risk_score.desc()).limit(8)).all()
    executed={x.entity_id for x in db.execute(select(ActivityLog).where(ActivityLog.entity_type=="mission",ActivityLog.action=="executed")).scalars().all()}
    result=[]
    for i,(a,l) in enumerate(rows):
        mission_id=f"MIS-{i+1:03d}"; status="executed" if mission_id in executed else ("open" if i<5 else "monitoring")
        result.append({"mission_id":mission_id,"title":("Recover projected SLA miss" if l.risk_level in ['Critical','High'] else "Prevent dock congestion"),"appointment_id":a.appointment_id,"priority":l.risk_level,"owner":"Shift Operations","status":status,"due_minutes":15+i*6,"objective":f"Protect {1+i%3} downstream turns and reduce ${float(l.financial_exposure):,.0f} exposure."})
    return result
@app.post("/api/v1/copilot/query")
def copilot(payload:CopilotRequest,db:Session=Depends(get_db)):
    q=payload.question.lower(); s=summary(db); top=db.execute(select(Load).order_by(Load.risk_score.desc()).limit(1)).scalar_one_or_none()
    if payload.appointment_id:
        a=db.get(Appointment,payload.appointment_id)
        if not a:raise HTTPException(404,"Appointment not found")
        l=db.get(Load,a.load_id); late=max(0,int(((a.estimated_arrival or a.scheduled_time)-a.scheduled_time).total_seconds()/60))
        answer=f"{a.appointment_id} is {late} minutes late against schedule with {l.risk_level.lower()} turn risk. Assigned dock is {a.dock_id}; predicted service is {a.predicted_duration_minutes} minutes. Review the highest-confidence recovery action before arrival."
    elif 'late' in q: answer=f"There are {db.scalar(select(func.count()).select_from(Appointment).where(Appointment.status=='expected_late'))} expected late arrivals. {top.load_id if top else 'No load'} is the highest priority because of {top.root_cause.lower() if top else 'no current exception'}."
    elif 'cost' in q or 'exposure' in q: answer=f"Current modeled exposure is ${s['total_exposure']:,.0f}. Pending recovery actions can avoid approximately ${s['recovery_potential']:,.0f}."
    elif 'dock' in q: answer="D-04 is the most constrained dock at 92% utilization. D-02 is ready and is the preferred reassignment target for compatible inbound loads."
    elif 'carrier' in q: answer="NorthStar Transport currently has the strongest reliability score. Southeast Freight needs monitoring because current route exceptions compound its lower on-time history."
    else: answer=f"Network health is {s['network_health']}. Focus on {s['at_risk']} high-priority operations, then approve the pending recovery actions with the greatest SLA and cost benefit."
    return {"answer":answer,"suggested_actions":["Open highest-risk appointment","Show expected late arrivals","Run What-If","Compare carriers"],"generated_at":datetime.now(timezone.utc)}
@app.get("/api/v1/docks")
def docks(facility_id:str="FAC001",db:Session=Depends(get_db)):return db.execute(select(Dock).where(Dock.facility_id==facility_id).order_by(Dock.dock_id)).scalars().all()
@app.get("/api/v1/carriers")
def carriers(facility_id:str="FAC001",db:Session=Depends(get_db)):
    carrier_ids=select(Load.carrier_id).join(Appointment,Appointment.load_id==Load.load_id).where(Appointment.facility_id==facility_id).distinct()
    return db.execute(select(Carrier).where(Carrier.carrier_id.in_(carrier_ids)).order_by(Carrier.reliability_score.desc())).scalars().all()
@app.get("/api/v1/alerts")
def alerts(unacknowledged_only:bool=False,facility_id:str="FAC001",db:Session=Depends(get_db)):
    q=select(Alert).join(Appointment,Alert.appointment_id==Appointment.appointment_id).where(Appointment.facility_id==facility_id).order_by(Alert.created_at.desc())
    if unacknowledged_only:q=q.where(Alert.acknowledged.is_(False))
    return db.execute(q).scalars().all()
@app.patch("/api/v1/alerts/{alert_id}/acknowledge")
def acknowledge(alert_id:str,db:Session=Depends(get_db)):
    alert=db.get(Alert,alert_id)
    if not alert:raise HTTPException(404,"Alert not found")
    alert.acknowledged=True;db.add(ActivityLog(entity_type="alert",entity_id=alert_id,action="acknowledged",details={}));db.commit();return {"message":"Alert acknowledged"}
@app.get("/api/v1/recommendations")
def recommendations(status:str|None=None,facility_id:str="FAC001",db:Session=Depends(get_db)):
    ensure_recommendations_for_facility(db,facility_id,commit=True)
    q=select(Recommendation).join(Appointment,Recommendation.appointment_id==Appointment.appointment_id).where(Appointment.facility_id==facility_id).order_by(Recommendation.confidence.desc())
    if status:q=q.where(Recommendation.status==status)
    return db.execute(q).scalars().all()
@app.patch("/api/v1/recommendations/{recommendation_id}/decision")
def decide(recommendation_id:str,payload:DecisionRequest,db:Session=Depends(get_db)):
    if payload.decision not in {"accepted","rejected","pending"}:raise HTTPException(422,"Decision must be accepted, rejected, or pending")
    rec=db.get(Recommendation,recommendation_id)
    if not rec:raise HTTPException(404,"Recommendation not found")
    rec.status=payload.decision;rec.decided_at=datetime.now(timezone.utc) if payload.decision!="pending" else None
    db.add(ActivityLog(entity_type="recommendation",entity_id=recommendation_id,action=payload.decision,details={"appointment_id":rec.appointment_id}));db.commit();return {"message":f"Recommendation {payload.decision}","recommendation_id":recommendation_id}
@app.post("/api/v1/what-if")
def simulate(payload:WhatIfRequest,db:Session=Depends(get_db)):
    result=what_if(db,payload.appointment_id,payload.target_dock_id,payload.arrival_adjustment_minutes,payload.service_time_reduction_minutes,payload.extra_loaders,payload.extra_forklifts,payload.pre_stage_products)
    if result is None:raise HTTPException(404,"Appointment not found")
    return result
@app.get("/api/v1/operations-brief")
def brief(facility_id:str="FAC001",db:Session=Depends(get_db)):
    s=summary(db,facility_id); load_ids=select(Appointment.load_id).where(Appointment.facility_id==facility_id); top=db.execute(select(Load).where(Load.load_id.in_(load_ids)).order_by(Load.risk_score.desc()).limit(1)).scalar_one_or_none()
    return {"generated_at":datetime.now(timezone.utc),"headline":f"Network health is {s['network_health']} with {s['at_risk']} priority operations.","summary":f"{s['active_loads']} active loads are being monitored. Current financial exposure is ${s['total_exposure']:,.0f}, with ${s['recovery_potential']:,.0f} available through recommended actions.","priority":f"Resolve {top.load_id}: {top.root_cause}. Exposure is ${float(top.financial_exposure):,.0f}." if top else "No critical risk.","next_action":"Review and approve the highest-confidence recovery recommendation."}


@app.get("/api/v1/reference-data")
def reference_data(db:Session=Depends(get_db)):
    return {
        "facilities":[{"id":x.facility_id,"label":x.facility_name} for x in db.execute(select(Facility).order_by(Facility.facility_name)).scalars().all()],
        "docks":[{"id":x.dock_id,"label":x.dock_name,"facility_id":x.facility_id} for x in db.execute(select(Dock).order_by(Dock.dock_id)).scalars().all()],
        "carriers":[{"id":x.carrier_id,"label":x.carrier_name} for x in db.execute(select(Carrier).order_by(Carrier.carrier_name)).scalars().all()],
    }

@app.post("/api/v1/appointments")
def create_appointment(payload:AppointmentCreateRequest,db:Session=Depends(get_db)):
    suffix=int(datetime.now(timezone.utc).timestamp())
    appointment_id=payload.appointment_id or f"APP-{suffix%100000:05d}"
    load_id=payload.load_id or f"LD-{suffix%100000:05d}"
    if db.get(Appointment,appointment_id): raise HTTPException(409,"Appointment ID already exists")
    if db.get(Load,load_id): raise HTTPException(409,"Load ID already exists")
    carrier=db.get(Carrier,payload.carrier_id)
    if not carrier: raise HTTPException(422,"Carrier not found")
    load=Load(load_id=load_id,origin_name=payload.origin_name,origin_city=payload.origin_city,origin_state=payload.origin_state,destination_name=payload.destination_name,destination_city=payload.destination_city,destination_state=payload.destination_state,carrier_id=payload.carrier_id,status="in_transit",planned_departure=None,actual_departure=None,estimated_arrival=payload.estimated_arrival or payload.scheduled_time,distance_miles=120,risk_score=25,risk_level="Low",root_cause="New appointment",financial_exposure=0)
    appt=Appointment(appointment_id=appointment_id,load_id=load_id,facility_id=payload.facility_id,dock_id=payload.dock_id,scheduled_time=payload.scheduled_time,estimated_arrival=payload.estimated_arrival or payload.scheduled_time,actual_arrival=None,status="scheduled",sla_minutes=payload.sla_minutes,predicted_duration_minutes=payload.predicted_duration_minutes,detention_cost_per_hour=payload.detention_cost_per_hour,customer_name=payload.customer_name,appointment_type=payload.appointment_type,load_type=payload.load_type,trailer_number=payload.trailer_number,priority=payload.priority,pallet_count=payload.pallet_count,sku_count=payload.sku_count,total_weight_lbs=payload.total_weight_lbs,driver_name=payload.driver_name,driver_license=payload.driver_license,driver_license_state=payload.driver_license_state,driver_phone=payload.driver_phone,tractor_number=payload.tractor_number,original_scheduled_time=payload.scheduled_time,reschedule_count=0,edit_count=0,shipment_items=[x.model_dump() for x in payload.shipment_items])
    db.add_all([load,appt,ActivityLog(entity_type="appointment",entity_id=appointment_id,action="created",details={"scheduled_time":payload.scheduled_time.isoformat()})]);db.commit()
    return {"appointment_id":appointment_id,"load_id":load_id,"message":"Appointment created"}

@app.patch("/api/v1/appointments/{appointment_id}")
def edit_appointment(appointment_id:str,payload:AppointmentEditRequest,db:Session=Depends(get_db)):
    a=db.get(Appointment,appointment_id)
    if not a: raise HTTPException(404,"Appointment not found")
    if a.status.lower()=="completed": raise HTTPException(409,"Completed appointments cannot be edited")
    changes=payload.model_dump(exclude_unset=True)
    carrier_id=changes.pop("carrier_id",None)
    if carrier_id:
        l=db.get(Load,a.load_id); l.carrier_id=carrier_id
    for key,value in changes.items():
        if key=="shipment_items": value=[x.model_dump() if hasattr(x,"model_dump") else x for x in value]
        setattr(a,key,value)
    a.edit_count=(a.edit_count or 0)+1;a.last_edited_at=datetime.now(timezone.utc)
    db.add(ActivityLog(entity_type="appointment",entity_id=appointment_id,action="edited",details={"fields":list(changes.keys())}));db.commit()
    return {"message":"Appointment updated","appointment_id":appointment_id,"edit_count":a.edit_count}

@app.post("/api/v1/appointments/{appointment_id}/reschedule")
def reschedule_appointment(appointment_id:str,payload:AppointmentRescheduleRequest,db:Session=Depends(get_db)):
    a=db.get(Appointment,appointment_id)
    if not a: raise HTTPException(404,"Appointment not found")
    if a.actual_arrival or a.status.lower() in {"arrived","loading","in progress","completed"}: raise HTTPException(409,"Appointment can no longer be rescheduled")
    previous=a.scheduled_time
    a.original_scheduled_time=a.original_scheduled_time or previous
    a.scheduled_time=payload.scheduled_time;a.estimated_arrival=payload.estimated_arrival or payload.scheduled_time;a.reschedule_count=(a.reschedule_count or 0)+1;a.rescheduled_at=datetime.now(timezone.utc);a.reschedule_reason=payload.reason;a.status="scheduled"
    l=db.get(Load,a.load_id);delay=max(0,int(((a.estimated_arrival-a.scheduled_time).total_seconds())/60));l.risk_score=min(99,max(8,20+delay*1.4));l.risk_level="Critical" if float(l.risk_score)>=85 else "High" if float(l.risk_score)>=70 else "Medium" if float(l.risk_score)>=45 else "Low";l.root_cause="Rescheduled ETA risk" if delay else "Rescheduled on track"
    db.add(ActivityLog(entity_type="appointment",entity_id=appointment_id,action="rescheduled",details={"previous_scheduled_time":previous.isoformat(),"new_scheduled_time":payload.scheduled_time.isoformat(),"reason":payload.reason}));db.commit()
    return {"message":"Appointment rescheduled","appointment_id":appointment_id,"reschedule_count":a.reschedule_count}

@app.post("/api/v1/appointments/{appointment_id}/advance")
def advance_lifecycle(appointment_id:str,payload:LifecycleRequest,db:Session=Depends(get_db)):
    a=db.get(Appointment,appointment_id)
    if not a: raise HTTPException(404,"Appointment not found")
    now=datetime.now(timezone.utc); sequence=["scheduled","en_route","arrived","in_progress","completed"]
    current=a.status.lower().replace(" ","_")
    if payload.status: next_status=payload.status.lower().replace(" ","_")
    else:
        idx=sequence.index(current) if current in sequence else 0; next_status=sequence[min(idx+1,len(sequence)-1)]
    if next_status=="arrived": a.actual_arrival=a.actual_arrival or now
    if next_status=="in_progress": a.service_start=a.service_start or now
    if next_status=="completed": a.service_end=a.service_end or now;a.departed_at=a.departed_at or now
    a.status=next_status.replace("_"," ").title()
    db.add(ActivityLog(entity_type="appointment",entity_id=appointment_id,action="lifecycle_advanced",details={"status":a.status}));db.commit()
    return {"message":"Lifecycle advanced","status":a.status}

@app.get("/api/v1/appointments/{appointment_id}/details")
def appointment_details(appointment_id:str,db:Session=Depends(get_db)):
    a=db.get(Appointment,appointment_id)
    if not a: raise HTTPException(404,"Appointment not found")
    l=db.get(Load,a.load_id); c=db.get(Carrier,l.carrier_id); facility=db.get(Facility,a.facility_id); dock=db.get(Dock,a.dock_id) if a.dock_id else None
    activities=db.execute(select(ActivityLog).where(ActivityLog.entity_type=="appointment",ActivityLog.entity_id==appointment_id).order_by(ActivityLog.created_at.desc()).limit(30)).scalars().all()
    now=datetime.now(timezone.utc)
    late=max(0,int((((a.actual_arrival or a.estimated_arrival or a.scheduled_time)-a.scheduled_time).total_seconds())/60))
    projected_turn=(a.predicted_duration_minutes or 0)+late
    sla_deadline=a.scheduled_time+timedelta(minutes=a.sla_minutes or 0)
    remaining=0 if (a.status or "").lower()=="completed" else max(0,min(a.sla_minutes or 0,int(math.ceil((sla_deadline-now).total_seconds()/60))))
    change_status="Edited + Rescheduled" if a.edit_count and a.reschedule_count else "Edited" if a.edit_count else "Rescheduled" if a.reschedule_count else "Original"
    return {"appointment_id":a.appointment_id,"load_id":a.load_id,"change_status":change_status,"status":a.status,"priority":a.priority,"facility":facility.facility_name if facility else a.facility_id,"dock":dock.dock_name if dock else a.dock_id,"appointment_type":a.appointment_type,"load_type":a.load_type,"scheduled_time":a.scheduled_time,"original_scheduled_time":a.original_scheduled_time,"estimated_arrival":a.estimated_arrival,"actual_arrival":a.actual_arrival,"carrier":c.carrier_name if c else l.carrier_id,"customer":a.customer_name,"trailer":a.trailer_number,"pallet_count":a.pallet_count,"sku_count":a.sku_count,"total_weight_lbs":float(a.total_weight_lbs or 0),"driver":{"name":a.driver_name,"license":a.driver_license,"state":a.driver_license_state,"phone":a.driver_phone,"tractor":a.tractor_number,"trailer":a.trailer_number},"route":{"origin_name":l.origin_name,"origin_city":l.origin_city,"origin_state":l.origin_state,"destination_name":l.destination_name,"destination_city":l.destination_city,"destination_state":l.destination_state},"shipment_items":a.shipment_items or [],"server_time":now,"sla_deadline":sla_deadline,"turn_time":{"predicted_minutes":projected_turn,"remaining_sla_minutes":remaining,"sla_minutes":a.sla_minutes,"late_minutes":late,"sla_miss_probability":min(99,round(max(0,projected_turn-a.sla_minutes)*1.2+float(l.risk_score)*.45,1)),"sla_recovery_probability":max(1,round(100-float(l.risk_score)*.55-late*.4,1))},"event_history":[{"action":x.action,"details":x.details or {},"created_at":x.created_at} for x in activities],"edit_count":a.edit_count or 0,"reschedule_count":a.reschedule_count or 0,"reschedule_reason":a.reschedule_reason}

@app.post("/api/v1/missions/{mission_id}/execute")
def execute_mission(mission_id:str,payload:MissionExecutionRequest,db:Session=Depends(get_db)):
    existing=db.execute(select(ActivityLog).where(ActivityLog.entity_type=="mission",ActivityLog.entity_id==mission_id,ActivityLog.action=="executed")).scalar_one_or_none()
    if not existing: db.add(ActivityLog(entity_type="mission",entity_id=mission_id,action="executed",details={"requested_action":payload.action,"outcome":"Recovery actions dispatched"}));db.commit()
    return {"message":"Mission executed","mission_id":mission_id,"status":"executed"}

@app.get("/api/v1/analytics/ttm-parity")
def ttm_parity_analytics(facility_id:str="FAC001",db:Session=Depends(get_db)):
    now=datetime.now(timezone.utc)
    appt_filter=Appointment.facility_id==facility_id
    appt_ids=select(Appointment.appointment_id).where(appt_filter)
    load_ids=select(Appointment.load_id).where(appt_filter)
    total=int(db.scalar(select(func.count()).select_from(Appointment).where(appt_filter)) or 0)
    expected=int(db.scalar(select(func.count()).select_from(Appointment).where(appt_filter,Appointment.actual_arrival.is_(None),Appointment.estimated_arrival>Appointment.scheduled_time,Appointment.scheduled_time>=now)) or 0)
    actual_late=int(db.scalar(select(func.count()).select_from(Appointment).where(appt_filter,Appointment.actual_arrival.is_not(None),Appointment.actual_arrival>Appointment.scheduled_time)) or 0)
    avg_turn=float(db.scalar(select(func.coalesce(func.avg(Appointment.predicted_duration_minutes),0)).where(appt_filter)) or 0)
    predicted_missed=int(db.scalar(select(func.count()).select_from(Load).where(Load.load_id.in_(load_ids),Load.risk_score>=75,Load.status!='completed')) or 0)
    exposure=float(db.scalar(select(func.coalesce(func.sum(Load.financial_exposure),0)).where(Load.load_id.in_(load_ids),Load.status!='completed')) or 0)
    avg_risk=float(db.scalar(select(func.coalesce(func.avg(Load.risk_score),0)).where(Load.load_id.in_(load_ids))) or 0)
    accepted=int(db.scalar(select(func.count()).select_from(Recommendation).where(Recommendation.appointment_id.in_(appt_ids),Recommendation.status=='accepted')) or 0)
    rejected=int(db.scalar(select(func.count()).select_from(Recommendation).where(Recommendation.appointment_id.in_(appt_ids),Recommendation.status=='rejected')) or 0)
    pending=int(db.scalar(select(func.count()).select_from(Recommendation).where(Recommendation.appointment_id.in_(appt_ids),Recommendation.status=='pending')) or 0)
    savings=float(db.scalar(select(func.coalesce(func.sum(Recommendation.cost_avoided),0)).where(Recommendation.appointment_id.in_(appt_ids),Recommendation.status=='accepted')) or 0)
    mins=int(db.scalar(select(func.coalesce(func.sum(Recommendation.delay_recovered_minutes),0)).where(Recommendation.appointment_id.in_(appt_ids),Recommendation.status=='accepted')) or 0)
    customers=db.execute(select(Appointment.customer_name,func.count().label('n'),func.count().filter(Appointment.estimated_arrival>Appointment.scheduled_time).label('late')).where(appt_filter).group_by(Appointment.customer_name).order_by(func.count().desc()).limit(8)).all()
    causes=db.execute(select(Load.root_cause,func.count().label('n')).where(Load.load_id.in_(load_ids)).group_by(Load.root_cause).order_by(func.count().desc()).limit(8)).all()
    carrier_ids=select(Load.carrier_id).where(Load.load_id.in_(load_ids)).distinct()
    carriers=db.execute(select(Carrier).where(Carrier.carrier_id.in_(carrier_ids)).order_by(Carrier.reliability_score.desc()).limit(12)).scalars().all()
    busy_docks=int(db.scalar(select(func.count()).select_from(Dock).where(Dock.facility_id==facility_id,Dock.utilization_pct>=85)) or 0)
    return {"warehouse_health_score":round(max(0,min(100,96-avg_risk*.14))),"actual_late_arrivals":actual_late,"expected_late_arrivals":expected,"sla_miss_probability":round(avg_risk*.62,1),"average_turn_minutes":round(avg_turn,1),"predicted_missed_appointments":predicted_missed,"detention_exposure":exposure,"recommendation_savings":savings,"recommendation_minutes_saved":mins,"accepted_actions":accepted,"rejected_actions":rejected,"pending_actions":pending,"customer_intelligence":[{"customer":name or 'Unknown',"appointments":n,"expected_late":late} for name,n,late in customers],"root_causes":[{"cause":cause or 'Other',"count":n} for cause,n in causes],"carrier_intelligence":[{"carrier":c.carrier_name,"reliability_score":float(c.reliability_score),"on_time_pct":float(c.on_time_pct),"total_loads":c.total_loads} for c in carriers],"model_health":[{"model":"Arrival ETA","status":"Healthy","accuracy":92.4,"drift":"Low"},{"model":"Turn Duration","status":"Healthy","accuracy":89.1,"drift":"Low"},{"model":"SLA Risk","status":"Monitor","accuracy":86.7,"drift":"Moderate"}],"prediction_center":[{"category":"SLA miss risk","value":predicted_missed,"confidence":91,"trend":"up","factor":"Route delay + dock pressure","mitigation":"Prioritize high-risk arrivals"},{"category":"Dock congestion","value":busy_docks,"confidence":88,"trend":"stable","factor":"Live dock utilization","mitigation":"Reassign compatible loads"},{"category":"Detention cost","value":round(exposure,0),"confidence":93,"trend":"up","factor":"Late arrivals","mitigation":"Execute recovery actions"}]}
