const API=import.meta.env.VITE_API_URL||"http://localhost:8105/api/v1";
async function request<T>(path:string,options?:RequestInit):Promise<T>{const response=await fetch(`${API}${path}`,{headers:{"Content-Type":"application/json"},...options});if(!response.ok)throw new Error((await response.text())||`Request failed: ${response.status}`);return response.json()}
const qp=(facilityId?:string)=>facilityId?`?facility_id=${encodeURIComponent(facilityId)}`:"";
const qpa=(facilityId?:string,extra?:string)=>{const p=new URLSearchParams();if(facilityId)p.set("facility_id",facilityId);if(extra)for(const [k,v] of new URLSearchParams(extra))p.set(k,v);const q=p.toString();return q?`?${q}`:""};
export const api={
 facilities:()=>request<Facility[]>("/facilities"),
 summary:(facilityId?:string)=>request<Summary>(`/dashboard/summary${qp(facilityId)}`),
 risks:(facilityId?:string)=>request<Risk[]>(`/risks${qpa(facilityId,"limit=100")}`),
 appointments:(facilityId?:string)=>request<Appointment[]>(`/appointments${qp(facilityId)}`),
 workspace:(id:string)=>request<Workspace>(`/appointments/${id}/workspace`),
 docks:(facilityId?:string)=>request<Dock[]>(`/docks${qp(facilityId)}`),
 recommendations:(facilityId?:string)=>request<Recommendation[]>(`/recommendations${qp(facilityId)}`),
 carriers:(facilityId?:string)=>request<Carrier[]>(`/carriers${qp(facilityId)}`),
 alerts:(facilityId?:string)=>request<Alert[]>(`/alerts${qp(facilityId)}`),
 routes:(facilityId?:string)=>request<RouteLoad[]>(`/logiroute/live-loads${qp(facilityId)}`),
 analytics:(facilityId?:string)=>request<Analytics>(`/analytics${qp(facilityId)}`),
 missions:(facilityId?:string)=>request<Mission[]>(`/missions${qp(facilityId)}`),
 copilot:(question:string,appointment_id?:string)=>request<CopilotResponse>("/copilot/query",{method:"POST",body:JSON.stringify({question,appointment_id})}),
 brief:(facilityId?:string)=>request<Brief>(`/operations-brief${qp(facilityId)}`),
 decide:(id:string,decision:string)=>request(`/recommendations/${id}/decision`,{method:"PATCH",body:JSON.stringify({decision})}),
 acknowledge:(id:string)=>request(`/alerts/${id}/acknowledge`,{method:"PATCH"}),
 simulate:(appointment_id:string,target_dock_id:string)=>request<Simulation>("/what-if",{method:"POST",body:JSON.stringify({appointment_id,target_dock_id,service_time_reduction_minutes:14})})
};
export type Facility={facility_id:string;facility_name:string;city?:string|null;state?:string|null;active?:boolean};
export type Summary={network_health:number;active_loads:number;in_transit:number;at_facility:number;at_risk:number;critical:number;high:number;total_exposure:number;on_time_performance:number;recovery_potential:number;actions_available:number};
export type Risk={appointment_id:string;load_id:string;origin:string;destination:string;carrier:string;scheduled_time:string;estimated_arrival:string;risk_score:number;risk_level:string;root_cause:string;financial_exposure:number;status:string};
export type Appointment={appointment_id:string;load_id:string;facility_id:string;dock_id:string;scheduled_time:string;estimated_arrival:string;actual_arrival:string|null;status:string;sla_minutes:number;predicted_duration_minutes:number;detention_cost_per_hour:number;carrier:string;customer:string;appointment_type:string;pallet_count:number;sku_count?:number;priority?:number;load_type?:string;trailer_number?:string|null;original_scheduled_time?:string|null;reschedule_count?:number;edit_count?:number;origin:string;destination:string;risk_score:number;risk_level:string;financial_exposure:number;late_minutes:number};
export type Dock={dock_id:string;dock_name:string;status:string;utilization_pct:number;available_at:string};
export type Recommendation={recommendation_id:string;appointment_id:string;title:string;rationale:string;action_type:string;target_dock_id:string;delay_recovered_minutes:number;cost_avoided:number;loads_protected:number;confidence:number;status:string};
export type Carrier={carrier_id:string;carrier_name:string;reliability_score:number;on_time_pct:number;total_loads:number};
export type Alert={alert_id:string;appointment_id:string;severity:string;title:string;message:string;acknowledged:boolean;created_at:string};
export type RouteLoad={load_id:string;appointment_id:string;carrier:string;origin:string;destination:string;latitude:number;longitude:number;speed_mph:number;distance_remaining_miles:number;traffic_delay_minutes:number;weather_delay_minutes:number;route_status:string;current_location:string;next_waypoint:string;last_ping:string;scheduled_time:string;live_eta:string;late_minutes:number;risk_level:string;risk_score:number;root_cause:string};
export type Analytics={total_appointments:number;expected_late:number;expected_late_pct:number;critical_loads:number;average_risk_score:number;total_exposure:number;average_traffic_delay:number;route_status_distribution:Record<string,number>;risk_distribution:Record<string,number>};
export type Workspace={appointment_id:string;timeline:{label:string;time:string|null;status:string}[];risk_signals:{label:string;value:number;unit:string}[];route:{current_location:string|null;speed_mph:number|null;distance_remaining_miles:number|null};recommendations:{recommendation_id:string;title:string;status:string;confidence:number}[];impacted_appointments:{appointment_id:string;scheduled_time:string;dock_id:string;impact_minutes:number}[]};
export type Mission={mission_id:string;title:string;appointment_id:string;priority:string;owner:string;status:string;due_minutes:number;objective:string};
export type CopilotResponse={answer:string;suggested_actions:string[];generated_at:string};
export type Brief={headline:string;summary:string;priority:string;next_action:string};export type Simulation={recovered_minutes:number;remaining_delay_minutes:number;sla_recovery_probability:number;estimated_cost_avoided:number;recommendation:string};

