from datetime import datetime, timezone
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select
from sqlalchemy.orm import Session
from .config import get_settings
from .database import get_db
from .models import ActivityLog, Alert, Appointment, Carrier, Dock, Facility, Load, Recommendation, RouteTelemetry
from .schemas import CopilotRequest, DashboardSummary, DecisionRequest, WhatIfRequest
from .services import summary, what_if

settings=get_settings(); app=FastAPI(title=settings.app_name,version="1.0.0",docs_url="/docs")
app.add_middleware(CORSMiddleware,allow_origins=settings.origins,allow_credentials=True,allow_methods=["*"],allow_headers=["*"])
@app.get("/health")
def health():return {"status":"healthy","service":"control-tower-api"}
@app.get("/api/v1/facilities")
def facilities(db:Session=Depends(get_db)):return db.execute(select(Facility)).scalars().all()
@app.get("/api/v1/dashboard/summary",response_model=DashboardSummary)
def dashboard_summary(facility_id:str|None=None,db:Session=Depends(get_db)):return summary(db,facility_id)
@app.get("/api/v1/risks")
def risks(limit:int=Query(10,ge=1,le=100),db:Session=Depends(get_db)):
    rows=db.execute(select(Appointment,Load,Carrier).join(Load,Appointment.load_id==Load.load_id).join(Carrier,Load.carrier_id==Carrier.carrier_id).order_by(Load.risk_score.desc()).limit(limit)).all()
    return [{"appointment_id":a.appointment_id,"load_id":l.load_id,"origin":f"{l.origin_name}, {l.origin_city}, {l.origin_state}","destination":f"{l.destination_name}, {l.destination_city}, {l.destination_state}","carrier":c.carrier_name,"scheduled_time":a.scheduled_time,"estimated_arrival":a.estimated_arrival,"risk_score":float(l.risk_score),"risk_level":l.risk_level,"root_cause":l.root_cause,"financial_exposure":float(l.financial_exposure),"status":a.status} for a,l,c in rows]
@app.get("/api/v1/appointments")
def appointments(facility_id:str|None=None,db:Session=Depends(get_db)):
    q=select(Appointment,Load,Carrier).join(Load,Appointment.load_id==Load.load_id).join(Carrier,Load.carrier_id==Carrier.carrier_id)
    if facility_id:q=q.where(Appointment.facility_id==facility_id)
    rows=db.execute(q.order_by(Appointment.scheduled_time)).all()
    customers=['Fresh Foods Co','Metro Retail','Northwind Markets','Sunrise Grocery','Blue Ridge Foods']; types=['Inbound','Outbound','Transfer'];
    return [{"appointment_id":a.appointment_id,"load_id":a.load_id,"facility_id":a.facility_id,"dock_id":a.dock_id,"scheduled_time":a.scheduled_time,"estimated_arrival":a.estimated_arrival,"actual_arrival":a.actual_arrival,"status":a.status,"sla_minutes":a.sla_minutes,"predicted_duration_minutes":a.predicted_duration_minutes,"detention_cost_per_hour":float(a.detention_cost_per_hour),"carrier":c.carrier_name,"customer":customers[i%len(customers)],"appointment_type":types[i%len(types)],"pallet_count":8+(i*7)%42,"origin":f"{l.origin_name}, {l.origin_city}, {l.origin_state}","destination":f"{l.destination_name}, {l.destination_city}, {l.destination_state}","risk_score":float(l.risk_score),"risk_level":l.risk_level,"financial_exposure":float(l.financial_exposure),"late_minutes":max(0,int(((a.estimated_arrival or a.scheduled_time)-a.scheduled_time).total_seconds()/60))} for i,(a,l,c) in enumerate(rows)]
