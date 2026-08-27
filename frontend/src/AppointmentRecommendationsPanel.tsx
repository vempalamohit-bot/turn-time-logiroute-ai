import { useEffect, useMemo, useState } from "react";
import {
    ttmApi,
    type Appointment,
    type Recommendation,
    type Simulation,
} from "./api";

const money = (value: number) =>
    new Intl.NumberFormat("en-US", {
        style: "currency",
        currency: "USD",
        maximumFractionDigits: 0,
    }).format(value);

function statusClass(status: string) {
    const value = (status || "pending").toLowerCase();

    if (value === "accepted") return "accepted";
    if (value === "rejected") return "rejected";
    return "pending";
}

function actionLabel(actionType: string) {
    return (actionType || "recovery_action")
        .replaceAll("_", " ")
        .replace(/\b\w/g, value => value.toUpperCase());
}

export function AppointmentRecommendationsPanel({
    appointment,
    onChanged,
}: {
    appointment: Appointment;
    onChanged: () => void;
}) {
    const [recommendations, setRecommendations] =
        useState<Recommendation[]>([]);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState("");
    const [busyId, setBusyId] = useState<string | null>(null);
    const [simulationById, setSimulationById] =
        useState<Record<string, Simulation>>({});

    async function refresh(background = false) {
        if (!background) setLoading(true);

        try {
            const rows = await ttmApi.recommendations(
                appointment.facility_id
            );

            setRecommendations(
                rows.filter(
                    recommendation =>
                        recommendation.appointment_id ===
                        appointment.appointment_id
                )
            );

            setError("");
        } catch (loadError) {
            setError(
                loadError instanceof Error
                    ? loadError.message
                    : "Unable to load appointment recommendations"
            );
        } finally {
            if (!background) setLoading(false);
        }
    }

    useEffect(() => {
        setRecommendations([]);
        setSimulationById({});
        setError("");

        void refresh();

        const timer = window.setInterval(
            () => void refresh(true),
            15000
        );

        return () => window.clearInterval(timer);
    }, [
        appointment.appointment_id,
        appointment.facility_id,
    ]);

    async function decide(
        recommendation: Recommendation,
        decision: "accepted" | "rejected" | "pending"
    ) {
        setBusyId(recommendation.recommendation_id);
        setError("");

        try {
            await ttmApi.decide(
                recommendation.recommendation_id,
                decision
            );

            await refresh(true);
            onChanged();
        } catch (decisionError) {
            setError(
                decisionError instanceof Error
                    ? decisionError.message
                    : "Unable to update recommendation decision"
            );
        } finally {
            setBusyId(null);
        }
    }

    async function simulate(
        recommendation: Recommendation
    ) {
        setBusyId(recommendation.recommendation_id);
        setError("");

        try {
            const action = (
                recommendation.action_type || ""
            ).toLowerCase();

            const simulation =
                await ttmApi.advancedSimulate({
                    appointment_id:
                        appointment.appointment_id,

                    target_dock_id:
                        recommendation.target_dock_id ||
                        appointment.dock_id ||
                        null,

                    arrival_adjustment_minutes: 0,

                    service_time_reduction_minutes:
                        Math.max(
                            5,
                            Math.min(
                                30,
                                recommendation
                                    .delay_recovered_minutes ||
                                    14
                            )
                        ),

                    extra_loaders:
                        action.includes("labor") ||
                        action.includes("sequence")
                            ? 1
                            : 0,

                    extra_forklifts:
                        action.includes("dock") ||
                        action.includes("equipment")
                            ? 1
                            : 0,

                    pre_stage_products:
                        action.includes("stage") ||
                        action.includes("sequence"),
                });

            setSimulationById(current => ({
                ...current,
                [recommendation.recommendation_id]:
                    simulation,
            }));
        } catch (simulationError) {
            setError(
                simulationError instanceof Error
                    ? simulationError.message
                    : "Unable to simulate recommendation"
            );
        } finally {
            setBusyId(null);
        }
    }

    const pendingCount = useMemo(
        () =>
            recommendations.filter(
                recommendation =>
                    statusClass(
                        recommendation.status
                    ) === "pending"
            ).length,
        [recommendations]
    );

    if (loading) {
        return (
            <section className="appt-recommendations-panel">
                <div className="appt-recommendations-header">
                    <div>
                        <small>
                            AI RECOVERY RECOMMENDATIONS
                        </small>
                        <h3>
                            Recommended recovery plan
                        </h3>
                    </div>
                </div>

                <p className="parity-empty">
                    Loading recovery recommendations…
                </p>
            </section>
        );
    }

    return (
        <section className="appt-recommendations-panel">
            <div className="appt-recommendations-header">
                <div>
                    <small>
                        AI RECOVERY RECOMMENDATIONS
                    </small>

                    <h3>
                        Recommended recovery plan
                    </h3>

                    <p>
                        Review AI-recommended operational
                        actions, evaluate modeled impact and
                        record the supervisor decision.
                    </p>
                </div>

                <span className="appt-rec-count">
                    <b>{recommendations.length}</b>
                    <small>
                        recommendation
                        {recommendations.length === 1
                            ? ""
                            : "s"}
                    </small>
                </span>
            </div>

            {recommendations.length === 0 ? (
                <div className="appt-rec-empty">
                    <b>
                        No active recovery recommendation
                    </b>

                    <p>
                        This appointment does not currently
                        have a persisted AI recovery action.
                        Low-risk or operationally stable turns
                        may not require intervention.
                    </p>
                </div>
            ) : (
                <>
                    <div className="appt-rec-summary">
                        <span>
                            <small>Pending actions</small>
                            <b>{pendingCount}</b>
                        </span>

                        <span>
                            <small>
                                Potential minutes recovered
                            </small>
                            <b>
                                {recommendations.reduce(
                                    (total, item) =>
                                        total +
                                        Number(
                                            item.delay_recovered_minutes ||
                                                0
                                        ),
                                    0
                                )}{" "}
                                min
                            </b>
                        </span>

                        <span>
                            <small>
                                Potential cost avoided
                            </small>
                            <b>
                                {money(
                                    recommendations.reduce(
                                        (total, item) =>
                                            total +
                                            Number(
                                                item.cost_avoided ||
                                                    0
                                            ),
                                        0
                                    )
                                )}
                            </b>
                        </span>

                        <span>
                            <small>
                                Loads protected
                            </small>
                            <b>
                                {recommendations.reduce(
                                    (total, item) =>
                                        total +
                                        Number(
                                            item.loads_protected ||
                                                0
                                        ),
                                    0
                                )}
                            </b>
                        </span>
                    </div>

                    <div className="appt-rec-list">
                        {recommendations.map(
                            recommendation => {
                                const status =
                                    statusClass(
                                        recommendation.status
                                    );

                                const simulation =
                                    simulationById[
                                        recommendation
                                            .recommendation_id
                                    ];

                                const busy =
                                    busyId ===
                                    recommendation
                                        .recommendation_id;

                                return (
                                    <article
                                        className={`appt-rec-card ${status}`}
                                        key={
                                            recommendation
                                                .recommendation_id
                                        }
                                    >
                                        <header>
                                            <div>
                                                <div className="appt-rec-card-meta">
                                                    <span className="appt-rec-action-type">
                                                        {actionLabel(
                                                            recommendation.action_type
                                                        )}
                                                    </span>

                                                    <span
                                                        className={`appt-rec-status ${status}`}
                                                    >
                                                        {
                                                            recommendation.status
                                                        }
                                                    </span>
                                                </div>

                                                <h4>
                                                    {
                                                        recommendation.title
                                                    }
                                                </h4>
                                            </div>

                                            <div className="appt-rec-confidence">
                                                <small>
                                                    AI confidence
                                                </small>
                                                <b>
                                                    {Math.round(
                                                        Number(
                                                            recommendation.confidence ||
                                                                0
                                                        )
                                                    )}
                                                    %
                                                </b>
                                            </div>
                                        </header>

                                        <p className="appt-rec-rationale">
                                            {
                                                recommendation.rationale
                                            }
                                        </p>

                                        <div className="appt-rec-impact-grid">
                                            <span>
                                                <small>
                                                    Target dock
                                                </small>
                                                <b>
                                                    {recommendation.target_dock_id ||
                                                        appointment.dock_id ||
                                                        "Current"}
                                                </b>
                                            </span>

                                            <span>
                                                <small>
                                                    Recovery
                                                </small>
                                                <b>
                                                    {
                                                        recommendation.delay_recovered_minutes
                                                    }{" "}
                                                    min
                                                </b>
                                            </span>

                                            <span>
                                                <small>
                                                    Cost avoided
                                                </small>
                                                <b>
                                                    {money(
                                                        Number(
                                                            recommendation.cost_avoided ||
                                                                0
                                                        )
                                                    )}
                                                </b>
                                            </span>

                                            <span>
                                                <small>
                                                    Loads protected
                                                </small>
                                                <b>
                                                    {
                                                        recommendation.loads_protected
                                                    }
                                                </b>
                                            </span>
                                        </div>

                                        <div className="appt-rec-actions">
                                            <button
                                                type="button"
                                                className="appt-rec-accept"
                                                disabled={busy}
                                                onClick={() =>
                                                    void decide(
                                                        recommendation,
                                                        "accepted"
                                                    )
                                                }
                                            >
                                                Accept
                                            </button>

                                            <button
                                                type="button"
                                                className="appt-rec-reject"
                                                disabled={busy}
                                                onClick={() =>
                                                    void decide(
                                                        recommendation,
                                                        "rejected"
                                                    )
                                                }
                                            >
                                                Reject
                                            </button>

                                            <button
                                                type="button"
                                                disabled={busy}
                                                onClick={() =>
                                                    void decide(
                                                        recommendation,
                                                        "pending"
                                                    )
                                                }
                                            >
                                                Reset pending
                                            </button>

                                            <button
                                                type="button"
                                                className="appt-rec-simulate"
                                                disabled={busy}
                                                onClick={() =>
                                                    void simulate(
                                                        recommendation
                                                    )
                                                }
                                            >
                                                {busy
                                                    ? "Working…"
                                                    : "Preview impact"}
                                            </button>
                                        </div>

                                        {simulation && (
                                            <div className="appt-rec-simulation">
                                                <div>
                                                    <small>
                                                        WHAT-IF RESULT
                                                    </small>
                                                    <b>
                                                        {
                                                            simulation.sla_recovery_probability
                                                        }
                                                        % SLA recovery
                                                    </b>
                                                </div>

                                                <span>
                                                    {
                                                        simulation.recovered_minutes
                                                    }{" "}
                                                    min recovered
                                                </span>

                                                <span>
                                                    {money(
                                                        simulation.estimated_cost_avoided
                                                    )}{" "}
                                                    modeled cost avoided
                                                </span>

                                                <p>
                                                    {
                                                        simulation.recommendation
                                                    }
                                                </p>
                                            </div>
                                        )}
                                    </article>
                                );
                            }
                        )}
                    </div>
                </>
            )}

            {error && (
                <p className="parity-error">
                    {error}
                </p>
            )}
        </section>
    );
}
