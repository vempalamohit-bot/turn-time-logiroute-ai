from datetime import datetime
from decimal import Decimal
from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Integer, Numeric, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from .database import Base

class Facility(Base):
    __tablename__="facilities"
    facility_id:Mapped[str]=mapped_column(String(20),primary_key=True)
    facility_name:Mapped[str]=mapped_column(String(120)); city:Mapped[str|None]=mapped_column(String(60)); state:Mapped[str|None]=mapped_column(String(2))
class Dock(Base):
    __tablename__="docks"
    dock_id:Mapped[str]=mapped_column(String(20),primary_key=True); facility_id:Mapped[str]=mapped_column(ForeignKey("facilities.facility_id")); dock_name:Mapped[str]=mapped_column(String(60)); status:Mapped[str]=mapped_column(String(30)); utilization_pct:Mapped[Decimal]=mapped_column(Numeric(5,2)); available_at:Mapped[datetime|None]=mapped_column(DateTime(timezone=True))
class Carrier(Base):
    __tablename__="carriers"
    carrier_id:Mapped[str]=mapped_column(String(20),primary_key=True); carrier_name:Mapped[str]=mapped_column(String(120)); reliability_score:Mapped[Decimal]=mapped_column(Numeric(5,2)); on_time_pct:Mapped[Decimal]=mapped_column(Numeric(5,2)); total_loads:Mapped[int]=mapped_column(Integer)
class Load(Base):
    __tablename__="loads"
    load_id:Mapped[str]=mapped_column(String(20),primary_key=True); origin_name:Mapped[str|None]=mapped_column(String(120)); origin_city:Mapped[str|None]=mapped_column(String(60)); origin_state:Mapped[str|None]=mapped_column(String(2)); destination_name:Mapped[str|None]=mapped_column(String(120)); destination_city:Mapped[str|None]=mapped_column(String(60)); destination_state:Mapped[str|None]=mapped_column(String(2)); carrier_id:Mapped[str]=mapped_column(ForeignKey("carriers.carrier_id")); status:Mapped[str]=mapped_column(String(30)); planned_departure:Mapped[datetime|None]=mapped_column(DateTime(timezone=True)); actual_departure:Mapped[datetime|None]=mapped_column(DateTime(timezone=True)); estimated_arrival:Mapped[datetime|None]=mapped_column(DateTime(timezone=True)); distance_miles:Mapped[int|None]=mapped_column(Integer); risk_score:Mapped[Decimal]=mapped_column(Numeric(5,2)); risk_level:Mapped[str]=mapped_column(String(20)); root_cause:Mapped[str|None]=mapped_column(String(120)); financial_exposure:Mapped[Decimal]=mapped_column(Numeric(12,2))
class Appointment(Base):
    __tablename__="appointments"
    appointment_id:Mapped[str]=mapped_column(String(20),primary_key=True); load_id:Mapped[str]=mapped_column(ForeignKey("loads.load_id")); facility_id:Mapped[str]=mapped_column(ForeignKey("facilities.facility_id")); dock_id:Mapped[str|None]=mapped_column(ForeignKey("docks.dock_id")); scheduled_time:Mapped[datetime]=mapped_column(DateTime(timezone=True)); estimated_arrival:Mapped[datetime|None]=mapped_column(DateTime(timezone=True)); actual_arrival:Mapped[datetime|None]=mapped_column(DateTime(timezone=True)); status:Mapped[str]=mapped_column(String(30)); sla_minutes:Mapped[int]=mapped_column(Integer); predicted_duration_minutes:Mapped[int]=mapped_column(Integer); detention_cost_per_hour:Mapped[Decimal]=mapped_column(Numeric(10,2))
    customer_name:Mapped[str|None]=mapped_column(String(120),nullable=True); appointment_type:Mapped[str|None]=mapped_column(String(30),nullable=True); load_type:Mapped[str|None]=mapped_column(String(40),nullable=True); trailer_number:Mapped[str|None]=mapped_column(String(50),nullable=True); priority:Mapped[int]=mapped_column(Integer,default=3); pallet_count:Mapped[int]=mapped_column(Integer,default=0); sku_count:Mapped[int]=mapped_column(Integer,default=0); total_weight_lbs:Mapped[Decimal]=mapped_column(Numeric(12,2),default=0)
    driver_name:Mapped[str|None]=mapped_column(String(120),nullable=True); driver_license:Mapped[str|None]=mapped_column(String(60),nullable=True); driver_license_state:Mapped[str|None]=mapped_column(String(2),nullable=True); driver_phone:Mapped[str|None]=mapped_column(String(40),nullable=True); tractor_number:Mapped[str|None]=mapped_column(String(50),nullable=True)
    original_scheduled_time:Mapped[datetime|None]=mapped_column(DateTime(timezone=True),nullable=True); reschedule_count:Mapped[int]=mapped_column(Integer,default=0); edit_count:Mapped[int]=mapped_column(Integer,default=0); last_edited_at:Mapped[datetime|None]=mapped_column(DateTime(timezone=True),nullable=True); rescheduled_at:Mapped[datetime|None]=mapped_column(DateTime(timezone=True),nullable=True); reschedule_reason:Mapped[str|None]=mapped_column(Text,nullable=True); service_start:Mapped[datetime|None]=mapped_column(DateTime(timezone=True),nullable=True); service_end:Mapped[datetime|None]=mapped_column(DateTime(timezone=True),nullable=True); departed_at:Mapped[datetime|None]=mapped_column(DateTime(timezone=True),nullable=True); shipment_items:Mapped[list]=mapped_column(JSONB,default=list)