@app.get("/api/v1/logiroute/live-loads")
def live_routes(limit:int=Query(100,ge=1,le=250),db:Session=Depends(get_db)):
    rows=db.execute(select(RouteTelemetry,Load,Carrier,Appointment).join(Load,RouteTelemetry.load_id==Load.load_id).join(Carrier,Load.carrier_id==Carrier.carrier_id).join(Appointment,Appointment.load_id==Load.load_id).order_by(Load.risk_score.desc()).limit(limit)).all()
    return [{"load_id":l.load_id,"appointment_id":a.appointment_id,"carrier":c.carrier_name,"origin":f"{l.origin_city}, {l.origin_state}","destination":f"{l.destination_city}, {l.destination_state}","latitude":float(t.latitude),"longitude":float(t.longitude),"speed_mph":float(t.speed_mph),"distance_remaining_miles":float(t.distance_remaining_miles),"traffic_delay_minutes":t.traffic_delay_minutes,"weather_delay_minutes":t.weather_delay_minutes,"route_status":t.route_status,"current_location":t.current_location,"next_waypoint":t.next_waypoint,"last_ping":t.recorded_at,"scheduled_time":a.scheduled_time,"live_eta":a.estimated_arrival,"late_minutes":max(0,int(((a.estimated_arrival or a.scheduled_time)-a.scheduled_time).total_seconds()/60)),"risk_level":l.risk_level,"risk_score":float(l.risk_score),"root_cause":l.root_cause} for t,l,c,a in rows]
@app.get("/api/v1/analytics")
def analytics(db:Session=Depends(get_db)):
    appointments=db.execute(select(Appointment)).scalars().all(); loads=db.execute(select(Load)).scalars().all(); telemetry=db.execute(select(RouteTelemetry)).scalars().all()
    total=len(appointments) or 1; expected=sum(1 for a in appointments if a.status=="expected_late"); critical=sum(1 for l in loads if l.risk_level=="Critical")
    return {"total_appointments":len(appointments),"expected_late":expected,"expected_late_pct":round(expected*100/total,1),"critical_loads":critical,"average_risk_score":round(sum(float(l.risk_score) for l in loads)/(len(loads) or 1),1),"total_exposure":sum(float(l.financial_exposure) for l in loads),"average_traffic_delay":round(sum(t.traffic_delay_minutes for t in telemetry)/(len(telemetry) or 1),1),"route_status_distribution":{key:sum(1 for t in telemetry if t.route_status==key) for key in ['on_route','delayed','weather_watch','major_disruption','arriving']},"risk_distribution":{key:sum(1 for l in loads if l.risk_level==key) for key in ['Low','Medium','High','Critical']}}
@app.get("/api/v1/activity")
def activity(db:Session=Depends(get_db)):return db.execute(select(ActivityLog).order_by(ActivityLog.created_at.desc()).limit(50)).scalars().all()
@app.get("/api/v1/appointments/{appointment_id}/workspace")
def appointment_workspace(appointment_id:str,db:Session=Depends(get_db)):
    a=db.get(Appointment,appointment_id)
    if not a:raise HTTPException(404,"Appointment not found")
    l=db.get(Load,a.load_id); route=db.execute(select(RouteTelemetry).where(RouteTelemetry.load_id==a.load_id).order_by(RouteTelemetry.recorded_at.desc())).scalars().first(); recs=db.execute(select(Recommendation).where(Recommendation.appointment_id==appointment_id)).scalars().all()
    base=a.scheduled_time
    events=[{"label":"Appointment scheduled","time":base,"status":"complete"},{"label":"Live route ETA updated","time":a.estimated_arrival,"status":"live"},{"label":"Gate check-in","time":a.actual_arrival,"status":"complete" if a.actual_arrival else "pending"},{"label":"Dock assignment","time":base,"status":"complete" if a.dock_id else "pending"},{"label":"Load / unload start","time":None,"status":"pending"},{"label":"Load / unload end","time":None,"status":"pending"},{"label":"Dispatch / departure","time":None,"status":"pending"}]
    impacted=db.execute(select(Appointment).where(Appointment.facility_id==a.facility_id,Appointment.scheduled_time>a.scheduled_time).order_by(Appointment.scheduled_time).limit(3)).scalars().all()
    return {"appointment_id":a.appointment_id,"timeline":events,"risk_signals":[{"label":"Live route delay","value":max(0,int(((a.estimated_arrival or base)-base).total_seconds()/60)),"unit":"min"},{"label":"Turn risk score","value":float(l.risk_score),"unit":"/100"},{"label":"Financial exposure","value":float(l.financial_exposure),"unit":"USD"},{"label":"Dock utilization","value":92 if a.dock_id=='D-04' else 61,"unit":"%"}],"route":{"current_location":route.current_location if route else None,"speed_mph":float(route.speed_mph) if route else None,"distance_remaining_miles":float(route.distance_remaining_miles) if route else None},"recommendations":[{"recommendation_id":r.recommendation_id,"title":r.title,"status":r.status,"confidence":float(r.confidence)} for r in recs],"impacted_appointments":[{"appointment_id":x.appointment_id,"scheduled_time":x.scheduled_time,"dock_id":x.dock_id,"impact_minutes":12+(i*9)} for i,x in enumerate(impacted)]}