export type ReferenceData={facilities:{id:string;label:string}[];docks:{id:string;label:string;facility_id:string}[];carriers:{id:string;label:string}[]};
export type ShipmentItem={product_name:string;sku?:string;quantity:number;pallets:number;weight_lbs:number};
export type AppointmentDetails={appointment_id:string;load_id:string;change_status:string;status:string;priority:number;facility:string;dock:string|null;appointment_type:string|null;load_type:string|null;scheduled_time:string;original_scheduled_time:string|null;estimated_arrival:string|null;actual_arrival:string|null;server_time?:string;sla_deadline?:string;carrier:string;customer:string|null;trailer:string|null;pallet_count:number;sku_count:number;total_weight_lbs:number;driver:{name:string|null;license:string|null;state:string|null;phone:string|null;tractor:string|null;trailer:string|null};route:{origin_name:string|null;origin_city:string|null;origin_state:string|null;destination_name:string|null;destination_city:string|null;destination_state:string|null};shipment_items:ShipmentItem[];turn_time:{predicted_minutes:number;remaining_sla_minutes:number;sla_minutes:number;late_minutes:number;sla_miss_probability:number;sla_recovery_probability:number};event_history:{action:string;details:Record<string,unknown>;created_at:string}[];edit_count:number;reschedule_count:number;reschedule_reason:string|null};
export type AppointmentCreatePayload={appointment_id?:string;load_id?:string;facility_id:string;dock_id?:string|null;scheduled_time:string;estimated_arrival?:string|null;carrier_id:string;customer_name:string;appointment_type:string;load_type:string;trailer_number?:string|null;priority:number;sla_minutes:number;predicted_duration_minutes:number;detention_cost_per_hour:number;pallet_count:number;sku_count:number;total_weight_lbs:number;origin_name:string;origin_city:string;origin_state:string;destination_name:string;destination_city:string;destination_state:string;driver_name?:string|null;driver_license?:string|null;driver_license_state?:string|null;driver_phone?:string|null;tractor_number?:string|null;shipment_items:ShipmentItem[]};
export type AppointmentEditPayload=Partial<Omit<AppointmentCreatePayload,"appointment_id"|"load_id"|"scheduled_time"|"estimated_arrival"|"origin_name"|"origin_city"|"origin_state"|"destination_name"|"destination_city"|"destination_state">>;
export type TTMAnalytics={warehouse_health_score:number;actual_late_arrivals:number;expected_late_arrivals:number;sla_miss_probability:number;average_turn_minutes:number;predicted_missed_appointments:number;detention_exposure:number;recommendation_savings:number;recommendation_minutes_saved:number;accepted_actions:number;rejected_actions:number;pending_actions:number;customer_intelligence:{customer:string;appointments:number;expected_late:number}[];root_causes:{cause:string;count:number}[];carrier_intelligence:{carrier:string;reliability_score:number;on_time_pct:number;total_loads:number}[];model_health:{model:string;status:string;accuracy:number;drift:string}[];prediction_center:{category:string;value:number;confidence:number;trend:string;factor:string;mitigation:string}[]};

