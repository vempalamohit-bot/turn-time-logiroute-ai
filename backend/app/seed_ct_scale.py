from __future__ import annotations

import argparse
import json
import math
import os
import random
from collections import Counter
from datetime import date, datetime, time, timedelta, timezone
from typing import Iterable

import psycopg

DEFAULT_SEED = 20260814
HISTORY_DAYS = 365
HISTORICAL_APPOINTMENTS = 150_000
FUTURE_DAYS = 45
FUTURE_APPOINTMENTS = 22_000

FACILITIES = [
    ("FAC001", "Atlanta Distribution Center", "Atlanta", "GA", 33.7490, -84.3880, 55),
    ("FAC002", "Dallas Distribution Center", "Dallas", "TX", 32.7767, -96.7970, 62),
    ("FAC003", "Chicago Distribution Center", "Chicago", "IL", 41.8781, -87.6298, 58),
    ("FAC004", "New Jersey Distribution Center", "Newark", "NJ", 40.7357, -74.1724, 60),
    ("FAC005", "Los Angeles Distribution Center", "Los Angeles", "CA", 34.0522, -118.2437, 68),
    ("FAC006", "Miami Distribution Center", "Miami", "FL", 25.7617, -80.1918, 44),
    ("FAC007", "Seattle Distribution Center", "Seattle", "WA", 47.6062, -122.3321, 42),
    ("FAC008", "Phoenix Distribution Center", "Phoenix", "AZ", 33.4484, -112.0740, 47),
    ("FAC009", "Denver Distribution Center", "Denver", "CO", 39.7392, -104.9903, 45),
    ("FAC010", "Houston Distribution Center", "Houston", "TX", 29.7604, -95.3698, 57),
]

CARRIER_NAMES = [
    "NorthStar Logistics", "BlueLine Transport", "Rapid Freight", "Summit Carriers",
    "Atlas Transportation", "Pioneer Logistics", "Redwood Freight", "Metro Haulage",
    "Prime Distribution", "Eagle Transport", "Horizon Freight", "United Cargo",
    "Coastal Logistics", "National Express", "Silver Road Transport", "Continental Freight",
    "Velocity Logistics", "Evergreen Carriers", "Interstate Transport", "Gateway Freight",
    "Apex Linehaul", "Keystone Freight", "Liberty Logistics", "TransCentral", "Arrow Transport",
    "Great Lakes Freight", "Sunbelt Carriers", "Pacific Haul", "Heartland Express", "Delta Logistics",
    "Meridian Freight", "CrossRoad Transport", "IronHorse Logistics", "Canyon Freight", "StarRoute",
    "OakLine Carriers", "Capital Transport", "Harbor Freightways", "Frontier Logistics", "Union Freight",
    "Peak Transport", "Blue Ridge Logistics", "Prairie Cargo", "Atlantic Carriers", "WestGate Freight",
    "Southern Linehaul", "Northeast Express", "MileStone Logistics", "Skyway Freight", "RoadLink Transport",
]
CUSTOMER_PREFIXES = [
    "FreshMart", "Value Foods", "Metro Grocery", "Home Essentials", "Premier Wholesale",
    "Urban Markets", "Regional Pharmacy", "Quick Commerce", "Industrial Supply", "Consumer Goods",
    "Harvest Foods", "Prime Retail", "Family Grocers", "HealthFirst", "MarketSquare",
    "Daily Essentials", "National Foods", "CarePoint", "TradeSource", "City Retail",
]
CATEGORIES = [
    ("Frozen Foods", "Frozen", 1.25), ("Dairy", "Chilled", 1.15),
    ("Produce", "Chilled", 1.35), ("Beverages", "Ambient", .88),
    ("Packaged Foods", "Ambient", .82), ("Household", "Ambient", .78),
    ("Personal Care", "Ambient", 1.08), ("Electronics", "Ambient", 1.45),
    ("Industrial Supplies", "Ambient", 1.55), ("Pet Products", "Ambient", .92),
]
ORIGINS = [
    ("Nashville Distribution Campus", "Nashville", "TN", 250),
    ("Orlando Cold Storage", "Orlando", "FL", 440),
    ("Birmingham Regional Hub", "Birmingham", "AL", 150),
    ("Columbia Crossdock", "Columbia", "SC", 215),
    ("Chattanooga Supplier Park", "Chattanooga", "TN", 120),
    ("Savannah Port Terminal", "Savannah", "GA", 248),
    ("Memphis Consolidation Hub", "Memphis", "TN", 384),
    ("Charlotte Fulfillment Center", "Charlotte", "NC", 244),
    ("Jacksonville Cold Storage", "Jacksonville", "FL", 346),
    ("Louisville Regional Hub", "Louisville", "KY", 420),
]


