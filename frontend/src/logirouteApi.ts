import type { RouteLoad } from "./api";

const API = import.meta.env.VITE_API_URL || "http://localhost:8105/api/v1";

async function request<T>(path: string, options?: RequestInit): Promise<T> {
    const response = await fetch(`${API}${path}`, {
        headers: { "Content-Type": "application/json" },
        ...options,
    });
    if (!response.ok) {
        throw new Error((await response.text()) || `Request failed: ${response.status}`);
    }
    return response.json();
}

export type LogiRouteBreadcrumbPoint = {
    latitude: number;
    longitude: number;
    recorded_at: string;
    speed_mph: number;
    route_status: string;
};

export type LogiRouteEtaHistoryPoint = {
    recorded_at: string;
    eta: string;
    traffic_delay_minutes: number;
    weather_delay_minutes: number;
    distance_remaining_miles: number;
};

export type LogiRouteEvent = {
    type: string;
    severity: string;
    title: string;
    recorded_at: string;
    latitude: number;
    longitude: number;
    detail: string;
};

export type LogiRouteAlternative = {
    mode: string;
    label: string;
    description: string;
    distance_miles: number;
    travel_minutes: number;
    eta: string;
    late_minutes: number;
    estimated_cost_usd: number;
    composite_score: number;
    eta_confidence: number;
    delta_minutes_vs_current: number;
    minutes_saved_vs_current: number;
    is_recommended: boolean;
    recommended_mode: string;
    recommended_label: string;
    recommendation_reason: string;
};

export type LogiRouteWhatIfResult = LogiRouteAlternative & {
    load_id: string;
    late_minutes_reduced: number;
    cost_delta_vs_current_usd: number;
    estimated_cost_avoided: number;
    verdict: "recommended" | "keep_current" | "worse_than_current" | "no_material_change" | "improves_but_not_best";
    modeled: boolean;
    note: string;
};

export type LogiRouteIntelligence = {
    load_id: string;
    appointment_id: string;
    facility_id: string;
    facility_name: string;
    carrier: string;
    origin: string;
    destination: string;
    route_progress_pct: number;
    total_distance_miles: number;
    distance_remaining_miles: number;
    drive_time_remaining_minutes: number | null;
    live_eta: string;
    scheduled_time: string;
    canonical_late_minutes: number;
    eta_source: string;
    eta_drift_minutes: number;
    eta_confidence: number;
    geofence: {
        radius_miles: number;
        distance_to_facility_miles: number;
        inside: boolean;
        automatic_arrival_eligible: boolean;
        facility_latitude: number;
        facility_longitude: number;
    };
    dwell: { active: boolean; minutes: number; severity: string };
    route_deviation: {
        detected: boolean;
        miles_away_from_progress: number;
        reason: string;
    };
    speed_anomaly: boolean;
    hos: {
        modeled: boolean;
        drive_minutes_used: number;
        drive_minutes_remaining: number;
        risk: string;
    };
    breadcrumb: LogiRouteBreadcrumbPoint[];
    eta_history: LogiRouteEtaHistoryPoint[];
    events: LogiRouteEvent[];
    alerts: { type: string; severity: string; title: string; detail: string }[];
    route_update_policy: {
        interval_minutes: number;
        last_evaluated_at: string | null;
        next_evaluation_at: string | null;
        cycle_due_now: boolean;
    };
    cost_intelligence: {
        planned_cost_usd: number;
        current_estimated_cost_usd: number;
        actual_cost_usd: number | null;
        cost_variance_usd: number;
        cost_variance_pct: number;
        planned_distance_miles: number;
        current_estimated_distance_miles: number;
        components: {
            fuel_usd: number;
            toll_usd: number;
            driver_usd: number;
            maintenance_usd: number;
            detention_usd: number;
            load_factor_usd: number;
        };
    };
    deviation_management: {
        event_id: number | null;
        status: string;
        classification: string;
        deviation_miles: number;
        additional_minutes: number;
        additional_cost_usd: number;
        probable_reason: string | null;
        reason_code: string | null;
        reason_note: string | null;
        reason_reported_by: string | null;
        reason_reported_at: string | null;
        reason_required: boolean;
    };
    approval_workflow: {
        approval_id: number | null;
        required: boolean;
        status: string;
        reason: string | null;
        requested_cost_impact_usd: number;
        requested_at: string | null;
        decided_by: string | null;
        decided_at: string | null;
    };
    audit_trail: {
        audit_id: number;
        event_type: string;
        created_at: string;
        detail: Record<string, unknown> | null;
    }[];
    alternative_routes: LogiRouteAlternative[];
    route_recommendation: {
        mode: string;
        label: string;
        reason: string;
    };
    dock_orchestration: {
        assigned_dock: string | null;
        conflict_count: number;
        network_convergence_count: number;
        conflicts: {
            appointment_id: string;
            dock_id: string | null;
            scheduled_time: string;
            estimated_arrival: string | null;
            status: string;
        }[];
        recommended_dock: string | null;
        recommended_dock_utilization: number | null;
        recommendation: string;
    };
    arrival_sequence: {
        rank: number;
        appointment_id: string;
        load_id: string;
        carrier: string;
        eta: string;
        dock_id: string | null;
        risk_level: string;
        risk_score: number;
        selected: boolean;
    }[];
    root_cause: string | null;
    risk_level: string;
    risk_score: number;
    financial_exposure: number;
    last_ping: string | null;
};

export type LogiRouteNetworkIntelligence = {
    facility_id: string;
    tracked_loads: number;
    inside_geofence: number;
    low_speed_or_stopped: number;
    eta_accuracy: {
        sample_size: number;
        mae_minutes: number | null;
        within_10_minutes_pct: number | null;
        label: string;
    };
    lanes: {
        origin: string;
        loads: number;
        average_risk_score: number;
        average_distance_miles: number;
    }[];
};

export const logiRouteApi = {
    intelligence: (loadId: string) =>
        request<LogiRouteIntelligence>(`/logiroute/intelligence/${encodeURIComponent(loadId)}`),

    network: (facilityId: string) =>
        request<LogiRouteNetworkIntelligence>(
            `/logiroute/network-intelligence?facility_id=${encodeURIComponent(facilityId)}`
        ),

    whatIf: (loadId: string, routeMode: string) =>
        request<LogiRouteWhatIfResult>("/logiroute/route-what-if", {
            method: "POST",
            body: JSON.stringify({ load_id: loadId, route_mode: routeMode }),
        }),

    copilot: (loadId: string, question: string) =>
        request<{
            answer: string;
            load_id: string;
            generated_at: string;
            suggested_questions: string[];
        }>("/logiroute/copilot", {
            method: "POST",
            body: JSON.stringify({ load_id: loadId, question }),
        }),

    submitDeviationReason: (
        eventId: number,
        payload: { reason_code: string; reason_note?: string; reported_by?: string }
    ) =>
        request<{
            event_id: number;
            status: string;
            classification: string;
            reason_code: string;
        }>(`/logiroute/deviations/${eventId}/reason`, {
            method: "POST",
            body: JSON.stringify(payload),
        }),

    decideApproval: (
        approvalId: number,
        payload: { decision: "approved" | "rejected" | "needs_info"; decided_by?: string; decision_note?: string }
    ) =>
        request<{
            approval_id: number;
            status: string;
            decided_by: string;
            decided_at: string;
        }>(`/logiroute/approvals/${approvalId}`, {
            method: "PATCH",
            body: JSON.stringify(payload),
        }),
};

export type { RouteLoad };