Object.assign(api,{
 referenceData:()=>request<ReferenceData>("/reference-data"),
 appointmentDetails:(id:string)=>request<AppointmentDetails>(`/appointments/${id}/details`),
 createAppointment:(payload:AppointmentCreatePayload)=>request<{appointment_id:string;load_id:string}>("/appointments",{method:"POST",body:JSON.stringify(payload)}),
 editAppointment:(id:string,payload:AppointmentEditPayload)=>request(`/appointments/${id}`,{method:"PATCH",body:JSON.stringify(payload)}),
 rescheduleAppointment:(id:string,payload:{scheduled_time:string;estimated_arrival?:string|null;reason:string})=>request(`/appointments/${id}/reschedule`,{method:"POST",body:JSON.stringify(payload)}),
 advanceAppointment:(id:string,status?:string)=>request(`/appointments/${id}/advance`,{method:"POST",body:JSON.stringify({status})}),
 executeMission:(id:string)=>request(`/missions/${id}/execute`,{method:"POST",body:JSON.stringify({action:"execute"})}),
 ttmAnalytics:(facilityId?:string)=>request<TTMAnalytics>(`/analytics/ttm-parity${qp(facilityId)}`),
 advancedSimulate:(payload:{appointment_id:string;target_dock_id?:string|null;arrival_adjustment_minutes:number;service_time_reduction_minutes:number;extra_loaders:number;extra_forklifts:number;pre_stage_products:boolean})=>request<Simulation>("/what-if",{method:"POST",body:JSON.stringify(payload)})
});

export type ExtendedApi=typeof api & {
 referenceData:()=>Promise<ReferenceData>;
 appointmentDetails:(id:string)=>Promise<AppointmentDetails>;
 createAppointment:(payload:AppointmentCreatePayload)=>Promise<{appointment_id:string;load_id:string}>;
 editAppointment:(id:string,payload:AppointmentEditPayload)=>Promise<unknown>;
 rescheduleAppointment:(id:string,payload:{scheduled_time:string;estimated_arrival?:string|null;reason:string})=>Promise<unknown>;
 advanceAppointment:(id:string,status?:string)=>Promise<unknown>;
 executeMission:(id:string)=>Promise<unknown>;
 ttmAnalytics:(facilityId?:string)=>Promise<TTMAnalytics>;
 advancedSimulate:(payload:{appointment_id:string;target_dock_id?:string|null;arrival_adjustment_minutes:number;service_time_reduction_minutes:number;extra_loaders:number;extra_forklifts:number;pre_stage_products:boolean})=>Promise<Simulation>;
};
export const ttmApi=api as ExtendedApi;