def db_url() -> str:
    value = os.getenv("DATABASE_URL", "postgresql://loct_app:loct_local_password@loct-db:5432/loct_unified_ops")
    return value.replace("postgresql+psycopg://", "postgresql://")


def clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def weekday_factor(day: date) -> float:
    return [1.08, 1.12, 1.10, 1.06, 1.02, .58, .45][day.weekday()]


def seasonal_factor(day: date) -> float:
    annual = 1.0 + .09 * math.sin((day.timetuple().tm_yday / 365.0) * 2 * math.pi - .7)
    return annual * (1.08 if day.day >= 27 else 1.0) * (1.08 if day.month in {3, 6, 9, 12} and day.day >= 24 else 1.0)


def allocate_counts(rng: random.Random, start: date, days: int, total: int) -> list[tuple[str, date]]:
    weighted: list[tuple[str, date, float]] = []
    for d in range(days):
        day = start + timedelta(days=d)
        for fid, *_rest, base_volume in FACILITIES:
            weighted.append((fid, day, base_volume * weekday_factor(day) * seasonal_factor(day) * clamp(rng.gauss(1, .08), .78, 1.24)))
    scale = total / sum(x[2] for x in weighted)
    counts = [max(1, round(x[2] * scale)) for x in weighted]
    delta = total - sum(counts)
    order = list(range(len(counts)))
    rng.shuffle(order)
    step = 1 if delta > 0 else -1
    for i in range(abs(delta)):
        idx = order[i % len(order)]
        if step > 0 or counts[idx] > 1:
            counts[idx] += step
    result: list[tuple[str, date]] = []
    for (fid, day, _), count in zip(weighted, counts):
        result.extend((fid, day) for _ in range(count))
    rng.shuffle(result)
    return result


def scheduled_at(rng: random.Random, day: date, inbound: bool) -> datetime:
    bucket = rng.choices([5.8, 8.8, 12.2, 15.3, 20.0], weights=[20, 36, 22, 18, 4])[0]
    h = clamp(rng.gauss(bucket + (-.35 if inbound else .35), 1.15), 3.5, 22.5)
    hour = int(h); minute = int((h-hour)*60)
    return datetime.combine(day, time(hour, minute), timezone.utc)


def profiles(rng: random.Random):
    carriers = []
    for idx, name in enumerate(CARRIER_NAMES, 1):
        quality = rng.betavariate(8.0, 2.2)
        on_time = clamp(68 + 30 * quality, 68, 97.5)
        carriers.append((f"CAR{idx:03d}", name, quality, round(on_time, 1)))
    customers = []
    for idx in range(1, 101):
        customers.append((f"CUS{idx:03d}", f"{CUSTOMER_PREFIXES[(idx-1)%len(CUSTOMER_PREFIXES)]} {idx:03d}"))
    return carriers, customers


