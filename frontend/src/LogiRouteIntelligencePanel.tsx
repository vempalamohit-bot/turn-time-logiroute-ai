import { useMemo, useState } from "react";
import {
    logiRouteApi,
    type LogiRouteIntelligence,
    type LogiRouteNetworkIntelligence,
    type LogiRouteWhatIfResult,
} from "./logirouteApi";

const money = (value: number) =>
    new Intl.NumberFormat("en-US", {
        style: "currency",
        currency: "USD",
        maximumFractionDigits: 0,
    }).format(value);

const shortTime = (value: string) =>
    new Date(value).toLocaleTimeString([], {
        hour: "numeric",
        minute: "2-digit",
    });

export default function LogiRouteIntelligencePanel({
    intelligence,
    network,
}: {
    intelligence: LogiRouteIntelligence | null;
    network: LogiRouteNetworkIntelligence | null;
}) {
    const [tab, setTab] = useState<"trip" | "risk" | "cost" | "dock" | "analytics" | "ai">("trip");
    const [whatIf, setWhatIf] = useState<LogiRouteWhatIfResult | null>(null);
    const [whatIfBusy, setWhatIfBusy] = useState<string | null>(null);
    const [question, setQuestion] = useState("Why is this truck at risk?");
    const [answer, setAnswer] = useState("");
    const [copilotBusy, setCopilotBusy] = useState(false);
    const [reasonCode, setReasonCode] = useState("traffic");
    const [reasonNote, setReasonNote] = useState("");
    const [reasonBusy, setReasonBusy] = useState(false);
    const [approvalBusy, setApprovalBusy] = useState(false);
    const [approvalNote, setApprovalNote] = useState("");

    const selectedSequence = useMemo(
        () => intelligence?.arrival_sequence.find(x => x.selected),
        [intelligence]
    );

    if (!intelligence) {
        return (
            <section className="lr-ai-panel lr-ai-loading">
                Loading route intelligence…
            </section>
        );
    }

    async function runWhatIf(mode: string) {
        setWhatIfBusy(mode);
        try {
            setWhatIf(await logiRouteApi.whatIf(intelligence!.load_id, mode));
        } finally {
            setWhatIfBusy(null);
        }
    }

    async function askCopilot(prompt = question) {
        if (!prompt.trim()) return;
        setQuestion(prompt);
        setCopilotBusy(true);
        try {
            const result = await logiRouteApi.copilot(intelligence!.load_id, prompt);
            setAnswer(result.answer);
        } finally {
            setCopilotBusy(false);
        }
    }

    async function submitReason() {
        if (!intelligence?.deviation_management.event_id) return;
        setReasonBusy(true);
        try {
            await logiRouteApi.submitDeviationReason(intelligence!.deviation_management.event_id, {
                reason_code: reasonCode,
                reason_note: reasonNote || undefined,
                reported_by: "dispatcher",
            });
        } finally {
            setReasonBusy(false);
        }
    }

    async function decideApproval(decision: "approved" | "rejected" | "needs_info") {
        if (!intelligence?.approval_workflow.approval_id) return;
        setApprovalBusy(true);
        try {
            await logiRouteApi.decideApproval(intelligence!.approval_workflow.approval_id, {
                decision,
                decided_by: "operations_manager",
                decision_note: approvalNote || undefined,
            });
        } finally {
            setApprovalBusy(false);
        }
    }

    return (
        <section className="lr-ai-panel">
            <div className="lr-ai-tabs" role="tablist" aria-label="LogiRoute intelligence">
                {[
                    ["trip", "Trip"],
                    ["risk", "Risk & events"],
                    ["cost", "Cost & approvals"],
                    ["dock", "Dock orchestration"],
                    ["analytics", "Lane analytics"],
                    ["ai", "AI Copilot"],
                ].map(([key, label]) => (
                    <button
                        type="button"
                        key={key}
                        className={tab === key ? "active" : ""}
                        onClick={() => setTab(key as typeof tab)}
                    >
                        {label}
                    </button>
                ))}
            </div>

            {tab === "trip" && (
                <div className="lr-ai-content">
                    <div className="lr-stat-grid">
                        <span><small>Route progress</small><b>{intelligence.route_progress_pct}%</b></span>
                        <span><small>Distance remaining</small><b>{intelligence.distance_remaining_miles} mi</b></span>
                        <span><small>Drive time</small><b>{intelligence.drive_time_remaining_minutes ?? "—"} min</b></span>
                        <span><small>ETA confidence</small><b>{Math.round(intelligence.eta_confidence * 100)}%</b></span>
                        <span><small>ETA drift</small><b className={intelligence.eta_drift_minutes > 10 ? "danger" : ""}>{intelligence.eta_drift_minutes >= 0 ? "+" : ""}{intelligence.eta_drift_minutes} min</b></span>
                        <span><small>Geofence</small><b>{intelligence.geofence.inside ? "Inside" : `${intelligence.geofence.distance_to_facility_miles} mi away`}</b></span>
                    </div>

                    <div className="lr-progress">
                        <i><em style={{ width: `${intelligence.route_progress_pct}%` }} /></i>
                        <span>{intelligence.origin}</span>
                        <span>{intelligence.destination}</span>
                    </div>

                    <h3>ETA drift history</h3>
                    <div className="lr-eta-history">
                        {intelligence.eta_history.slice(-8).map(point => (
                            <span key={point.recorded_at}>
                                <small>{shortTime(point.recorded_at)}</small>
                                <b>{shortTime(point.eta)}</b>
                                <em>{point.distance_remaining_miles} mi</em>
                            </span>
                        ))}
                    </div>

                    <div className="lr-route-decision">
                        <small>ROUTE DECISION</small>
                        <b>{intelligence.route_recommendation.label}</b>
                        <span>{intelligence.route_recommendation.reason}</span>
                    </div>

                    <h3>Modeled route alternatives</h3>
                    <div className="lr-alternatives">
                        {intelligence.alternative_routes.map(route => (
                            <article key={route.mode} className={route.is_recommended ? "recommended" : ""}>
                                <div>
                                    <b>
                                        {route.label}
                                        {route.is_recommended && (
                                            <em className="lr-recommended-badge">
                                                {route.mode === "current" ? "KEEP CURRENT" : "RECOMMENDED"}
                                            </em>
                                        )}
                                    </b>
                                    <small>{route.description}</small>
                                </div>
                                <dl>
                                    <span><small>ETA</small><b>{shortTime(route.eta)}</b></span>
                                    <span><small>Travel</small><b>{route.travel_minutes} min</b></span>
                                    <span><small>Late</small><b>{route.late_minutes} min</b></span>
                                    <span><small>Trip cost</small><b>{money(route.estimated_cost_usd)}</b></span>
                                </dl>
                                <small className={route.delta_minutes_vs_current > 0 ? "danger" : "green-text"}>
                                    {route.mode === "current"
                                        ? "Canonical live route baseline"
                                        : route.delta_minutes_vs_current < 0
                                            ? `${Math.abs(route.delta_minutes_vs_current)} min faster than current`
                                            : route.delta_minutes_vs_current > 0
                                                ? `${route.delta_minutes_vs_current} min slower than current`
                                                : "No material ETA change"}
                                </small>
                                <button
                                    type="button"
                                    disabled={whatIfBusy !== null}
                                    onClick={() => runWhatIf(route.mode)}
                                >
                                    {whatIfBusy === route.mode ? "Modeling…" : "Run What-If"}
                                </button>
                            </article>
                        ))}
                    </div>

                    {whatIf && (
                        <div className={`lr-whatif-result ${whatIf.verdict}`}>
                            <b>
                                {whatIf.verdict === "worse_than_current"
                                    ? `${whatIf.label}: not recommended`
                                    : whatIf.verdict === "keep_current"
                                        ? "Keep current route"
                                        : `${whatIf.label} scenario`}
                            </b>
                            <span>
                                {whatIf.delta_minutes_vs_current < 0
                                    ? `${Math.abs(whatIf.delta_minutes_vs_current)} min faster`
                                    : whatIf.delta_minutes_vs_current > 0
                                        ? `${whatIf.delta_minutes_vs_current} min slower`
                                        : "No ETA change"}
                                {" · "}
                                {whatIf.late_minutes_reduced} late min reduced
                                {" · "}
                                {whatIf.cost_delta_vs_current_usd > 0 ? `+${money(whatIf.cost_delta_vs_current_usd)} cost` : `${money(whatIf.estimated_cost_avoided)} modeled cost avoided`}
                            </span>
                            <small>
                                Recommended decision: {whatIf.recommended_label}.{" "}
                                {whatIf.recommendation_reason}
                            </small>
                            <small>{whatIf.note}</small>
                        </div>
                    )}
                </div>
            )}

            {tab === "risk" && (
                <div className="lr-ai-content">
                    <div className="lr-stat-grid">
                        <span><small>Route deviation</small><b>{intelligence.route_deviation.detected ? "Detected" : "Normal"}</b></span>
                        <span><small>Dwell</small><b>{intelligence.dwell.active ? `${intelligence.dwell.minutes} min` : "None"}</b></span>
                        <span><small>Speed anomaly</small><b>{intelligence.speed_anomaly ? "Detected" : "Normal"}</b></span>
                        <span><small>HOS risk</small><b>{intelligence.hos.risk}</b></span>
                        <span><small>HOS remaining</small><b>{intelligence.hos.drive_minutes_remaining} min</b></span>
                        <span><small>Financial exposure</small><b>{money(intelligence.financial_exposure)}</b></span>
                    </div>

                    {intelligence.alerts.length > 0 && (
                        <>
                            <h3>Active route alerts</h3>
                            <div className="lr-alerts">
                                {intelligence.alerts.map(alert => (
                                    <article key={`${alert.type}-${alert.title}`} className={alert.severity}>
                                        <b>{alert.title}</b>
                                        <p>{alert.detail}</p>
                                    </article>
                                ))}
                            </div>
                        </>
                    )}

                    <h3>Route risk timeline</h3>
                    <div className="lr-event-list">
                        {intelligence.events.length ? intelligence.events.slice().reverse().map(event => (
                            <article key={`${event.recorded_at}-${event.type}`}>
                                <i className={event.severity} />
                                <div>
                                    <b>{event.title}</b>
                                    <small>{shortTime(event.recorded_at)} · {event.detail}</small>
                                </div>
                            </article>
                        )) : <p>No material route events in the retained telemetry window.</p>}
                    </div>
                </div>
            )}

            {tab === "cost" && (
                <div className="lr-ai-content">
                    <div className="lr-stat-grid">
                        <span><small>Planned cost</small><b>{money(intelligence.cost_intelligence.planned_cost_usd)}</b></span>
                        <span><small>Current estimate</small><b>{money(intelligence.cost_intelligence.current_estimated_cost_usd)}</b></span>
                        <span><small>Actual cost</small><b>{intelligence.cost_intelligence.actual_cost_usd === null ? "—" : money(intelligence.cost_intelligence.actual_cost_usd)}</b></span>
                        <span><small>Cost variance</small><b className={intelligence.cost_intelligence.cost_variance_usd > 0 ? "danger" : "green-text"}>{money(intelligence.cost_intelligence.cost_variance_usd)}</b></span>
                        <span><small>Variance %</small><b>{intelligence.cost_intelligence.cost_variance_pct}%</b></span>
                        <span><small>Update interval</small><b>{intelligence.route_update_policy.interval_minutes} min</b></span>
                    </div>

                    <div className="lr-route-decision">
                        <small>COST COMPONENTS</small>
                        <span>
                            Fuel {money(intelligence.cost_intelligence.components.fuel_usd)} · Toll {money(intelligence.cost_intelligence.components.toll_usd)} · Driver {money(intelligence.cost_intelligence.components.driver_usd)} · Maintenance {money(intelligence.cost_intelligence.components.maintenance_usd)} · Detention {money(intelligence.cost_intelligence.components.detention_usd)} · Load factor {money(intelligence.cost_intelligence.components.load_factor_usd)}
                        </span>
                    </div>

                    <div className="lr-route-decision">
                        <small>DEVIATION CLASSIFICATION</small>
                        <b>{intelligence.deviation_management.classification.replaceAll("_", " ")}</b>
                        <span>
                            {intelligence.deviation_management.deviation_miles} mi deviation · {intelligence.deviation_management.additional_minutes} min impact · {money(intelligence.deviation_management.additional_cost_usd)} additional modeled cost
                        </span>
                    </div>

                    {intelligence.deviation_management.reason_required && intelligence.deviation_management.event_id && (
                        <div className="lr-copilot-input" style={{ flexWrap: "wrap", gap: 8 }}>
                            <select value={reasonCode} onChange={event => setReasonCode(event.target.value)}>
                                <option value="traffic">Traffic</option>
                                <option value="road_closure">Road closure</option>
                                <option value="accident">Accident</option>
                                <option value="weather">Weather</option>
                                <option value="emergency">Emergency</option>
                                <option value="customer_request">Customer request</option>
                                <option value="vehicle_issue">Vehicle issue</option>
                                <option value="navigation_issue">Navigation issue</option>
                                <option value="dispatcher_instruction">Dispatcher instruction</option>
                                <option value="driver_selected_alternate_route">Driver alternate route</option>
                                <option value="other_operational_reason">Other operational reason</option>
                            </select>
                            <input
                                value={reasonNote}
                                onChange={event => setReasonNote(event.target.value)}
                                placeholder="Optional context from driver/dispatcher"
                            />
                            <button type="button" disabled={reasonBusy} onClick={() => void submitReason()}>
                                {reasonBusy ? "Submitting…" : "Submit deviation reason"}
                            </button>
                        </div>
                    )}

                    {intelligence.approval_workflow.required && (
                        <>
                            <div className="lr-route-decision">
                                <small>MANAGEMENT APPROVAL</small>
                                <b>{intelligence.approval_workflow.status.replaceAll("_", " ")}</b>
                                <span>
                                    {intelligence.approval_workflow.reason || "Manager decision required"}
                                    {" · Impact "}
                                    {money(intelligence.approval_workflow.requested_cost_impact_usd)}
                                </span>
                            </div>
                            {intelligence.approval_workflow.status === "pending" && intelligence.approval_workflow.approval_id && (
                                <div className="lr-copilot-input" style={{ flexWrap: "wrap", gap: 8 }}>
                                    <input
                                        value={approvalNote}
                                        onChange={event => setApprovalNote(event.target.value)}
                                        placeholder="Decision note (optional)"
                                    />
                                    <button type="button" disabled={approvalBusy} onClick={() => void decideApproval("approved")}>Approve</button>
                                    <button type="button" disabled={approvalBusy} onClick={() => void decideApproval("needs_info")}>Needs info</button>
                                    <button type="button" disabled={approvalBusy} onClick={() => void decideApproval("rejected")}>Reject</button>
                                </div>
                            )}
                        </>
                    )}

                    <h3>Recent audit events</h3>
                    <div className="lr-event-list">
                        {intelligence.audit_trail.length ? intelligence.audit_trail.map(event => (
                            <article key={event.audit_id}>
                                <i className="info" />
                                <div>
                                    <b>{event.event_type.replaceAll("_", " ")}</b>
                                    <small>{shortTime(event.created_at)}</small>
                                </div>
                            </article>
                        )) : <p>No LogiRoute audit events yet for this load.</p>}
                    </div>
                </div>
            )}

            {tab === "dock" && (
                <div className="lr-ai-content">
                    <div className="lr-stat-grid">
                        <span><small>Current dock</small><b>{intelligence.dock_orchestration.assigned_dock || "—"}</b></span>
                        <span><small>Direct conflicts</small><b>{intelligence.dock_orchestration.conflict_count}</b></span>
                        <span><small>Converging arrivals</small><b>{intelligence.dock_orchestration.network_convergence_count}</b></span>
                        <span><small>Suggested dock</small><b>{intelligence.dock_orchestration.recommended_dock || "—"}</b></span>
                        <span><small>Arrival sequence</small><b>#{selectedSequence?.rank || "—"}</b></span>
                        <span><small>Suggested utilization</small><b>{intelligence.dock_orchestration.recommended_dock_utilization ?? "—"}%</b></span>
                    </div>

                    <div className="lr-dock-recommendation">
                        <small>ROUTE-TO-DOCK RECOMMENDATION</small>
                        <b>{intelligence.dock_orchestration.recommendation}</b>
                    </div>

                    <h3>Predicted arrival sequence</h3>
                    <div className="lr-sequence">
                        {intelligence.arrival_sequence.map(item => (
                            <article className={item.selected ? "selected" : ""} key={item.appointment_id}>
                                <strong>#{item.rank}</strong>
                                <span><b>{item.appointment_id}</b><small>{item.carrier}</small></span>
                                <span><small>ETA</small><b>{shortTime(item.eta)}</b></span>
                                <span><small>Dock</small><b>{item.dock_id || "—"}</b></span>
                                <em>{item.risk_level}</em>
                            </article>
                        ))}
                    </div>
                </div>
            )}

            {tab === "analytics" && (
                <div className="lr-ai-content">
                    {network ? (
                        <>
                            <div className="lr-stat-grid">
                                <span><small>Tracked loads</small><b>{network.tracked_loads}</b></span>
                                <span><small>Inside geofence</small><b>{network.inside_geofence}</b></span>
                                <span><small>Stopped / low speed</small><b>{network.low_speed_or_stopped}</b></span>
                                <span><small>ETA MAE</small><b>{network.eta_accuracy.mae_minutes ?? "—"} min</b></span>
                                <span><small>Within ±10 min</small><b>{network.eta_accuracy.within_10_minutes_pct ?? "—"}%</b></span>
                                <span><small>ETA sample</small><b>{network.eta_accuracy.sample_size}</b></span>
                            </div>
                            <small className="lr-model-note">{network.eta_accuracy.label}</small>

                            <h3>Lane intelligence</h3>
                            <div className="lr-lanes">
                                {network.lanes.map(lane => (
                                    <article key={lane.origin}>
                                        <b>{lane.origin}</b>
                                        <span>{lane.loads.toLocaleString()} loads</span>
                                        <span>{lane.average_distance_miles} avg mi</span>
                                        <span>Risk {lane.average_risk_score}</span>
                                    </article>
                                ))}
                            </div>
                        </>
                    ) : (
                        <p>Loading facility lane intelligence…</p>
                    )}
                </div>
            )}

            {tab === "ai" && (
                <div className="lr-ai-content">
                    <p className="lr-copilot-answer">
                        {answer || "Ask LogiRoute AI about this truck's ETA, route risk, dock impact, alternative routing or modeled Hours-of-Service exposure."}
                    </p>
                    <div className="lr-ai-chips">
                        {[
                            "Why is this truck at risk?",
                            "What dock conflicts will this ETA create?",
                            "Should we reroute this truck?",
                            "Is the driver approaching an HOS limit?",
                        ].map(prompt => (
                            <button type="button" key={prompt} onClick={() => askCopilot(prompt)}>
                                {prompt}
                            </button>
                        ))}
                    </div>
                    <div className="lr-copilot-input">
                        <input
                            value={question}
                            onChange={event => setQuestion(event.target.value)}
                            onKeyDown={event => event.key === "Enter" && void askCopilot()}
                        />
                        <button type="button" disabled={copilotBusy} onClick={() => askCopilot()}>
                            {copilotBusy ? "Analyzing…" : "Ask"}
                        </button>
                    </div>
                </div>
            )}
        </section>
    );
}