class Recommendation(Base):
    __tablename__="recommendations"
    recommendation_id:Mapped[str]=mapped_column(String(30),primary_key=True); appointment_id:Mapped[str]=mapped_column(ForeignKey("appointments.appointment_id")); title:Mapped[str]=mapped_column(String(180)); rationale:Mapped[str]=mapped_column(Text); action_type:Mapped[str]=mapped_column(String(50)); target_dock_id:Mapped[str|None]=mapped_column(String(20)); delay_recovered_minutes:Mapped[int]=mapped_column(Integer); cost_avoided:Mapped[Decimal]=mapped_column(Numeric(12,2)); loads_protected:Mapped[int]=mapped_column(Integer); confidence:Mapped[Decimal]=mapped_column(Numeric(5,2)); status:Mapped[str]=mapped_column(String(20)); created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now()); decided_at:Mapped[datetime|None]=mapped_column(DateTime(timezone=True))
class Alert(Base):
    __tablename__="alerts"
    alert_id:Mapped[str]=mapped_column(String(30),primary_key=True); appointment_id:Mapped[str]=mapped_column(ForeignKey("appointments.appointment_id")); severity:Mapped[str]=mapped_column(String(20)); title:Mapped[str]=mapped_column(String(160)); message:Mapped[str]=mapped_column(Text); acknowledged:Mapped[bool]=mapped_column(Boolean); created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())
class ActivityLog(Base):
    __tablename__="activity_log"
    activity_id:Mapped[int]=mapped_column(BigInteger,primary_key=True); entity_type:Mapped[str]=mapped_column(String(30)); entity_id:Mapped[str]=mapped_column(String(30)); action:Mapped[str]=mapped_column(String(50)); details:Mapped[dict|None]=mapped_column(JSONB); created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())
class RouteTelemetry(Base):
    __tablename__="route_telemetry"
    telemetry_id:Mapped[int]=mapped_column(BigInteger,primary_key=True); load_id:Mapped[str]=mapped_column(ForeignKey("loads.load_id")); latitude:Mapped[Decimal]=mapped_column(Numeric(9,6)); longitude:Mapped[Decimal]=mapped_column(Numeric(9,6)); speed_mph:Mapped[Decimal]=mapped_column(Numeric(6,2)); heading_degrees:Mapped[int]=mapped_column(Integer); distance_remaining_miles:Mapped[Decimal]=mapped_column(Numeric(8,2)); traffic_delay_minutes:Mapped[int]=mapped_column(Integer); weather_delay_minutes:Mapped[int]=mapped_column(Integer); route_status:Mapped[str]=mapped_column(String(30)); current_location:Mapped[str]=mapped_column(String(140)); next_waypoint:Mapped[str]=mapped_column(String(140)); recorded_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())

