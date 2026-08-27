from datetime import datetime
from pydantic import BaseModel, Field

class DecisionRequest(BaseModel): decision:str
class WhatIfRequest(BaseModel):
    appointment_id:str
    target_dock_id:str|None=None
    arrival_adjustment_minutes:int=0
    service_time_reduction_minutes:int=0
    extra_loaders:int=0
    extra_forklifts:int=0
    pre_stage_products:bool=False
class APIMessage(BaseModel): message:str
class CopilotRequest(BaseModel): question:str; appointment_id:str|None=None
class DashboardSummary(BaseModel): network_health:int; active_loads:int; in_transit:int; at_facility:int; at_risk:int; critical:int; high:int; total_exposure:float; on_time_performance:float; recovery_potential:float; actions_available:int

class ShipmentItem(BaseModel):
    product_name:str
    sku:str|None=None
    quantity:int=1
    pallets:int=0
    weight_lbs:float=0

class AppointmentCreateRequest(BaseModel):
    appointment_id:str|None=None
    load_id:str|None=None
    facility_id:str="FAC001"
    dock_id:str|None=None
    scheduled_time:datetime
    estimated_arrival:datetime|None=None
    carrier_id:str="CAR001"
    customer_name:str="New Customer"
    appointment_type:str="Inbound"
    load_type:str="Live Load"
    trailer_number:str|None=None
    priority:int=3
    sla_minutes:int=120
    predicted_duration_minutes:int=30
    detention_cost_per_hour:float=100
    pallet_count:int=0
    sku_count:int=0
    total_weight_lbs:float=0
    origin_name:str="Origin Facility"
    origin_city:str="Atlanta"
    origin_state:str="GA"
    destination_name:str="Atlanta Distribution Center"
    destination_city:str="Atlanta"
    destination_state:str="GA"
    driver_name:str|None=None
    driver_license:str|None=None
    driver_license_state:str|None=None
    driver_phone:str|None=None
    tractor_number:str|None=None
    shipment_items:list[ShipmentItem]=Field(default_factory=list)

class AppointmentEditRequest(BaseModel):
    customer_name:str|None=None
    facility_id:str|None=None
    carrier_id:str|None=None
    dock_id:str|None=None
    appointment_type:str|None=None
    load_type:str|None=None
    trailer_number:str|None=None
    priority:int|None=None
    sla_minutes:int|None=None
    predicted_duration_minutes:int|None=None
    detention_cost_per_hour:float|None=None
    pallet_count:int|None=None
    sku_count:int|None=None
    total_weight_lbs:float|None=None
    driver_name:str|None=None
    driver_license:str|None=None
    driver_license_state:str|None=None
    driver_phone:str|None=None
    tractor_number:str|None=None
    shipment_items:list[ShipmentItem]|None=None

class AppointmentRescheduleRequest(BaseModel):
    scheduled_time:datetime
    estimated_arrival:datetime|None=None
    reason:str

class LifecycleRequest(BaseModel):
    status:str|None=None

class MissionExecutionRequest(BaseModel):
    action:str="execute"
