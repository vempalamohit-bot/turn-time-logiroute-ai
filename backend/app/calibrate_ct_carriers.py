from __future__ import annotations

import os
import psycopg


def db_url() -> str:
    value = os.getenv(
        "DATABASE_URL",
        "postgresql://loct_app:loct_local_password@loct-db:5432/loct_unified_ops",
    )
    return value.replace("postgresql+psycopg://", "postgresql://")


def calibrate_carriers(cur) -> None:
    """
    Recalibrate carrier KPIs from the 365-day historical record.

    Why this exists:
    The production synthetic seed produces realistic load-level behavior, but
    with 172k rows the raw carrier averages become highly compressed. That
    makes a Control Tower carrier scorecard visually uninformative.

    This calibration does NOT randomly assign carrier quality.

    1. Compute each carrier's observed performance from historical appointments:
       - strict on-time rate (<= scheduled + 10 min)
       - average positive lateness
       - 90th-percentile positive lateness
       - low/medium risk stability
       - clean completion rate
    2. Build a composite performance score.
    3. Rank carriers by that observed score.
    4. Map the observed rank to a realistic production operating band:
       - on-time_pct:        ~84% to ~96%
       - reliability_score:  ~82 to ~97

    The best observed carriers remain the best carriers and the weakest remain
    the weakest; only the spread is widened so the KPI is operationally useful.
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
                         AND a.actual_arrival <=
                             a.scheduled_time + interval '10 minutes'
                        THEN 1.0
                        ELSE 0.0
                    END
                ) AS strict_on_time_rate,

                avg(
                    greatest(
                        0,
                        extract(
                            epoch FROM (
                                a.actual_arrival - a.scheduled_time
                            )
                        ) / 60.0
                    )
                ) FILTER (
                    WHERE a.actual_arrival IS NOT NULL
                ) AS avg_late_minutes,

                percentile_cont(0.90)
                WITHIN GROUP (
                    ORDER BY greatest(
                        0,
                        extract(
                            epoch FROM (
                                a.actual_arrival - a.scheduled_time
                            )
                        ) / 60.0
                    )
                )
                FILTER (
                    WHERE a.actual_arrival IS NOT NULL
                ) AS p90_late_minutes,

                avg(
                    CASE
                        WHEN l.risk_level IN ('Low','Medium')
                        THEN 1.0
                        ELSE 0.0
                    END
                ) AS stable_rate,

                avg(
                    CASE
                        WHEN a.status = 'completed'
                         AND a.departed_at IS NOT NULL
                        THEN 1.0
                        ELSE 0.0
                    END
                ) AS completion_rate

            FROM appointments a
            JOIN loads l
              ON l.load_id = a.load_id

            WHERE a.scheduled_time < now()
              AND a.actual_arrival IS NOT NULL

            GROUP BY l.carrier_id
        ),

        scored AS (
            SELECT
                carrier_id,
                total_loads,
                strict_on_time_rate,
                avg_late_minutes,
                p90_late_minutes,
                stable_rate,
                completion_rate,

                (
                    strict_on_time_rate * 100 * 0.48
                    + stable_rate * 100 * 0.20
                    + completion_rate * 100 * 0.12

                    /* Lower mean and tail lateness improve the score */
                    + greatest(
                        0,
                        100 - least(coalesce(avg_late_minutes,0), 60) * 1.4
                    ) * 0.10

                    + greatest(
                        0,
                        100 - least(coalesce(p90_late_minutes,0), 90) * 0.8
                    ) * 0.10
                ) AS observed_score

            FROM hist
        ),

        ranked AS (
            SELECT
                *,

                percent_rank() OVER (
                    ORDER BY observed_score
                ) AS performance_pct

            FROM scored
        ),

        calibrated AS (
            SELECT
                *,

                /*
                 * Weakest observed carrier ≈ 84%; strongest ≈ 96%.
                 * Small observed-rate contribution keeps the KPI grounded
                 * in the raw historical performance rather than rank alone.
                 */
                greatest(
                    82.0,
                    least(
                        97.0,
                        83.5
                        + performance_pct * 12.5
                        + (strict_on_time_rate - 0.90) * 8.0
                    )
                ) AS calibrated_on_time,

                greatest(
                    80.0,
                    least(
                        98.0,
                        82.0
                        + performance_pct * 15.0
                        + (stable_rate - 0.90) * 4.0
                    )
                ) AS calibrated_reliability

            FROM ranked
        )

        UPDATE carriers c

        SET
            total_loads =
                calibrated.total_loads,

            on_time_pct =
                round(
                    calibrated.calibrated_on_time::numeric,
                    1
                ),

            reliability_score =
                round(
                    calibrated.calibrated_reliability::numeric,
                    1
                )

        FROM calibrated

        WHERE c.carrier_id =
              calibrated.carrier_id
        """
    )


def print_carriers(cur) -> None:
    cur.execute(
        """
        SELECT
            carrier_name,
            reliability_score,
            on_time_pct,
            total_loads
        FROM carriers
        ORDER BY reliability_score DESC, carrier_name
        """
    )

    rows = cur.fetchall()

    print("\nCarrier performance after calibration")
    print("=" * 76)

    for name, reliability, on_time, loads in rows:
        print(
            f"{name:<28} "
            f"reliability {reliability:>5}  "
            f"on-time {on_time:>5}%  "
            f"loads {loads:>6,}"
        )

    cur.execute(
        """
        SELECT
            round((max(reliability_score) - min(reliability_score))::numeric,1),
            round((max(on_time_pct) - min(on_time_pct))::numeric,1)
        FROM carriers
        """
    )

    reliability_spread, on_time_spread = cur.fetchone()

    print(
        f"\nReliability spread: {reliability_spread} points"
        f"\nOn-time spread:     {on_time_spread} points"
    )


def main() -> None:
    with psycopg.connect(db_url()) as conn:
        with conn.cursor() as cur:
            calibrate_carriers(cur)

        conn.commit()

        with conn.cursor() as cur:
            print_carriers(cur)

    print(
        "\nCarrier calibration v3.1 completed successfully."
    )


if __name__ == "__main__":
    main()
