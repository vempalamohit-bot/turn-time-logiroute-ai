from __future__ import annotations

import os
import sys

import psycopg


def db_url() -> str:
    value = os.getenv(
        "DATABASE_URL",
        "postgresql://loct_app:loct_local_password@loct-db:5432/loct_unified_ops",
    )
    return value.replace("postgresql+psycopg://", "postgresql://")


CHECKS = [
    (
        "Total appointment count",
        "SELECT count(*) FROM appointments",
        lambda v: v == 172000,
        "172000",
    ),
    (
        "Facility count",
        "SELECT count(DISTINCT facility_id) FROM appointments",
        lambda v: v == 10,
        "10",
    ),
    (
        "Missing load joins",
        """
        SELECT count(*)
        FROM appointments a
        LEFT JOIN loads l ON l.load_id=a.load_id
        WHERE l.load_id IS NULL
        """,
        lambda v: v == 0,
        "0",
    ),
    (
        "Missing carrier joins",
        """
        SELECT count(*)
        FROM loads l
        LEFT JOIN carriers c ON c.carrier_id=l.carrier_id
        WHERE c.carrier_id IS NULL
        """,
        lambda v: v == 0,
        "0",
    ),
    (
        "Invalid appointment chronology",
        """
        SELECT count(*)
        FROM appointments
        WHERE actual_arrival IS NOT NULL
          AND service_start IS NOT NULL
          AND service_start < actual_arrival
        """,
        lambda v: v == 0,
        "0",
    ),
    (
        "Invalid service chronology",
        """
        SELECT count(*)
        FROM appointments
        WHERE service_start IS NOT NULL
          AND service_end IS NOT NULL
          AND service_end < service_start
        """,
        lambda v: v == 0,
        "0",
    ),
    (
        "Invalid departure chronology",
        """
        SELECT count(*)
        FROM appointments
        WHERE service_end IS NOT NULL
          AND departed_at IS NOT NULL
          AND departed_at < service_end
        """,
        lambda v: v == 0,
        "0",
    ),
    (
        "Impossible pallet counts",
        "SELECT count(*) FROM appointments WHERE pallet_count < 1 OR pallet_count > 60",
        lambda v: v == 0,
        "0",
    ),
    (
        "Impossible SLA values",
        "SELECT count(*) FROM appointments WHERE sla_minutes NOT IN (90,120,150)",
        lambda v: v == 0,
        "0",
    ),
    (
        "Impossible risk scores",
        "SELECT count(*) FROM loads WHERE risk_score < 0 OR risk_score > 100",
        lambda v: v == 0,
        "0",
    ),
    (
        "Negative exposure",
        "SELECT count(*) FROM loads WHERE financial_exposure < 0",
        lambda v: v == 0,
        "0",
    ),
    (
        "Live telemetry available",
        "SELECT count(*) FROM route_telemetry",
        lambda v: v >= 100,
        ">=100",
    ),
]


def main():
    failures = 0

    with psycopg.connect(db_url()) as conn:
        with conn.cursor() as cur:
            print("CT production-data validation")
            print("=" * 68)

            for name, sql, predicate, expected in CHECKS:
                cur.execute(sql)
                value = cur.fetchone()[0]
                ok = predicate(value)
                failures += 0 if ok else 1
                print(
                    f"{'PASS' if ok else 'FAIL':4}  "
                    f"{name:<34} actual={value:<10} expected={expected}"
                )

            print("\nDistribution checks")
            print("-" * 68)

            cur.execute(
                """
                SELECT facility_id, count(*)
                FROM appointments
                GROUP BY facility_id
                ORDER BY facility_id
                """
            )
            print("Appointments by facility:")
            for facility_id, count in cur.fetchall():
                print(f"  {facility_id}: {count:,}")

            cur.execute(
                """
                SELECT risk_level, count(*),
                       round(avg(risk_score)::numeric,1)
                FROM loads
                GROUP BY risk_level
                ORDER BY CASE risk_level
                    WHEN 'Critical' THEN 1
                    WHEN 'High' THEN 2
                    WHEN 'Medium' THEN 3
                    ELSE 4 END
                """
            )
            print("\nRisk distribution:")
            for level, count, avg_score in cur.fetchall():
                print(f"  {level:<8} {count:>7,}  avg score {avg_score}")

            cur.execute(
                """
                SELECT status, count(*)
                FROM appointments
                WHERE scheduled_time >= now() - interval '1 day'
                  AND scheduled_time < now() + interval '2 days'
                GROUP BY status
                ORDER BY count(*) DESC
                """
            )
            print("\nCurrent-window status distribution:")
            for status, count in cur.fetchall():
                print(f"  {status:<16} {count:>5}")

            cur.execute(
                """
                SELECT
                    round(avg(pallet_count)::numeric,1),
                    round(avg(predicted_duration_minutes)::numeric,1),
                    round(avg(detention_cost_per_hour)::numeric,1)
                FROM appointments
                """
            )
            avg_pallets, avg_duration, avg_rate = cur.fetchone()
            print(
                "\nPopulation averages:"
                f"\n  pallets/load: {avg_pallets}"
                f"\n  service duration: {avg_duration} min"
                f"\n  detention rate: ${avg_rate}/hr"
            )

    if failures:
        print(f"\nFAILED: {failures} validation check(s).")
        sys.exit(1)

    print("\nPASS: all hard validation checks succeeded.")


if __name__ == "__main__":
    main()