@app.get("/api/v1/missions")
def missions(db:Session=Depends(get_db)):
    rows=db.execute(select(Appointment,Load).join(Load,Appointment.load_id==Load.load_id).order_by(Load.risk_score.desc()).limit(8)).all()
    return [{"mission_id":f"MIS-{i+1:03d}","title":("Recover projected SLA miss" if l.risk_level in ['Critical','High'] else "Prevent dock congestion"),"appointment_id":a.appointment_id,"priority":l.risk_level,"owner":"Shift Operations","status":"open" if i<5 else "monitoring","due_minutes":15+i*6,"objective":f"Protect {1+i%3} downstream turns and reduce ${float(l.financial_exposure):,.0f} exposure."} for i,(a,l) in enumerate(rows)]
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
def carriers(db:Session=Depends(get_db)):return db.execute(select(Carrier).order_by(Carrier.reliability_score.desc())).scalars().all()
@app.get("/api/v1/alerts")
def alerts(unacknowledged_only:bool=False,db:Session=Depends(get_db)):
    q=select(Alert).order_by(Alert.created_at.desc())
    if unacknowledged_only:q=q.where(Alert.acknowledged.is_(False))
    return db.execute(q).scalars().all()
@app.patch("/api/v1/alerts/{alert_id}/acknowledge")
def acknowledge(alert_id:str,db:Session=Depends(get_db)):
    alert=db.get(Alert,alert_id)
    if not alert:raise HTTPException(404,"Alert not found")
    alert.acknowledged=True;db.add(ActivityLog(entity_type="alert",entity_id=alert_id,action="acknowledged",details={}));db.commit();return {"message":"Alert acknowledged"}
@app.get("/api/v1/recommendations")
def recommendations(status:str|None=None,db:Session=Depends(get_db)):
    q=select(Recommendation).order_by(Recommendation.confidence.desc())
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
    result=what_if(db,payload.appointment_id,payload.target_dock_id,payload.arrival_adjustment_minutes,payload.service_time_reduction_minutes)
    if result is None:raise HTTPException(404,"Appointment not found")
    return result
@app.get("/api/v1/operations-brief")
def brief(db:Session=Depends(get_db)):
    s=summary(db); top=db.execute(select(Load).order_by(Load.risk_score.desc()).limit(1)).scalar_one_or_none()
    return {"generated_at":datetime.now(timezone.utc),"headline":f"Network health is {s['network_health']} with {s['at_risk']} priority operations.","summary":f"{s['active_loads']} active loads are being monitored. Current financial exposure is ${s['total_exposure']:,.0f}, with ${s['recovery_potential']:,.0f} available through recommended actions.","priority":f"Resolve {top.load_id}: {top.root_cause}. Exposure is ${float(top.financial_exposure):,.0f}." if top else "No critical risk.","next_action":"Review and approve the highest-confidence recovery recommendation."}
