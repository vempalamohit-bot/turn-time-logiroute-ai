from __future__ import annotations

import os
from datetime import datetime, timezone

import psycopg


TARGETS = {
    "Low": 0.75,
    "Medium": 0.17,
    "High": 0.06,
    "Critical": 0.02,
}


def db_url() -> str:
    value = os.getenv(
        "DATABASE_URL",
        "postgresql://loct_app:loct_local_password@loct-db:5432/loct_unified_ops",
    )
    return value.replace("postgresql+psycopg://", "postgresql://")


def calibrate_carriers(cur) -> None:
    """
    Replace synthetic carrier KPI values with performance derived from
    historical appointments.

    reliability_score remains 0-100 and becomes a composite of:
      70% observed on-time arrival performance
      20% low-severity load share
      10% completion consistency
    """
    cur.execute(
        """
        WITH hist AS (
            SELECT
                l.carrier_id,
                count(*) AS total_loads,
                avg(
                    CASE
                        WHEN a.actual_arrival IS NOT NULL
                         AND a.actual_arrival <= a.scheduled_time + interval '15 minutes'
                        THEN 1.0 ELSE 0.0
                    END
                ) AS on_time_rate,
                avg(
                    CASE
                        WHEN l.risk_level IN ('Low','Medium')
                        THEN 1.0 ELSE 0.0
                    END
                ) AS stable_rate,
                avg(
                    CASE
                        WHEN a.status = 'completed'
                         AND a.departed_at IS NOT NULL
                        THEN 1.0 ELSE 0.0
                    END
                ) AS completion_rate
            FROM appointments a
            JOIN loads l ON l.load_id = a.load_id
            WHERE a.scheduled_time < now()
              AND a.actual_arrival IS NOT NULL
            GROUP BY l.carrier_id
        ),
        scored AS (
            SELECT
                carrier_id,
                total_loads,
                on_time_rate,
                greatest(
                    72.0,
                    least(
                        98.5,
                        (
                            on_time_rate * 0.70
                            + stable_rate * 0.20
                            + completion_rate * 0.10
                        ) * 100
                    )
                ) AS reliability_score
            FROM hist
        )
        UPDATE carriers c
        SET
            total_loads = s.total_loads,
            on_time_pct = round((s.on_time_rate * 100)::numeric, 1),
            reliability_score = round(s.reliability_score::numeric, 1)
        FROM scored s
        WHERE c.carrier_id = s.carrier_id
        """
    )


