from datetime import datetime
from pydantic import BaseModel

class DecisionRequest(BaseModel): decision:str
class WhatIfRequest(BaseModel): appointment_id:str; target_dock_id:str|None=None; arrival_adjustment_minutes:int=0; service_time_reduction_minutes:int=0
class APIMessage(BaseModel): message:str
class CopilotRequest(BaseModel): question:str; appointment_id:str|None=None
class DashboardSummary(BaseModel): network_health:int; active_loads:int; in_transit:int; at_facility:int; at_risk:int; critical:int; high:int; total_exposure:float; on_time_performance:float; recovery_potential:float; actions_available:int