class LogiRouteCostSnapshot(Base):
    __tablename__="logiroute_cost_snapshots"
    snapshot_id:Mapped[int]=mapped_column(BigInteger,primary_key=True)
    load_id:Mapped[str]=mapped_column(ForeignKey("loads.load_id"),index=True)
    appointment_id:Mapped[str]=mapped_column(ForeignKey("appointments.appointment_id"),index=True)
    planned_distance_miles:Mapped[Decimal]=mapped_column(Numeric(10,2),default=0)
    current_estimated_distance_miles:Mapped[Decimal]=mapped_column(Numeric(10,2),default=0)
    planned_cost_usd:Mapped[Decimal]=mapped_column(Numeric(12,2),default=0)
    estimated_cost_usd:Mapped[Decimal]=mapped_column(Numeric(12,2),default=0)
    actual_cost_usd:Mapped[Decimal|None]=mapped_column(Numeric(12,2),nullable=True)
    cost_variance_usd:Mapped[Decimal]=mapped_column(Numeric(12,2),default=0)
    cost_variance_pct:Mapped[Decimal]=mapped_column(Numeric(7,2),default=0)
    fuel_cost_usd:Mapped[Decimal]=mapped_column(Numeric(12,2),default=0)
    toll_cost_usd:Mapped[Decimal]=mapped_column(Numeric(12,2),default=0)
    driver_cost_usd:Mapped[Decimal]=mapped_column(Numeric(12,2),default=0)
    maintenance_cost_usd:Mapped[Decimal]=mapped_column(Numeric(12,2),default=0)
    detention_cost_usd:Mapped[Decimal]=mapped_column(Numeric(12,2),default=0)
    load_factor_cost_usd:Mapped[Decimal]=mapped_column(Numeric(12,2),default=0)
    last_recalculated_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now(),index=True)

class LogiRouteDeviationEvent(Base):
    __tablename__="logiroute_deviation_events"
    event_id:Mapped[int]=mapped_column(BigInteger,primary_key=True)
    load_id:Mapped[str]=mapped_column(ForeignKey("loads.load_id"),index=True)
    appointment_id:Mapped[str]=mapped_column(ForeignKey("appointments.appointment_id"),index=True)
    detected_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now(),index=True)
    status:Mapped[str]=mapped_column(String(30),default="open")
    classification:Mapped[str]=mapped_column(String(60),default="unauthorized_unexplained_route_deviation")
    deviation_miles:Mapped[Decimal]=mapped_column(Numeric(8,2),default=0)
    additional_minutes:Mapped[int]=mapped_column(Integer,default=0)
    additional_cost_usd:Mapped[Decimal]=mapped_column(Numeric(12,2),default=0)
    probable_reason:Mapped[str|None]=mapped_column(String(80),nullable=True)
    reason_code:Mapped[str|None]=mapped_column(String(80),nullable=True)
    reason_note:Mapped[str|None]=mapped_column(Text,nullable=True)
    reason_reported_by:Mapped[str|None]=mapped_column(String(40),nullable=True)
    reason_reported_at:Mapped[datetime|None]=mapped_column(DateTime(timezone=True),nullable=True)
    approved_by:Mapped[str|None]=mapped_column(String(120),nullable=True)
    approved_at:Mapped[datetime|None]=mapped_column(DateTime(timezone=True),nullable=True)

class LogiRouteApprovalWorkflow(Base):
    __tablename__="logiroute_approval_workflows"
    approval_id:Mapped[int]=mapped_column(BigInteger,primary_key=True)
    load_id:Mapped[str]=mapped_column(ForeignKey("loads.load_id"),index=True)
    appointment_id:Mapped[str]=mapped_column(ForeignKey("appointments.appointment_id"),index=True)
    deviation_event_id:Mapped[int|None]=mapped_column(ForeignKey("logiroute_deviation_events.event_id"),nullable=True,index=True)
    status:Mapped[str]=mapped_column(String(30),default="pending",index=True)
    required:Mapped[bool]=mapped_column(Boolean,default=False)
    reason:Mapped[str]=mapped_column(Text)
    requested_cost_impact_usd:Mapped[Decimal]=mapped_column(Numeric(12,2),default=0)
    requested_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now(),index=True)
    decided_by:Mapped[str|None]=mapped_column(String(120),nullable=True)
    decided_at:Mapped[datetime|None]=mapped_column(DateTime(timezone=True),nullable=True)
    decision_note:Mapped[str|None]=mapped_column(Text,nullable=True)

class LogiRouteAuditEvent(Base):
    __tablename__="logiroute_audit_events"
    audit_id:Mapped[int]=mapped_column(BigInteger,primary_key=True)
    load_id:Mapped[str]=mapped_column(ForeignKey("loads.load_id"),index=True)
    appointment_id:Mapped[str]=mapped_column(ForeignKey("appointments.appointment_id"),index=True)
    event_type:Mapped[str]=mapped_column(String(60),index=True)
    detail:Mapped[dict|None]=mapped_column(JSONB)
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now(),index=True)