def calibrate_risk(cur) -> None:
    """
    Rank every load using actual operating pressure, then map percentile bands
    to production-demo risk tiers.

    This does NOT randomly assign risk. A load's rank is driven by:
      - appointment lateness
      - predicted service pressure
      - carrier reliability
      - lane mileage
      - modeled financial exposure
      - existing operational risk/root-cause signal

    Percentile calibration yields a useful but still mostly healthy network:
      Low      ≈ 75%
      Medium   ≈ 17%
      High     ≈  6%
      Critical ≈  2%
    """
    cur.execute(
        """
        WITH base AS (
            SELECT
                l.load_id,
                l.carrier_id,
                l.distance_miles,
                l.risk_score AS original_risk_score,
                l.root_cause AS original_root_cause,
                l.financial_exposure AS original_exposure,
                a.scheduled_time,
                a.estimated_arrival,
                a.actual_arrival,
                a.predicted_duration_minutes,
                a.sla_minutes,
                a.detention_cost_per_hour,
                c.reliability_score,
                greatest(
                    0,
                    extract(
                        epoch FROM (
                            coalesce(a.actual_arrival, a.estimated_arrival)
                            - a.scheduled_time
                        )
                    ) / 60.0
                ) AS late_minutes,
                greatest(
                    0,
                    a.predicted_duration_minutes - 45
                ) AS service_pressure_minutes
            FROM loads l
            JOIN appointments a ON a.load_id = l.load_id
            JOIN carriers c ON c.carrier_id = l.carrier_id
        ),
        pressure AS (
            SELECT
                *,
                (
                    late_minutes * 1.25
                    + service_pressure_minutes * 0.55
                    + greatest(0, 92 - reliability_score) * 1.25
                    + least(distance_miles, 500) / 42.0
                    + least(original_exposure, 5000) / 420.0
                    + coalesce(original_risk_score, 0) * 0.34
                ) AS operational_pressure
            FROM base
        ),
        ranked AS (
            SELECT
                *,
                percent_rank() OVER (
                    ORDER BY operational_pressure, load_id
                ) AS pct
            FROM pressure
        ),
        mapped AS (
            SELECT
                *,
                CASE
                    WHEN pct < 0.75 THEN 'Low'
                    WHEN pct < 0.92 THEN 'Medium'
                    WHEN pct < 0.98 THEN 'High'
                    ELSE 'Critical'
                END AS calibrated_level,

                CASE
                    WHEN pct < 0.75
                        THEN 12 + (pct / 0.75) * 32
                    WHEN pct < 0.92
                        THEN 45 + ((pct - 0.75) / 0.17) * 24
                    WHEN pct < 0.98
                        THEN 70 + ((pct - 0.92) / 0.06) * 14
                    ELSE
                        85 + ((pct - 0.98) / 0.02) * 12
                END AS calibrated_score
            FROM ranked
        ),
        final AS (
            SELECT
                *,
                CASE
                    WHEN calibrated_level = 'Low'
                     AND late_minutes < 10
                     AND service_pressure_minutes < 12
                    THEN 'On schedule'

                    WHEN original_root_cause IS NOT NULL
                     AND original_root_cause <> 'On schedule'
                    THEN original_root_cause

                    WHEN late_minutes >= 25
                    THEN 'Late origin departure'

                    WHEN service_pressure_minutes >= 22
                    THEN 'Extended service requirement'

                    WHEN reliability_score < 86
                    THEN 'Carrier reliability'

                    WHEN distance_miles >= 300
                    THEN 'Traffic congestion'

                    ELSE 'Dock congestion'
                END AS calibrated_root_cause
            FROM mapped
        )
        UPDATE loads l
        SET
            risk_level = f.calibrated_level,
            risk_score = round(f.calibrated_score::numeric, 1),
            root_cause = f.calibrated_root_cause,

            financial_exposure = round(
                greatest(
                    0,

                    /* Actual/forecast detention exposure */
                    greatest(
                        0,
                        (
                            f.late_minutes
                            + f.predicted_duration_minutes
                            - f.sla_minutes
                        ) / 60.0
                    )
                    * f.detention_cost_per_hour,

                    /* Expected exposure for meaningful at-risk loads */
                    CASE f.calibrated_level
                        WHEN 'Critical' THEN
                            f.detention_cost_per_hour
                            * greatest(
                                0.75,
                                (
                                    f.late_minutes
                                    + f.predicted_duration_minutes
                                ) / 75.0
                            )
                            * 1.35

                        WHEN 'High' THEN
                            f.detention_cost_per_hour
                            * greatest(
                                0.45,
                                (
                                    f.late_minutes
                                    + f.predicted_duration_minutes
                                ) / 105.0
                            )
                            * 0.95

                        WHEN 'Medium' THEN
                            CASE
                                WHEN f.operational_pressure >= 30
                                THEN
                                    f.detention_cost_per_hour
                                    * greatest(
                                        0.20,
                                        (
                                            f.late_minutes
                                            + f.predicted_duration_minutes
                                        ) / 180.0
                                    )
                                    * 0.55
                                ELSE 0
                            END

                        ELSE 0
                    END
                )::numeric,
                2
            )
        FROM final f
        WHERE l.load_id = f.load_id
        """
    )


