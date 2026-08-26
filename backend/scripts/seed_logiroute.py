from __future__ import annotations

import hashlib
import os
import random
from datetime import datetime, timedelta

import psycopg


LOCATIONS = [
    ("I-75 near Marietta, GA", "Atlanta Distribution Center", 33.9534, -84.5490),
    ("I-85 near Newnan, GA", "I-285 North interchange", 33.3807, -84.7997),
    ("I-20 near Douglasville, GA", "I-285 West interchange", 33.7515, -84.7477),
    ("I-85 near Greenville, SC", "Spartanburg, SC", 34.8526, -82.3940),
    ("I-75 near Macon, GA", "McDonough, GA", 32.8407, -83.6324),
    ("I-20 near Augusta, GA", "Madison, GA", 33.4735, -82.0105),
    ("I-59 near Birmingham, AL", "I-20 East corridor", 33.5186, -86.8104),
    ("I-24 near Chattanooga, TN", "I-75 South corridor", 35.0456, -85.3097),
    ("I-16 near Savannah, GA", "Macon, GA", 32.0809, -81.0912),
    ("I-85 near Charlotte, NC", "Greenville, SC", 35.2271, -80.8431),
]


def main() -> None:
    database_url = os.environ["DATABASE_URL"]
    with psycopg.connect(database_url) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM route_telemetry")
            if cur.fetchone()[0] > 0:
                print("LogiRoute telemetry already seeded")
                return
            cur.execute(
                """
                SELECT appt_id, scheduled_time
                FROM (
                    SELECT a.appt_id, a.scheduled_time, a.facility_id,
                           ROW_NUMBER() OVER (
                               PARTITION BY a.facility_id
                               ORDER BY a.scheduled_time, a.appt_id
                           ) AS facility_rank
                    FROM appointments a
                    WHERE a.scheduled_time >= CURRENT_DATE - interval '1 day'
                ) ranked
                WHERE facility_rank <= 60
                ORDER BY scheduled_time, appt_id
                """
            )
            appointments = cur.fetchall()
            for index, (appt_id, scheduled) in enumerate(appointments):
                seed = int(hashlib.sha256(appt_id.encode()).hexdigest()[:12], 16)
                rng = random.Random(seed)
                location, waypoint, lat, lon = LOCATIONS[index % len(LOCATIONS)]
                traffic = rng.choice([0, 4, 7, 11, 16, 24, 38])
                weather = rng.choice([0, 0, 0, 5, 9, 14])
                operational = rng.choice([-8, -3, 0, 4, 8, 13, 19, 27])
                total_delay = traffic + weather + operational
                live_eta = scheduled + timedelta(minutes=total_delay)
                if total_delay >= 40:
                    status = "major_disruption"
                elif weather >= 9:
                    status = "weather_watch"
                elif total_delay >= 15:
                    status = "delayed"
                else:
                    status = "on_route"
                distance = round(rng.uniform(18, 285), 1)
                speed = rng.randint(28, 67)
                last_ping = datetime.now() - timedelta(minutes=rng.randint(1, 3))
                cur.execute(
                    """
                    INSERT INTO route_telemetry (
                        appt_id, load_id, latitude, longitude, speed_mph,
                        distance_remaining_miles, traffic_delay_minutes,
                        weather_delay_minutes, route_status, current_location,
                        next_waypoint, live_eta, last_ping, eta_confidence
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (appt_id, f"LOAD-{appt_id[-8:]}", lat + rng.uniform(-0.08, 0.08),
                     lon + rng.uniform(-0.08, 0.08), speed, distance, traffic,
                     weather, status, location, waypoint, live_eta, last_ping,
                     round(rng.uniform(84, 98), 1)),
                )
                cur.execute(
                    "UPDATE appointments SET estimated_arrival_time = %s, updated_at = now() WHERE appt_id = %s",
                    (live_eta, appt_id),
                )
        conn.commit()
    print(f"Seeded {len(appointments)} live LogiRoute loads")


if __name__ == "__main__":
    main()
