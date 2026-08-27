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


def main() -> None:
    failures = 0

    with psycopg.connect(db_url()) as conn:
        with conn.cursor() as cur:
            print("CT operational calibration validation")
            print("=" * 72)

            cur.execute(
                """
                SELECT
                    risk_level,
                    count(*)::integer,
                    (
                        count(*)::numeric
                        / sum(count(*)) over ()
                    )::float8 AS share
                FROM loads
                GROUP BY risk_level
                """
            )

            distribution = {
                level: (count, share)
                for level, count, share in cur.fetchall()
            }

            targets = {
                "Low": (0.72, 0.78),
                "Medium": (0.14, 0.20),
                "High": (0.04, 0.08),
                "Critical": (0.01, 0.03),
            }

            for level, (lo, hi) in targets.items():
                count, share = distribution.get(
                    level,
                    (0, 0.0),
                )
                ok = lo <= share <= hi
                failures += 0 if ok else 1

                print(
                    f"{'PASS' if ok else 'FAIL':4}  "
                    f"{level:<10} "
                    f"{count:>8,} "
                    f"{share * 100:>6.2f}% "
                    f"target {lo * 100:.0f}-{hi * 100:.0f}%"
                )

            checks = [
                (
                    "High/Critical exposure populated",
                    """
                    SELECT
                        avg(
                            CASE
                                WHEN financial_exposure > 0
                                THEN 1.0 ELSE 0.0
                            END
                        )
                    FROM loads
                    WHERE risk_level IN ('High','Critical')
                    """,
                    lambda v: v is not None and float(v) >= 0.90,
                    ">= 90%",
                ),
                (
                    "Low exposure mostly zero",
                    """
                    SELECT
                        avg(
                            CASE
                                WHEN financial_exposure = 0
                                THEN 1.0 ELSE 0.0
                            END
                        )
                    FROM loads
                    WHERE risk_level = 'Low'
                    """,
                    lambda v: v is not None and float(v) >= 0.85,
                    ">= 85%",
                ),
                (
                    "Carrier reliability spread",
                    """
                    SELECT
                        max(reliability_score)
                        - min(reliability_score)
                    FROM carriers
                    """,
                    lambda v: v is not None and float(v) >= 5.0,
                    ">= 5 points",
                ),
                (
                    "Carrier on-time spread",
                    """
                    SELECT
                        max(on_time_pct)
                        - min(on_time_pct)
                    FROM carriers
                    """,
                    lambda v: v is not None and float(v) >= 5.0,
                    ">= 5 points",
                ),
                (
                    "Current recommendations",
                    """
                    SELECT count(*)
                    FROM recommendations
                    WHERE status='pending'
                    """,
                    lambda v: int(v) >= 40,
                    ">= 40",
                ),
                (
                    "Current unacknowledged alerts",
                    """
                    SELECT count(*)
                    FROM alerts
                    WHERE acknowledged=false
                    """,
                    lambda v: 10 <= int(v) <= 700,
                    "10-700",
                ),
                (
                    "Telemetry still present",
                    "SELECT count(*) FROM route_telemetry",
                    lambda v: int(v) >= 100,
                    ">= 100",
                ),
                (
                    "Dataset size unchanged",
                    "SELECT count(*) FROM appointments",
                    lambda v: int(v) == 172000,
                    "172000",
                ),
            ]

            print("\nOperational quality checks")
            print("-" * 72)

            for name, sql, predicate, expected in checks:
                cur.execute(sql)
                value = cur.fetchone()[0]
                ok = predicate(value)
                failures += 0 if ok else 1

                display = (
                    f"{float(value) * 100:.1f}%"
                    if "exposure" in name.lower()
                    and value is not None
                    and 0 <= float(value) <= 1
                    else str(value)
                )

                print(
                    f"{'PASS' if ok else 'FAIL':4}  "
                    f"{name:<38} "
                    f"actual={display:<12} "
                    f"expected={expected}"
                )

            print("\nCurrent-window risk")
            print("-" * 72)

            cur.execute(
                """
                SELECT
                    l.risk_level,
                    count(*)
                FROM appointments a
                JOIN loads l ON l.load_id=a.load_id
                WHERE a.scheduled_time BETWEEN now() - interval '4 hours'
                                          AND now() + interval '24 hours'
                  AND a.status NOT IN ('completed','cancelled')
                GROUP BY l.risk_level
                ORDER BY CASE l.risk_level
                    WHEN 'Critical' THEN 1
                    WHEN 'High' THEN 2
                    WHEN 'Medium' THEN 3
                    ELSE 4
                END
                """
            )

            for level, count in cur.fetchall():
                print(
                    f"  {level:<10} {count:>5}"
                )

            print("\nRoot causes")
            print("-" * 72)

            cur.execute(
                """
                SELECT
                    root_cause,
                    count(*)
                FROM loads
                WHERE risk_level IN ('Medium','High','Critical')
                GROUP BY root_cause
                ORDER BY count(*) DESC
                """
            )

            for cause, count in cur.fetchall():
                print(
                    f"  {cause:<30} {count:>7,}"
                )

    if failures:
        print(
            f"\nFAILED: {failures} calibration validation check(s)."
        )
        sys.exit(1)

    print(
        "\nPASS: operational calibration is within the production-demo targets."
    )


if __name__ == "__main__":
    main()