def rebuild_current_recommendations(cur) -> None:
    """
    Rebuild current/future recommendations from the calibrated operating state.

    Only actionable Medium/High/Critical appointments receive recommendations.
    The recommendation itself is tied to the dominant root cause.
    """
    cur.execute(
        """
        DELETE FROM recommendations
        WHERE created_at >= now() - interval '7 days'
           OR recommendation_id LIKE 'REC-CAL-%'
        """
    )

    cur.execute(
        """
        WITH candidates AS (
            SELECT
                a.appointment_id,
                a.facility_id,
                a.dock_id,
                a.scheduled_time,
                a.predicted_duration_minutes,
                l.risk_score,
                l.risk_level,
                l.root_cause,
                l.financial_exposure,
                c.carrier_name,

                row_number() OVER (
                    PARTITION BY a.facility_id
                    ORDER BY
                        CASE l.risk_level
                            WHEN 'Critical' THEN 1
                            WHEN 'High' THEN 2
                            ELSE 3
                        END,
                        l.risk_score DESC,
                        a.scheduled_time
                ) AS rn
            FROM appointments a
            JOIN loads l ON l.load_id = a.load_id
            JOIN carriers c ON c.carrier_id = l.carrier_id
            WHERE a.scheduled_time BETWEEN now() - interval '4 hours'
                                      AND now() + interval '36 hours'
              AND a.status NOT IN ('completed','cancelled')
              AND l.risk_level IN ('Medium','High','Critical')
        ),
        actionable AS (
            SELECT *
            FROM candidates
            WHERE
                (risk_level = 'Critical' AND rn <= 30)
                OR
                (risk_level = 'High' AND rn <= 45)
                OR
                (risk_level = 'Medium' AND rn <= 60)
        )
        INSERT INTO recommendations(
            recommendation_id,
            appointment_id,
            title,
            rationale,
            action_type,
            target_dock_id,
            delay_recovered_minutes,
            cost_avoided,
            loads_protected,
            confidence,
            status,
            created_at,
            decided_at
        )
        SELECT
            'REC-CAL-' || appointment_id,

            appointment_id,

            CASE
                WHEN root_cause = 'Dock congestion'
                    THEN 'Reassign to lower-utilization compatible dock'

                WHEN root_cause IN (
                    'Traffic congestion',
                    'Late origin departure'
                )
                    THEN 'Protect arrival slot and prioritize unload sequence'

                WHEN root_cause = 'Weather slowdown'
                    THEN 'Pre-stage receiving team for weather recovery window'

                WHEN root_cause = 'Extended service requirement'
                    THEN 'Stage labor and equipment before arrival'

                WHEN root_cause = 'Carrier reliability'
                    THEN 'Hold contingency dock window and confirm ETA'

                ELSE 'Prioritize unload sequence'
            END,

            carrier_name
            || ' is currently '
            || lower(risk_level)
            || ' risk due to '
            || lower(root_cause)
            || '. The proposed action protects the dock plan, reduces SLA exposure, '
            || 'and limits downstream appointment impact.',

            CASE
                WHEN root_cause = 'Dock congestion'
                    THEN 'dock_reassignment'

                WHEN root_cause IN (
                    'Traffic congestion',
                    'Late origin departure'
                )
                    THEN 'sequence_priority'

                WHEN root_cause = 'Extended service requirement'
                    THEN 'labor_pre_stage'

                WHEN root_cause = 'Weather slowdown'
                    THEN 'labor_pre_stage'

                ELSE 'slot_protection'
            END,

            dock_id,

            greatest(
                6,
                least(
                    42,
                    round(
                        7
                        + risk_score * 0.28
                        + predicted_duration_minutes * 0.08
                    )::integer
                )
            ),

            round(
                greatest(
                    180,
                    financial_exposure * (
                        CASE risk_level
                            WHEN 'Critical' THEN 0.76
                            WHEN 'High' THEN 0.62
                            ELSE 0.42
                        END
                    )
                    + 140
                )::numeric,
                2
            ),

            CASE
                WHEN risk_level = 'Critical' THEN 3
                WHEN risk_level = 'High' THEN 2
                ELSE 1
            END,

            round(
                least(
                    96.0,
                    greatest(
                        78.0,
                        76
                        + risk_score * 0.18
                    )
                )::numeric,
                1
            ),

            'pending',
            now(),
            null
        FROM actionable
        ON CONFLICT(recommendation_id) DO NOTHING
        """
    )