def make_items(rng: random.Random, sku_count: int, pallets: int) -> list[dict]:
    sku_count = max(1, min(sku_count, 8))
    left = pallets
    items = []
    for i in range(sku_count):
        category, temp, complexity = rng.choice(CATEGORIES)
        p = left if i == sku_count - 1 else max(1, min(left-(sku_count-i-1), round(rng.uniform(1, max(1, left/(sku_count-i))))))
        left -= p
        weight = round(p * rng.uniform(650, 1350) * complexity, 1)
        items.append({"product_name": f"{category} Item {rng.randint(1,500):04d}", "sku": f"SKU-{rng.randint(1,500):05d}", "quantity": p*rng.randint(18,72), "pallets": p, "weight_lbs": weight, "temperature_zone": temp})
    return items


def risk_from(delay: int, congestion: float, reliability: float, weather: int) -> tuple[float, str, str]:
    score = clamp(12 + delay*1.15 + congestion*26 + (1-reliability)*34 + weather*.75, 4, 99)
    level = "Critical" if score >= 85 else "High" if score >= 70 else "Medium" if score >= 45 else "Low"
    cause = "Weather slowdown" if weather >= 8 else "Late origin departure" if delay >= 20 else "Dock congestion" if congestion >= .72 else "On schedule"
    return round(score, 1), level, cause


def generate_row(rng: random.Random, seq: int, fid: str, day: date, historical: bool, carriers, customers):
    facility = next(f for f in FACILITIES if f[0] == fid)
    inbound = rng.random() < .58
    scheduled = scheduled_at(rng, day, inbound)
    carrier_id, carrier_name, reliability, ontime = rng.choice(carriers)
    _customer_id, customer_name = rng.choice(customers)
    origin_name, origin_city, origin_state, base_distance = rng.choice(ORIGINS)
    pallets = int(clamp(rng.gauss(24 if inbound else 19, 8), 5, 52))
    skus = int(clamp(rng.gauss(7, 3), 1, min(18, pallets)))
    peak = 7 <= scheduled.hour <= 17
    congestion = clamp(rng.gauss(.46 + (.18 if peak else 0), .17), .05, .98)
    weather = 0 if rng.random() > .14 else rng.randint(3, 22)
    base_delay = max(-18, rng.gauss((1-reliability)*38 + congestion*9 + weather*.7 - 4, 11 + (1-reliability)*18))
    delay = int(round(base_delay))
    estimated = scheduled + timedelta(minutes=delay + rng.randint(-3, 4))
    actual = scheduled + timedelta(minutes=delay) if historical else None
    complexity = rng.choice(CATEGORIES)[2]
    service = int(clamp(18 + pallets*1.05*complexity + congestion*18 + rng.gauss(0, 6), 20, 105))
    sla = rng.choices([90, 120, 150], weights=[12, 76, 12])[0]
    risk_score, risk_level, root_cause = risk_from(max(0, delay), congestion, reliability, weather)
    exposure = round(max(0, delay + service - sla) / 60 * rng.choice([100, 125, 150, 180, 225]) * (1 + risk_score/100), 2)
    dock_no = 1 + ((seq + int(fid[-2:])) % 12)
    dock_id = f"D-{dock_no:02d}" if fid == "FAC001" else f"{fid}-D{dock_no:02d}"
    appt_type = "Inbound" if inbound else "Outbound"
    load_type = rng.choices(["Live Load", "Drop Trailer", "Cross-dock"], [72, 20, 8])[0]
    items = make_items(rng, skus, pallets)
    total_weight = round(sum(x["weight_lbs"] for x in items), 2)
    if historical:
        status = "completed"
        service_start = actual + timedelta(minutes=max(2, int(congestion*18)))
        service_end = service_start + timedelta(minutes=service)
        departed = service_end + timedelta(minutes=rng.randint(4, 18))
    else:
        now = datetime.now(timezone.utc)
        if estimated <= now:
            actual = estimated
            service_start = actual + timedelta(minutes=8)
            if service_start + timedelta(minutes=service) <= now:
                service_end = service_start + timedelta(minutes=service); departed = service_end + timedelta(minutes=8); status = "completed"
            elif service_start <= now:
                service_end = None; departed = None; status = "in_progress"
            else:
                service_start = service_end = departed = None; status = "arrived"
        else:
            service_start = service_end = departed = None
            status = "expected_late" if estimated > scheduled else "en_route"
    distance = max(25, int(base_distance * rng.uniform(.72, 1.35)))
    load_id = f"LD-{'H' if historical else 'F'}{seq:06d}"
    appointment_id = f"APP-{'H' if historical else 'F'}{seq:06d}"
    return {
        "facility": facility, "carrier_id": carrier_id, "carrier_name": carrier_name, "on_time": ontime,
        "load_id": load_id, "appointment_id": appointment_id, "origin_name": origin_name, "origin_city": origin_city,
        "origin_state": origin_state, "scheduled": scheduled, "estimated": estimated, "actual": actual,
        "status": status, "sla": sla, "service": service, "risk_score": risk_score, "risk_level": risk_level,
        "root_cause": root_cause, "exposure": exposure, "distance": distance, "dock_id": dock_id,
        "customer": customer_name, "appointment_type": appt_type, "load_type": load_type,
        "trailer": f"TRL-{rng.randint(10000,99999)}", "priority": 1 if risk_level == "Critical" else 2 if risk_level == "High" else 3,
        "pallets": pallets, "skus": skus, "weight": total_weight,
        "driver": f"Driver {rng.randint(1000,9999)}", "license": f"DL{rng.randint(1000000,9999999)}",
        "phone": f"+1-555-{rng.randint(100,999)}-{rng.randint(1000,9999)}", "tractor": f"TRC-{rng.randint(1000,9999)}",
        "items": items, "service_start": service_start, "service_end": service_end, "departed": departed,
    }


def copy_rows(cur, table: str, columns: list[str], rows: Iterable[tuple]):
    sql = f"COPY {table} ({','.join(columns)}) FROM STDIN"
    with cur.copy(sql) as cp:
        for row in rows:
            cp.write_row(row)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--replace", action="store_true")
    args = parser.parse_args()
    rng = random.Random(args.seed)
    carriers, customers = profiles(rng)
    today = datetime.now(timezone.utc).date()
    history_plan = allocate_counts(rng, today - timedelta(days=HISTORY_DAYS), HISTORY_DAYS, HISTORICAL_APPOINTMENTS)
    future_plan = allocate_counts(rng, today, FUTURE_DAYS, FUTURE_APPOINTMENTS)

    with psycopg.connect(db_url()) as conn:
        with conn.cursor() as cur:
            if args.replace:
                cur.execute("TRUNCATE route_telemetry, activity_log, alerts, recommendations, appointments, loads, docks, carriers, facilities RESTART IDENTITY CASCADE")
            # reference data
            for fid, name, city, state, lat, lon, _base in FACILITIES:
                cur.execute("INSERT INTO facilities(facility_id,facility_name,city,state,latitude,longitude,active) VALUES(%s,%s,%s,%s,%s,%s,true) ON CONFLICT(facility_id) DO UPDATE SET facility_name=EXCLUDED.facility_name,city=EXCLUDED.city,state=EXCLUDED.state,latitude=EXCLUDED.latitude,longitude=EXCLUDED.longitude,active=true", (fid,name,city,state,lat,lon))
                for n in range(1, 13):
                    dock_id=f"D-{n:02d}" if fid == "FAC001" else f"{fid}-D{n:02d}"
                    cur.execute("INSERT INTO docks(dock_id,facility_id,dock_name,status,utilization_pct,available_at) VALUES(%s,%s,%s,'ready',%s,now()) ON CONFLICT(dock_id) DO NOTHING", (dock_id,fid,f"Dock {n:02d}",round(rng.uniform(18,86),1)))
            for cid, name, quality, ontime in carriers:
                cur.execute("INSERT INTO carriers(carrier_id,carrier_name,reliability_score,on_time_pct,total_loads) VALUES(%s,%s,%s,%s,0) ON CONFLICT(carrier_id) DO UPDATE SET carrier_name=EXCLUDED.carrier_name,reliability_score=EXCLUDED.reliability_score,on_time_pct=EXCLUDED.on_time_pct", (cid,name,round(68+30*quality,1),ontime))

            carrier_counts = Counter()
            batch_loads=[]; batch_appts=[]
            def flush():
                nonlocal batch_loads,batch_appts
                if not batch_loads: return
                copy_rows(cur,"loads",["load_id","origin_name","origin_city","origin_state","destination_name","destination_city","destination_state","carrier_id","status","planned_departure","actual_departure","estimated_arrival","distance_miles","risk_score","risk_level","root_cause","financial_exposure"],batch_loads)
                copy_rows(cur,"appointments",["appointment_id","load_id","facility_id","dock_id","scheduled_time","estimated_arrival","actual_arrival","status","sla_minutes","predicted_duration_minutes","detention_cost_per_hour","customer_name","appointment_type","load_type","trailer_number","priority","pallet_count","sku_count","total_weight_lbs","driver_name","driver_license","driver_license_state","driver_phone","tractor_number","original_scheduled_time","reschedule_count","edit_count","service_start","service_end","departed_at","shipment_items"],batch_appts)
                batch_loads=[];batch_appts=[]
            for historical, plan in ((True, history_plan),(False, future_plan)):
                for seq,(fid,day) in enumerate(plan,1):
                    r=generate_row(rng,seq,fid,day,historical,carriers,customers); carrier_counts[r["carrier_id"]]+=1
                    dest=next(f for f in FACILITIES if f[0]==fid)
                    planned=r["scheduled"]-timedelta(hours=max(2,r["distance"]//55)); actual_departure=planned+timedelta(minutes=rng.randint(-8,28))
                    load_status="completed" if historical or r["status"]=="completed" else ("at_facility" if r["actual"] else "in_transit")
                    batch_loads.append((r["load_id"],r["origin_name"],r["origin_city"],r["origin_state"],dest[1],dest[2],dest[3],r["carrier_id"],load_status,planned,actual_departure,r["estimated"],r["distance"],r["risk_score"],r["risk_level"],r["root_cause"],r["exposure"]))
                    batch_appts.append((r["appointment_id"],r["load_id"],fid,r["dock_id"],r["scheduled"],r["estimated"],r["actual"],r["status"],r["sla"],r["service"],rng.choice([100,125,150,180,225]),r["customer"],r["appointment_type"],r["load_type"],r["trailer"],r["priority"],r["pallets"],r["skus"],r["weight"],r["driver"],r["license"],r["origin_state"],r["phone"],r["tractor"],r["scheduled"],0,0,r["service_start"],r["service_end"],r["departed"],json.dumps(r["items"])))
                    if len(batch_loads)>=5000: flush()
                flush()

            for cid,count in carrier_counts.items():
                cur.execute("UPDATE carriers SET total_loads=%s WHERE carrier_id=%s",(count,cid))

            # Seed live telemetry/recommendations/alerts only for current operating horizon.
            cur.execute("""
                SELECT a.appointment_id,a.load_id,a.facility_id,a.dock_id,a.scheduled_time,a.estimated_arrival,l.risk_score,l.risk_level,l.root_cause,l.financial_exposure,l.origin_city,l.origin_state
                FROM appointments a JOIN loads l ON l.load_id=a.load_id
                WHERE a.scheduled_time BETWEEN now()-interval '3 hours' AND now()+interval '36 hours'
                ORDER BY l.risk_score DESC LIMIT 1200
            """)
            live=cur.fetchall()
            tel_rows=[]; rec_rows=[]; alert_rows=[]
            for i,row in enumerate(live,1):
                appt_id,load_id,fid,dock_id,scheduled,eta,risk_score,risk_level,cause,exposure,origin_city,origin_state=row
                dest=next(f for f in FACILITIES if f[0]==fid)
                late=max(0,int((eta-scheduled).total_seconds()/60))
                distance=max(1,round(max(0,(eta-datetime.now(timezone.utc)).total_seconds()/3600)*rng.uniform(48,63),1))
                speed=round(rng.uniform(18,68) if distance>2 else rng.uniform(3,12),1)
                route_status="major_disruption" if risk_level=="Critical" else "delayed" if risk_level=="High" else "weather_watch" if cause=="Weather slowdown" else "on_route"
                lat=dest[4]+rng.uniform(-1.8,1.8);lon=dest[5]+rng.uniform(-1.8,1.8)
                tel_rows.append((load_id,lat,lon,speed,rng.randint(0,359),distance,max(0,late),0,route_status,f"I-{'75' if fid=='FAC001' else '40'} near {origin_city}",f"{dest[2]} inbound gate",datetime.now(timezone.utc)-timedelta(seconds=rng.randint(1,180))))
                if i<=180 and risk_level in {"Critical","High","Medium"}:
                    rec_rows.append((f"REC-LIVE-{i:04d}",appt_id,"Reassign to available dock" if i%2==0 else "Prioritize unload sequence","Live ETA and warehouse pressure indicate a recoverable conflict.","dock_reassignment" if i%2==0 else "sequence_priority",("D-02" if fid=="FAC001" else f"{fid}-D02") if i%2==0 else None,12+(i%5)*5,round(max(350,float(exposure)*.72+500),2),1+(i%3),82+(i%15),"pending",datetime.now(timezone.utc),None))
                if i<=220 and risk_level in {"Critical","High"}:
                    alert_rows.append((f"ALT-LIVE-{i:04d}",appt_id,risk_level.lower(),"Predicted dock conflict" if cause=="Dock congestion" else "Expected late arrival",f"Live telemetry indicates {cause.lower()} with {late} minutes of arrival variance.",False,datetime.now(timezone.utc)))
            copy_rows(cur,"route_telemetry",["load_id","latitude","longitude","speed_mph","heading_degrees","distance_remaining_miles","traffic_delay_minutes","weather_delay_minutes","route_status","current_location","next_waypoint","recorded_at"],tel_rows)
            if rec_rows: copy_rows(cur,"recommendations",["recommendation_id","appointment_id","title","rationale","action_type","target_dock_id","delay_recovered_minutes","cost_avoided","loads_protected","confidence","status","created_at","decided_at"],rec_rows)
            if alert_rows: copy_rows(cur,"alerts",["alert_id","appointment_id","severity","title","message","acknowledged","created_at"],alert_rows)
            cur.execute("CREATE INDEX IF NOT EXISTS ix_appointments_facility_schedule ON appointments(facility_id, scheduled_time)")
            cur.execute("CREATE INDEX IF NOT EXISTS ix_appointments_status_schedule ON appointments(status, scheduled_time)")
            cur.execute("CREATE INDEX IF NOT EXISTS ix_loads_risk_status ON loads(risk_level, risk_score DESC, status)")
            cur.execute("CREATE INDEX IF NOT EXISTS ix_route_telemetry_load_recorded ON route_telemetry(load_id, recorded_at DESC)")
        conn.commit()
        with conn.cursor() as cur:
            cur.execute("SELECT count(*),min(scheduled_time),max(scheduled_time) FROM appointments")
            count,min_d,max_d=cur.fetchone()
            print(f"Seeded {count:,} appointments from {min_d.date()} through {max_d.date()}.")
            print(f"Historical target: {HISTORICAL_APPOINTMENTS:,}; future planning horizon: {FUTURE_DAYS} days / {FUTURE_APPOINTMENTS:,} appointments.")

if __name__ == "__main__":
    main()