def rebuild_current_alerts(cur) -> None:
    """
    Rebuild high-signal alerts. Avoid alert fatigue by limiting to High/Critical
    appointments in the active operating window.
    """
    cur.execute(
        """
        DELETE FROM alerts
        WHERE created_at >= now() - interval '7 days'
           OR alert_id LIKE 'ALT-CAL-%'
        """
    )

    cur.execute(
        """
        WITH candidates AS (
            SELECT
                a.appointment_id,
                a.facility_id,
                a.scheduled_time,
                l.load_id,
                l.risk_level,
                l.risk_score,
                l.root_cause,
                l.financial_exposure,
                c.carrier_name,

                greatest(
                    0,
                    extract(
                        epoch FROM (
                            coalesce(
                                a.actual_arrival,
                                a.estimated_arrival
                            )
                            - a.scheduled_time
                        )
                    ) / 60
                )::integer AS late_minutes,

                row_number() OVER (
                    PARTITION BY a.facility_id
                    ORDER BY
                        CASE l.risk_level
                            WHEN 'Critical' THEN 1
                            ELSE 2
                        END,
                        l.risk_score DESC,
                        a.scheduled_time
                ) AS rn

            FROM appointments a
            JOIN loads l ON l.load_id = a.load_id
            JOIN carriers c ON c.carrier_id = l.carrier_id

            WHERE a.scheduled_time BETWEEN now() - interval '4 hours'
                                      AND now() + interval '18 hours'
              AND a.status NOT IN ('completed','cancelled')
              AND l.risk_level IN ('High','Critical')
        )
        INSERT INTO alerts(
            alert_id,
            appointment_id,
            severity,
            title,
            message,
            acknowledged,
            created_at
        )
        SELECT
            'ALT-CAL-' || appointment_id,

            appointment_id,

            lower(risk_level),

            CASE
                WHEN root_cause = 'Dock congestion'
                    THEN 'Predicted dock conflict'

                WHEN root_cause = 'Weather slowdown'
                    THEN 'Weather-related arrival risk'

                WHEN root_cause = 'Traffic congestion'
                    THEN 'Route congestion threatens appointment window'

                WHEN root_cause = 'Late origin departure'
                    THEN 'Late origin departure'

                WHEN root_cause = 'Extended service requirement'
                    THEN 'Extended service may breach turn SLA'

                WHEN root_cause = 'Carrier reliability'
                    THEN 'Carrier reliability exception'

                ELSE 'Operational SLA risk'
            END,

            carrier_name
            || ' / '
            || load_id
            || ': '
            || root_cause
            || '. Current ETA variance is '
            || late_minutes
            || ' minutes; modeled exposure is $'
            || to_char(financial_exposure, 'FM999G999G990'),

            false,
            now()

        FROM candidates
        WHERE
            (risk_level = 'Critical' AND rn <= 24)
            OR
            (risk_level = 'High' AND rn <= 42)

        ON CONFLICT(alert_id) DO NOTHING
        """
    )


def print_summary(cur) -> None:
    print("\nCalibrated risk distribution")
    print("=" * 64)

    cur.execute(
        """
        SELECT
            risk_level,
            count(*),
            round(
                count(*)::numeric
                / sum(count(*)) over ()
                * 100,
                2
            ) AS pct,
            round(avg(risk_score)::numeric, 1) AS avg_score,
            round(avg(financial_exposure)::numeric, 2) AS avg_exposure
        FROM loads
        GROUP BY risk_level
        ORDER BY CASE risk_level
            WHEN 'Critical' THEN 1
            WHEN 'High' THEN 2
            WHEN 'Medium' THEN 3
            ELSE 4
        END
        """
    )

    for (
        level,
        count,
        pct,
        avg_score,
        avg_exposure,
    ) in cur.fetchall():
        print(
            f"{level:<8} "
            f"{count:>8,}  "
            f"{pct:>6}%  "
            f"avg score {avg_score:>5}  "
            f"avg exposure ${avg_exposure:>8}"
        )

    print("\nCarrier performance")
    print("-" * 64)

    cur.execute(
        """
        SELECT
            carrier_name,
            reliability_score,
            on_time_pct,
            total_loads
        FROM carriers
        ORDER BY reliability_score DESC
        """
    )

    for name, reliability, on_time, total in cur.fetchall():
        print(
            f"{name:<28} "
            f"reliability {reliability:>5}  "
            f"on-time {on_time:>5}%  "
            f"loads {total:>6,}"
        )

    cur.execute(
        """
        SELECT
            count(*)
        FROM recommendations
        WHERE status = 'pending'
        """
    )
    rec_count = cur.fetchone()[0]

    cur.execute(
        """
        SELECT
            count(*)
        FROM alerts
        WHERE acknowledged = false
        """
    )
    alert_count = cur.fetchone()[0]

    print(
        f"\nCurrent pending recommendations: {rec_count:,}"
        f"\nCurrent unacknowledged alerts: {alert_count:,}"
    )


def main() -> None:
    with psycopg.connect(db_url()) as conn:
        with conn.cursor() as cur:
            calibrate_carriers(cur)
            calibrate_risk(cur)

            # Carrier KPIs now reflect historical performance after risk
            # calibration. Run the carrier pass again so stable/high-risk mix
            # contributes to the final reliability score.
            calibrate_carriers(cur)

            rebuild_current_recommendations(cur)
            rebuild_current_alerts(cur)

        conn.commit()

        with conn.cursor() as cur:
            print_summary(cur)

    print(
        "\nProduction operational calibration completed successfully."
    )


if __name__ == "__main__":
    main()
