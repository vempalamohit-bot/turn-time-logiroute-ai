from __future__ import annotations

import argparse
import json
import math
import os
import random
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Iterable
from zoneinfo import ZoneInfo

import psycopg


DEFAULT_SEED = 20260827
HISTORY_DAYS = 365
HISTORICAL_APPOINTMENTS = 150_000
FUTURE_DAYS = 45
FUTURE_APPOINTMENTS = 22_000


@dataclass(frozen=True)
class Facility:
    facility_id: str
    name: str
    city: str
    state: str
    lat: float
    lon: float
    timezone_name: str
    base_volume: int


@dataclass(frozen=True)
class Lane:
    name: str
    city: str
    state: str
    lat: float
    lon: float
    highway: str
    miles: int
    lane_risk: float


FACILITIES = [
    Facility("FAC001", "Atlanta Distribution Center", "Atlanta", "GA", 33.7490, -84.3880, "America/New_York", 55),
    Facility("FAC002", "Dallas Distribution Center", "Dallas", "TX", 32.7767, -96.7970, "America/Chicago", 62),
    Facility("FAC003", "Chicago Distribution Center", "Chicago", "IL", 41.8781, -87.6298, "America/Chicago", 58),
    Facility("FAC004", "New Jersey Distribution Center", "Newark", "NJ", 40.7357, -74.1724, "America/New_York", 60),
    Facility("FAC005", "Los Angeles Distribution Center", "Los Angeles", "CA", 34.0522, -118.2437, "America/Los_Angeles", 68),
    Facility("FAC006", "Miami Distribution Center", "Miami", "FL", 25.7617, -80.1918, "America/New_York", 44),
    Facility("FAC007", "Seattle Distribution Center", "Seattle", "WA", 47.6062, -122.3321, "America/Los_Angeles", 42),
    Facility("FAC008", "Phoenix Distribution Center", "Phoenix", "AZ", 33.4484, -112.0740, "America/Phoenix", 47),
    Facility("FAC009", "Denver Distribution Center", "Denver", "CO", 39.7392, -104.9903, "America/Denver", 45),
    Facility("FAC010", "Houston Distribution Center", "Houston", "TX", 29.7604, -95.3698, "America/Chicago", 57),
]

FACILITY_BY_ID = {f.facility_id: f for f in FACILITIES}

# Production-like domestic lanes. Coordinates and highway labels are used to
# keep distance, current location, route progress, and ETA internally coherent.
LANES: dict[str, list[Lane]] = {
    "FAC001": [
        Lane("Savannah Port Terminal", "Savannah", "GA", 32.0809, -81.0912, "I-16 / I-75", 248, 0.07),
        Lane("Nashville Supplier Campus", "Nashville", "TN", 36.1627, -86.7816, "I-24 / I-75", 250, 0.08),
        Lane("Birmingham Regional Hub", "Birmingham", "AL", 33.5186, -86.8104, "I-20", 147, 0.06),
        Lane("Charlotte Consolidation Center", "Charlotte", "NC", 35.2271, -80.8431, "I-85", 245, 0.09),
        Lane("Jacksonville Cold Storage", "Jacksonville", "FL", 30.3322, -81.6557, "I-95 / I-75", 346, 0.08),
        Lane("Memphis Freight Campus", "Memphis", "TN", 35.1495, -90.0490, "I-22 / I-20", 384, 0.10),
    ],
    "FAC002": [
        Lane("Houston Port Logistics Park", "Houston", "TX", 29.7604, -95.3698, "I-45", 239, 0.09),
        Lane("San Antonio Supplier Park", "San Antonio", "TX", 29.4241, -98.4936, "I-35", 274, 0.07),
        Lane("Austin Distribution Campus", "Austin", "TX", 30.2672, -97.7431, "I-35", 195, 0.08),
        Lane("Oklahoma City Crossdock", "Oklahoma City", "OK", 35.4676, -97.5164, "I-35", 206, 0.10),
        Lane("Little Rock Regional Hub", "Little Rock", "AR", 34.7465, -92.2896, "I-30", 319, 0.08),
    ],
    "FAC003": [
        Lane("Indianapolis Consolidation Hub", "Indianapolis", "IN", 39.7684, -86.1581, "I-65", 184, 0.08),
        Lane("Detroit Supplier Campus", "Detroit", "MI", 42.3314, -83.0458, "I-94", 283, 0.11),
        Lane("Milwaukee Distribution Campus", "Milwaukee", "WI", 43.0389, -87.9065, "I-94", 92, 0.06),
        Lane("St. Louis Regional Hub", "St. Louis", "MO", 38.6270, -90.1994, "I-55", 297, 0.09),
        Lane("Columbus Supplier Park", "Columbus", "OH", 39.9612, -82.9988, "I-65 / I-70", 360, 0.08),
    ],
    "FAC004": [
        Lane("Allentown Distribution Campus", "Allentown", "PA", 40.6023, -75.4714, "I-78", 90, 0.07),
        Lane("Baltimore Port Logistics Park", "Baltimore", "MD", 39.2904, -76.6122, "I-95", 190, 0.10),
        Lane("Philadelphia Supplier Campus", "Philadelphia", "PA", 39.9526, -75.1652, "I-95", 90, 0.09),
        Lane("Harrisburg Regional Hub", "Harrisburg", "PA", 40.2732, -76.8867, "I-78 / I-81", 167, 0.08),
        Lane("Richmond Consolidation Center", "Richmond", "VA", 37.5407, -77.4360, "I-95", 332, 0.11),
    ],
    "FAC005": [
        Lane("Ontario Inland Empire Hub", "Ontario", "CA", 34.0633, -117.6509, "I-10", 40, 0.12),
        Lane("San Diego Supplier Campus", "San Diego", "CA", 32.7157, -117.1611, "I-5", 120, 0.10),
        Lane("Bakersfield Consolidation Hub", "Bakersfield", "CA", 35.3733, -119.0187, "I-5", 112, 0.09),
        Lane("Las Vegas Regional Hub", "Las Vegas", "NV", 36.1699, -115.1398, "I-15", 270, 0.11),
        Lane("Fresno Distribution Campus", "Fresno", "CA", 36.7378, -119.7871, "CA-99 / I-5", 220, 0.08),
    ],
    "FAC006": [
        Lane("Orlando Cold Storage", "Orlando", "FL", 28.5383, -81.3792, "Florida Turnpike", 235, 0.10),
        Lane("Tampa Supplier Campus", "Tampa", "FL", 27.9506, -82.4572, "I-75", 280, 0.10),
        Lane("Jacksonville Regional Hub", "Jacksonville", "FL", 30.3322, -81.6557, "I-95", 347, 0.09),
        Lane("Fort Myers Crossdock", "Fort Myers", "FL", 26.6406, -81.8723, "I-75", 160, 0.07),
    ],
    "FAC007": [
        Lane("Portland Supplier Campus", "Portland", "OR", 45.5152, -122.6784, "I-5", 174, 0.09),
        Lane("Spokane Regional Hub", "Spokane", "WA", 47.6588, -117.4260, "I-90", 279, 0.10),
        Lane("Yakima Consolidation Center", "Yakima", "WA", 46.6021, -120.5059, "I-82 / I-90", 142, 0.08),
        Lane("Vancouver Distribution Campus", "Vancouver", "WA", 45.6387, -122.6615, "I-5", 168, 0.08),
    ],
    "FAC008": [
        Lane("Tucson Supplier Campus", "Tucson", "AZ", 32.2226, -110.9747, "I-10", 116, 0.07),
        Lane("Las Vegas Regional Hub", "Las Vegas", "NV", 36.1699, -115.1398, "US-93", 300, 0.10),
        Lane("San Bernardino Consolidation Hub", "San Bernardino", "CA", 34.1083, -117.2898, "I-10", 325, 0.11),
        Lane("El Paso Supplier Park", "El Paso", "TX", 31.7619, -106.4850, "I-10", 430, 0.10),
    ],
    "FAC009": [
        Lane("Colorado Springs Supplier Campus", "Colorado Springs", "CO", 38.8339, -104.8214, "I-25", 70, 0.06),
        Lane("Cheyenne Regional Hub", "Cheyenne", "WY", 41.1400, -104.8202, "I-25", 102, 0.08),
        Lane("Grand Junction Consolidation Hub", "Grand Junction", "CO", 39.0639, -108.5506, "I-70", 243, 0.10),
        Lane("Albuquerque Supplier Campus", "Albuquerque", "NM", 35.0844, -106.6504, "I-25", 449, 0.10),
    ],
    "FAC010": [
        Lane("San Antonio Supplier Park", "San Antonio", "TX", 29.4241, -98.4936, "I-10", 197, 0.08),
        Lane("Dallas Distribution Campus", "Dallas", "TX", 32.7767, -96.7970, "I-45", 239, 0.09),
        Lane("Austin Consolidation Center", "Austin", "TX", 30.2672, -97.7431, "US-290", 165, 0.08),
        Lane("Baton Rouge Regional Hub", "Baton Rouge", "LA", 30.4515, -91.1871, "I-10", 270, 0.11),
        Lane("Corpus Christi Supplier Campus", "Corpus Christi", "TX", 27.8006, -97.3964, "US-59", 210, 0.09),
    ],
}

# Fictional but enterprise-plausible parties. They are intentionally synthetic,
# while their operating characteristics are stable and correlated.
CARRIERS = [
    ("NorthStar Transport", "national", 0.955),
    ("BlueLine Logistics", "national", 0.925),
    ("Heartland Express", "regional", 0.910),
    ("Rapid Freight", "regional", 0.885),
    ("Canyon Freight", "regional", 0.905),
    ("Metro Haulage", "regional", 0.875),
    ("Coastal Express", "regional", 0.895),
    ("Prairie Cargo", "regional", 0.900),
    ("TransCentral", "national", 0.930),
    ("Silver Road Transport", "regional", 0.865),
    ("Summit Carriers", "national", 0.915),
    ("Gateway Freight", "national", 0.905),
    ("Redwood Freight", "regional", 0.890),
    ("Pioneer Logistics", "national", 0.920),
    ("Atlas Transportation", "national", 0.935),
    ("Evergreen Carriers", "regional", 0.900),
    ("Interstate Transport", "national", 0.910),
    ("Liberty Logistics", "national", 0.925),
    ("Apex Linehaul", "regional", 0.880),
    ("RoadLink Transport", "regional", 0.895),
]

CUSTOMERS = [
    ("FreshMart Stores", "grocery", 1.10),
    ("Metro Retail Group", "retail", 1.00),
    ("Regional Pharmacy Network", "pharmacy", 0.88),
    ("Premier Wholesale Foods", "grocery", 1.08),
    ("Urban Markets", "grocery", 1.02),
    ("Consumer Goods Cooperative", "cpg", 1.00),
    ("Daily Essentials", "retail", 0.95),
    ("MarketSquare Retail", "retail", 1.03),
    ("Harvest Foods", "grocery", 1.12),
    ("CarePoint Health Supply", "pharmacy", 0.82),
    ("Home Essentials Group", "retail", 0.92),
    ("Industrial Supply Partners", "industrial", 1.15),
    ("Prime Retail Network", "retail", 1.00),
    ("Family Grocers", "grocery", 1.06),
    ("TradeSource Distribution", "industrial", 1.08),
]

PRODUCTS = [
    # name, temp zone, pallet weight, handling complexity, unload rate pallets/hr
    ("Frozen Foods", "Frozen", 1450, 1.28, 16),
    ("Dairy", "Chilled", 1325, 1.18, 18),
    ("Fresh Produce", "Chilled", 1200, 1.25, 17),
    ("Beverages", "Ambient", 1800, 1.05, 21),
    ("Packaged Foods", "Ambient", 1250, 0.95, 23),
    ("Household Goods", "Ambient", 1100, 0.92, 24),
    ("Personal Care", "Ambient", 950, 0.98, 23),
    ("Electronics", "Ambient", 780, 1.16, 19),
    ("Industrial Supplies", "Ambient", 1700, 1.22, 16),
    ("Pet Products", "Ambient", 1350, 1.00, 21),
]


def db_url() -> str:
    value = os.getenv(
        "DATABASE_URL",
        "postgresql://loct_app:loct_local_password@loct-db:5432/loct_unified_ops",
    )
    return value.replace("postgresql+psycopg://", "postgresql://")


def clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


def weighted_choice(rng: random.Random, values, weights):
    return rng.choices(values, weights=weights, k=1)[0]


def weekday_factor(day: date) -> float:
    return [1.09, 1.13, 1.12, 1.08, 1.01, 0.62, 0.48][day.weekday()]


def seasonal_factor(day: date) -> float:
    # modest seasonality + month-end / quarter-end lift.
    doy = day.timetuple().tm_yday
    annual = 1.0 + 0.08 * math.sin((doy / 365.0) * 2 * math.pi - 0.7)
    month_end = 1.07 if day.day >= 27 else 1.0
    quarter_end = 1.08 if day.month in {3, 6, 9, 12} and day.day >= 24 else 1.0
    holiday_peak = 1.12 if day.month in {11, 12} else 1.0
    return annual * month_end * quarter_end * holiday_peak


def allocate_counts(
    rng: random.Random,
    start: date,
    days: int,
    total: int,
) -> list[tuple[str, date]]:
    weighted: list[tuple[str, date, float]] = []
    for offset in range(days):
        day = start + timedelta(days=offset)
        for facility in FACILITIES:
            noise = clamp(rng.gauss(1.0, 0.055), 0.84, 1.18)
            weight = (
                facility.base_volume
                * weekday_factor(day)
                * seasonal_factor(day)
                * noise
            )
            weighted.append((facility.facility_id, day, weight))

    scale = total / sum(row[2] for row in weighted)
    raw = [row[2] * scale for row in weighted]
    counts = [max(1, int(math.floor(v))) for v in raw]

    delta = total - sum(counts)
    residual_order = sorted(
        range(len(raw)),
        key=lambda i: (raw[i] - math.floor(raw[i]), rng.random()),
        reverse=True,
    )
    for idx in residual_order[: max(0, delta)]:
        counts[idx] += 1

    # defensive exactness
    while sum(counts) > total:
        idx = max(range(len(counts)), key=lambda i: counts[i])
        if counts[idx] > 1:
            counts[idx] -= 1
    while sum(counts) < total:
        counts[rng.randrange(len(counts))] += 1

    result: list[tuple[str, date]] = []
    for (facility_id, day, _), count in zip(weighted, counts):
        result.extend((facility_id, day) for _ in range(count))
    rng.shuffle(result)
    return result


def scheduled_local_time(
    rng: random.Random,
    day: date,
    appointment_type: str,
    facility: Facility,
) -> datetime:
    # Actual appointment books tend to have receiving waves around shift starts
    # and shipping waves later in the day.
    if appointment_type == "Inbound":
        centers = [5.5, 7.5, 9.5, 13.0, 15.5, 19.0]
        weights = [12, 25, 27, 17, 14, 5]
    else:
        centers = [6.5, 9.0, 12.5, 15.0, 17.5, 20.0]
        weights = [6, 14, 20, 25, 25, 10]

    hour_value = clamp(
        rng.gauss(weighted_choice(rng, centers, weights), 0.72),
        3.5,
        22.5,
    )
    hour = int(hour_value)
    minute = int(round((hour_value - hour) * 60 / 5) * 5)
    if minute >= 60:
        hour += 1
        minute = 0

    tz = ZoneInfo(facility.timezone_name)
    local_dt = datetime.combine(day, time(hour % 24, minute), tzinfo=tz)
    return local_dt.astimezone(timezone.utc)


def weather_delay_minutes(
    rng: random.Random,
    facility: Facility,
    day: date,
) -> int:
    # Simplified climatology sufficient for synthetic production/demo data.
    severe_prob = {
        "FL": 0.12,
        "GA": 0.09,
        "TX": 0.10,
        "IL": 0.08,
        "NJ": 0.08,
        "WA": 0.10,
        "CO": 0.08,
        "CA": 0.05,
        "AZ": 0.04,
    }.get(facility.state, 0.07)

    if day.month in {12, 1, 2} and facility.state in {"IL", "NJ", "CO", "WA"}:
        severe_prob += 0.08
    if day.month in {6, 7, 8, 9} and facility.state in {"FL", "GA", "TX"}:
        severe_prob += 0.06

    if rng.random() > severe_prob:
        return 0
    return int(clamp(rng.gammavariate(2.0, 5.0), 2, 35))


def peak_congestion(local_hour: float, weekday: int, rng: random.Random) -> float:
    morning = math.exp(-((local_hour - 8.0) ** 2) / 6.0)
    afternoon = math.exp(-((local_hour - 15.0) ** 2) / 8.0)
    weekend_discount = 0.65 if weekday >= 5 else 1.0
    return clamp(
        (0.16 + 0.40 * morning + 0.34 * afternoon) * weekend_discount
        + rng.gauss(0, 0.06),
        0.04,
        0.95,
    )


def build_carriers(rng: random.Random):
    result = []
    for idx, (name, scope, base_reliability) in enumerate(CARRIERS, 1):
        reliability = clamp(base_reliability + rng.gauss(0, 0.012), 0.80, 0.98)
        on_time_pct = round(clamp(100 * reliability - rng.uniform(0.8, 3.5), 76, 97.5), 1)
        result.append(
            {
                "carrier_id": f"CAR{idx:03d}",
                "name": name,
                "scope": scope,
                "reliability": reliability,
                "on_time_pct": on_time_pct,
            }
        )
    return result


def customer_profiles():
    result = []
    for idx, (name, segment, complexity) in enumerate(CUSTOMERS, 1):
        result.append(
            {
                "customer_id": f"CUS{idx:03d}",
                "name": name,
                "segment": segment,
                "complexity": complexity,
            }
        )
    return result


def select_carrier(rng: random.Random, carriers, lane: Lane):
    # Longer lanes favor national carriers. Shorter lanes favor regional fleets.
    national_bias = clamp((lane.miles - 150) / 350, 0.0, 1.0)
    weights = []
    for c in carriers:
        scope_factor = (
            1.35 if c["scope"] == "national" and national_bias > 0.45
            else 1.25 if c["scope"] == "regional" and national_bias <= 0.45
            else 0.90
        )
        weights.append(scope_factor * c["reliability"] ** 3)
    return weighted_choice(rng, carriers, weights)


def make_items(
    rng: random.Random,
    pallets: int,
    customer_segment: str,
) -> tuple[list[dict], int, float, str, float]:
    # Grocery/pharmacy have a larger probability of chilled/frozen freight.
    preferred = {
        "grocery": {"Frozen", "Chilled"},
        "pharmacy": {"Chilled"},
    }.get(customer_segment, {"Ambient"})

    sku_count = int(clamp(rng.gauss(5.5, 2.2), 1, min(10, pallets)))
    chosen = []
    for _ in range(sku_count):
        candidates = PRODUCTS
        weights = [
            2.0 if p[1] in preferred else 1.0
            for p in candidates
        ]
        chosen.append(weighted_choice(rng, candidates, weights))

    portions = [1] * sku_count
    for _ in range(pallets - sku_count):
        portions[rng.randrange(sku_count)] += 1

    items = []
    total_weight = 0.0
    complexity_weighted = 0.0
    dominant_temp = Counter()

    for idx, (product, pallets_for_item) in enumerate(zip(chosen, portions), 1):
        name, temp_zone, pallet_weight, complexity, unload_rate = product
        weight = pallets_for_item * pallet_weight * rng.uniform(0.88, 1.12)
        quantity = pallets_for_item * rng.randint(24, 72)
        total_weight += weight
        complexity_weighted += pallets_for_item * complexity
        dominant_temp[temp_zone] += pallets_for_item

        items.append(
            {
                "product_name": f"{name} - Lot {rng.randint(1000, 9999)}",
                "sku": f"SKU-{rng.randint(10000, 99999)}",
                "quantity": quantity,
                "pallets": pallets_for_item,
                "weight_lbs": round(weight, 1),
                "temperature_zone": temp_zone,
                "lot_code": f"L{rng.randint(100000, 999999)}",
            }
        )

    dominant_zone = dominant_temp.most_common(1)[0][0]
    avg_complexity = complexity_weighted / pallets
    unload_rate = sum(
        portions[i] * chosen[i][4] for i in range(sku_count)
    ) / pallets

    return (
        items,
        sku_count,
        round(total_weight, 1),
        dominant_zone,
        avg_complexity * (20 / unload_rate),
    )


def interpolate(
    origin_lat: float,
    origin_lon: float,
    dest_lat: float,
    dest_lon: float,
    progress: float,
) -> tuple[float, float]:
    progress = clamp(progress, 0.0, 1.0)
    return (
        origin_lat + (dest_lat - origin_lat) * progress,
        origin_lon + (dest_lon - origin_lon) * progress,
    )


def risk_from(
    late_minutes: int,
    congestion: float,
    reliability: float,
    weather: int,
    traffic: int,
    service_pressure: float,
) -> tuple[float, str, str]:
    score = clamp(
        8
        + late_minutes * 1.05
        + congestion * 22
        + (1 - reliability) * 55
        + weather * 0.85
        + traffic * 0.75
        + service_pressure * 12,
        3,
        99,
    )

    if score >= 85:
        level = "Critical"
    elif score >= 70:
        level = "High"
    elif score >= 45:
        level = "Medium"
    else:
        level = "Low"

    # Root cause follows the dominant contributing factor.
    candidates = {
        "Weather slowdown": weather * 1.0,
        "Traffic congestion": traffic * 0.9,
        "Late origin departure": late_minutes * 0.75,
        "Dock congestion": congestion * 28,
        "Extended service requirement": service_pressure * 22,
    }
    root = max(candidates, key=candidates.get)
    if max(candidates.values()) < 8:
        root = "On schedule"

    return round(score, 1), level, root


def generate_record(
    rng: random.Random,
    seq: int,
    facility_id: str,
    day: date,
    historical: bool,
    carriers,
    customers,
    now: datetime,
):
    facility = FACILITY_BY_ID[facility_id]
    lane = rng.choice(LANES[facility_id])
    carrier = select_carrier(rng, carriers, lane)
    customer = rng.choice(customers)

    appointment_type = weighted_choice(
        rng,
        ["Inbound", "Outbound"],
        [62, 38],
    )

    scheduled = scheduled_local_time(
        rng,
        day,
        appointment_type,
        facility,
    )

    local_scheduled = scheduled.astimezone(ZoneInfo(facility.timezone_name))
    local_hour = local_scheduled.hour + local_scheduled.minute / 60

    congestion = peak_congestion(
        local_hour,
        local_scheduled.weekday(),
        rng,
    )
    weather = weather_delay_minutes(
        rng,
        facility,
        day,
    )

    pallets = int(
        clamp(
            rng.gauss(
                24 if appointment_type == "Inbound" else 19,
                7.5,
            ),
            5,
            48,
        )
    )

    (
        shipment_items,
        sku_count,
        total_weight,
        temp_zone,
        handling_factor,
    ) = make_items(
        rng,
        pallets,
        customer["segment"],
    )

    # Trailer / load type correlated with pallet count and temperature.
    if temp_zone in {"Frozen", "Chilled"}:
        load_type = weighted_choice(rng, ["Live Load", "Drop Trailer"], [88, 12])
    elif pallets >= 34:
        load_type = weighted_choice(rng, ["Live Load", "Drop Trailer", "Cross-dock"], [56, 34, 10])
    else:
        load_type = weighted_choice(rng, ["Live Load", "Drop Trailer", "Cross-dock"], [70, 20, 10])

    # Commercial speed is lower than cruising speed because it includes urban
    # approach, fuel/rest effects, and terminal transitions.
    base_avg_speed = clamp(
        rng.gauss(51 if lane.miles > 250 else 47, 3.8),
        39,
        58,
    )
    base_travel_minutes = lane.miles / base_avg_speed * 60

    # Planned departure is designed to hit appointment with 20-45 min buffer.
    planned_buffer = rng.randint(20, 45)
    planned_departure = scheduled - timedelta(
        minutes=base_travel_minutes + planned_buffer
    )

    carrier_origin_variance = rng.gauss(
        (1 - carrier["reliability"]) * 55 - 4,
        8 + (1 - carrier["reliability"]) * 30,
    )
    origin_departure_delay = int(
        round(
            clamp(
                carrier_origin_variance
                + lane.lane_risk * rng.uniform(0, 18),
                -18,
                65,
            )
        )
    )

    actual_departure = planned_departure + timedelta(
        minutes=origin_departure_delay
    )

    rush_factor = congestion * rng.uniform(5, 24)
    lane_traffic = int(
        clamp(
            rng.gauss(
                lane.lane_risk * 18 + rush_factor,
                4.5,
            ),
            0,
            38,
        )
    )

    travel_variance = rng.gauss(0, max(3, lane.miles / 110))
    predicted_travel = max(
        30,
        base_travel_minutes
        + lane_traffic
        + weather
        + travel_variance,
    )

    estimated_arrival = actual_departure + timedelta(
        minutes=predicted_travel
    )

    # Historical actual arrival deviates modestly from the last forecast.
    if historical:
        actual_arrival = estimated_arrival + timedelta(
            minutes=int(round(rng.gauss(0, 4.5)))
        )
    else:
        actual_arrival = None

    arrival_reference = actual_arrival or estimated_arrival
    late_minutes = max(
        0,
        int(
            (
                arrival_reference - scheduled
            ).total_seconds()
            / 60
        ),
    )

    base_minutes = 12 + pallets / max(10, 22 / max(0.7, handling_factor)) * 2.0
    service_minutes = int(
        clamp(
            base_minutes
            + pallets * 0.75 * handling_factor
            + congestion * 16
            + customer["complexity"] * 6
            + rng.gauss(0, 5),
            22,
            105,
        )
    )

    sla_minutes = weighted_choice(
        rng,
        [90, 120, 150],
        [18 if load_type == "Live Load" else 8, 72, 10 if load_type == "Live Load" else 20],
    )

    service_pressure = clamp(
        (service_minutes - 45) / 45,
        0,
        1,
    )

    risk_score, risk_level, root_cause = risk_from(
        late_minutes,
        congestion,
        carrier["reliability"],
        weather,
        lane_traffic,
        service_pressure,
    )

    detention_rate = weighted_choice(
        rng,
        [95, 110, 125, 150, 175, 200],
        [5, 16, 28, 27, 16, 8],
    )

    excess_minutes = max(
        0,
        late_minutes
        + service_minutes
        - sla_minutes,
    )

    exposure = round(
        excess_minutes
        / 60
        * detention_rate
        * (1 + risk_score / 140),
        2,
    )

    # Chilled/frozen loads prefer the first four docks; ambient spreads across 12.
    if temp_zone in {"Frozen", "Chilled"}:
        dock_number = 1 + (seq % 4)
    else:
        dock_number = 1 + ((seq * 7 + int(facility_id[-2:])) % 12)

    dock_id = (
        f"D-{dock_number:02d}"
        if facility_id == "FAC001"
        else f"{facility_id}-D{dock_number:02d}"
    )

    load_id = f"LD-P{seq:07d}"
    appointment_id = f"APP-P{seq:07d}"

    trailer_prefix = "RFR" if temp_zone in {"Frozen", "Chilled"} else "TRL"
    trailer_number = f"{trailer_prefix}-{rng.randint(10000, 99999)}"
    tractor_number = f"TRC-{rng.randint(1000, 9999)}"

    # Fictional driver data; consistent format, no real PII.
    driver_number = rng.randint(10000, 99999)
    driver_name = f"Driver {driver_number}"
    driver_license = f"SYN{rng.randint(1000000, 9999999)}"
    driver_phone = f"+1-555-{rng.randint(200, 899)}-{rng.randint(1000, 9999)}"

    service_start = None
    service_end = None
    departed_at = None

    if historical:
        gate_wait = int(clamp(rng.gauss(5 + congestion * 12, 4), 1, 35))
        service_start = actual_arrival + timedelta(minutes=gate_wait)
        service_end = service_start + timedelta(minutes=service_minutes)
        departed_at = service_end + timedelta(minutes=int(clamp(rng.gauss(8, 4), 2, 25)))
        status = "completed"
        load_status = "completed"
    else:
        # Make today's/current-window rows operational rather than all "future".
        if estimated_arrival <= now:
            actual_arrival = estimated_arrival + timedelta(minutes=int(round(rng.gauss(0, 2))))
            gate_wait = int(clamp(rng.gauss(6 + congestion * 10, 3), 2, 25))
            service_start_candidate = actual_arrival + timedelta(minutes=gate_wait)

            if service_start_candidate + timedelta(minutes=service_minutes) <= now:
                service_start = service_start_candidate
                service_end = service_start + timedelta(minutes=service_minutes)
                departed_at = service_end + timedelta(minutes=8)
                status = "completed"
                load_status = "completed"
            elif service_start_candidate <= now:
                service_start = service_start_candidate
                status = "in_progress"
                load_status = "at_facility"
            else:
                status = "arrived"
                load_status = "at_facility"
        else:
            status = "expected_late" if estimated_arrival > scheduled else "en_route"
            load_status = "in_transit"

    priority = (
        1
        if risk_level == "Critical"
        else 2
        if risk_level == "High"
        else 3
        if risk_level == "Medium"
        else 4
    )

    return {
        "appointment_id": appointment_id,
        "load_id": load_id,
        "facility": facility,
        "lane": lane,
        "carrier": carrier,
        "customer": customer,
        "scheduled": scheduled,
        "planned_departure": planned_departure,
        "actual_departure": actual_departure,
        "estimated_arrival": estimated_arrival,
        "actual_arrival": actual_arrival,
        "status": status,
        "load_status": load_status,
        "sla_minutes": sla_minutes,
        "service_minutes": service_minutes,
        "detention_rate": detention_rate,
        "risk_score": risk_score,
        "risk_level": risk_level,
        "root_cause": root_cause,
        "exposure": exposure,
        "appointment_type": appointment_type,
        "load_type": load_type,
        "dock_id": dock_id,
        "priority": priority,
        "pallet_count": pallets,
        "sku_count": sku_count,
        "total_weight": total_weight,
        "shipment_items": shipment_items,
        "trailer_number": trailer_number,
        "tractor_number": tractor_number,
        "driver_name": driver_name,
        "driver_license": driver_license,
        "driver_phone": driver_phone,
        "service_start": service_start,
        "service_end": service_end,
        "departed_at": departed_at,
        "weather_delay": weather,
        "traffic_delay": lane_traffic,
        "temp_zone": temp_zone,
    }


def copy_rows(
    cur,
    table: str,
    columns: list[str],
    rows: Iterable[tuple],
):
    if not rows:
        return
    sql = f"COPY {table} ({','.join(columns)}) FROM STDIN"
    with cur.copy(sql) as cp:
        for row in rows:
            cp.write_row(row)


def seed_reference_data(cur, rng: random.Random, carriers):
    for facility in FACILITIES:
        cur.execute(
            """
            INSERT INTO facilities(
                facility_id, facility_name, city, state,
                latitude, longitude, active
            )
            VALUES(%s,%s,%s,%s,%s,%s,true)
            ON CONFLICT(facility_id) DO UPDATE SET
                facility_name=EXCLUDED.facility_name,
                city=EXCLUDED.city,
                state=EXCLUDED.state,
                latitude=EXCLUDED.latitude,
                longitude=EXCLUDED.longitude,
                active=true
            """,
            (
                facility.facility_id,
                facility.name,
                facility.city,
                facility.state,
                facility.lat,
                facility.lon,
            ),
        )

        for dock_no in range(1, 13):
            dock_id = (
                f"D-{dock_no:02d}"
                if facility.facility_id == "FAC001"
                else f"{facility.facility_id}-D{dock_no:02d}"
            )

            # first four docks skew higher utilization because cold-chain freight
            # is preferentially assigned there.
            base_util = rng.uniform(35, 70) if dock_no <= 4 else rng.uniform(20, 62)
            cur.execute(
                """
                INSERT INTO docks(
                    dock_id, facility_id, dock_name, status,
                    utilization_pct, available_at
                )
                VALUES(%s,%s,%s,'ready',%s,now())
                ON CONFLICT(dock_id) DO UPDATE SET
                    facility_id=EXCLUDED.facility_id,
                    dock_name=EXCLUDED.dock_name,
                    utilization_pct=EXCLUDED.utilization_pct,
                    available_at=EXCLUDED.available_at
                """,
                (
                    dock_id,
                    facility.facility_id,
                    f"Dock {dock_no:02d}",
                    round(base_util, 1),
                ),
            )

    for carrier in carriers:
        cur.execute(
            """
            INSERT INTO carriers(
                carrier_id, carrier_name, reliability_score,
                on_time_pct, total_loads
            )
            VALUES(%s,%s,%s,%s,0)
            ON CONFLICT(carrier_id) DO UPDATE SET
                carrier_name=EXCLUDED.carrier_name,
                reliability_score=EXCLUDED.reliability_score,
                on_time_pct=EXCLUDED.on_time_pct
            """,
            (
                carrier["carrier_id"],
                carrier["name"],
                round(carrier["reliability"] * 100, 1),
                carrier["on_time_pct"],
            ),
        )


def seed_live_layer(
    cur,
    rng: random.Random,
    now: datetime,
):
    cur.execute(
        """
        SELECT
            a.appointment_id,
            a.load_id,
            a.facility_id,
            a.dock_id,
            a.scheduled_time,
            a.estimated_arrival,
            a.actual_arrival,
            a.status,
            l.origin_name,
            l.origin_city,
            l.origin_state,
            l.distance_miles,
            l.risk_score,
            l.risk_level,
            l.root_cause,
            l.financial_exposure,
            c.carrier_name
        FROM appointments a
        JOIN loads l ON l.load_id = a.load_id
        JOIN carriers c ON c.carrier_id = l.carrier_id
        WHERE a.scheduled_time BETWEEN now() - interval '4 hours'
                                  AND now() + interval '36 hours'
        ORDER BY a.scheduled_time
        LIMIT 2500
        """
    )

    rows = cur.fetchall()
    telemetry = []
    recommendations = []
    alerts = []

    for idx, row in enumerate(rows, 1):
        (
            appointment_id,
            load_id,
            facility_id,
            dock_id,
            scheduled,
            eta,
            actual_arrival,
            status,
            origin_name,
            origin_city,
            origin_state,
            distance_miles,
            risk_score,
            risk_level,
            root_cause,
            exposure,
            carrier_name,
        ) = row

        facility = FACILITY_BY_ID[facility_id]
        lane = next(
            (
                l
                for l in LANES[facility_id]
                if l.city == origin_city and l.state == origin_state
            ),
            LANES[facility_id][0],
        )

        remaining_seconds = max(
            0,
            (eta - now).total_seconds(),
        )

        if actual_arrival:
            progress = 1.0
            remaining_distance = 0.5
            speed = rng.uniform(0, 7)
        else:
            # ETA-derived progress is consistent with the lane mileage.
            effective_speed = clamp(rng.gauss(48, 5), 34, 62)
            remaining_distance = clamp(
                remaining_seconds / 3600 * effective_speed,
                1.0,
                float(distance_miles),
            )
            progress = clamp(
                1 - remaining_distance / max(1, float(distance_miles)),
                0.02,
                0.98,
            )
            speed = clamp(rng.gauss(54, 7), 18, 68)

        lat, lon = interpolate(
            lane.lat,
            lane.lon,
            facility.lat,
            facility.lon,
            progress,
        )

        # small lateral jitter keeps overlapping vehicles visible without
        # breaking geographic plausibility.
        lat += rng.uniform(-0.015, 0.015)
        lon += rng.uniform(-0.015, 0.015)

        late_minutes = max(
            0,
            int((eta - scheduled).total_seconds() / 60),
        )

        traffic = int(
            clamp(
                late_minutes * rng.uniform(0.2, 0.5)
                + lane.lane_risk * 10,
                0,
                35,
            )
        )

        weather = (
            int(clamp(late_minutes * rng.uniform(0.1, 0.25), 0, 22))
            if root_cause == "Weather slowdown"
            else 0
        )

        if status in {"arrived", "in_progress", "completed"}:
            route_status = "arrived"
        elif remaining_distance <= 5:
            route_status = "arriving"
        elif risk_level == "Critical":
            route_status = "major_disruption"
        elif risk_level == "High":
            route_status = "delayed"
        elif weather >= 8:
            route_status = "weather_watch"
        else:
            route_status = "on_route"

        current_location = (
            f"{remaining_distance:.1f} mi from {facility.city}, {facility.state}"
            if remaining_distance > 1
            else f"Approaching {facility.name}"
        )

        next_waypoint = (
            f"{facility.city} inbound gate via {lane.highway}"
        )

        telemetry.append(
            (
                load_id,
                round(lat, 6),
                round(lon, 6),
                round(speed, 1),
                rng.randint(0, 359),
                round(remaining_distance, 2),
                traffic,
                weather,
                route_status,
                current_location,
                next_waypoint,
                now - timedelta(seconds=rng.randint(0, 25)),
            )
        )

        if risk_level in {"Critical", "High", "Medium"} and idx <= 400:
            if root_cause == "Dock congestion":
                title = "Reassign to compatible lower-utilization dock"
                action_type = "dock_reassignment"
            elif root_cause in {"Traffic congestion", "Late origin departure"}:
                title = "Protect arrival slot and prioritize unload sequence"
                action_type = "sequence_priority"
            else:
                title = "Pre-stage labor for recovery window"
                action_type = "labor_pre_stage"

            delay_recovered = int(
                clamp(
                    8 + float(risk_score) * 0.22 + rng.gauss(0, 3),
                    6,
                    38,
                )
            )
            cost_avoided = round(
                max(
                    250,
                    min(
                        float(exposure) * rng.uniform(0.45, 0.82) + rng.uniform(120, 480),
                        5500,
                    ),
                ),
                2,
            )
            confidence = round(
                clamp(76 + float(risk_score) * 0.17 + rng.gauss(0, 2), 76, 96),
                1,
            )

            recommendations.append(
                (
                    f"REC-PROD-{idx:05d}",
                    appointment_id,
                    title,
                    (
                        f"{carrier_name} is projected at {risk_level.lower()} risk "
                        f"because of {root_cause.lower()}. This action protects the "
                        "current dock plan and reduces modeled SLA exposure."
                    ),
                    action_type,
                    dock_id if action_type != "dock_reassignment" else (
                        "D-02" if facility_id == "FAC001" else f"{facility_id}-D02"
                    ),
                    delay_recovered,
                    cost_avoided,
                    1 + (idx % 3),
                    confidence,
                    "pending",
                    now,
                    None,
                )
            )

        if risk_level in {"Critical", "High"} and idx <= 500:
            alerts.append(
                (
                    f"ALT-PROD-{idx:05d}",
                    appointment_id,
                    risk_level.lower(),
                    "Live route exception requires review",
                    (
                        f"{carrier_name} / {load_id}: {root_cause}. "
                        f"Current ETA variance is {late_minutes} minutes; "
                        f"modeled exposure is ${float(exposure):,.0f}."
                    ),
                    False,
                    now,
                )
            )

    copy_rows(
        cur,
        "route_telemetry",
        [
            "load_id",
            "latitude",
            "longitude",
            "speed_mph",
            "heading_degrees",
            "distance_remaining_miles",
            "traffic_delay_minutes",
            "weather_delay_minutes",
            "route_status",
            "current_location",
            "next_waypoint",
            "recorded_at",
        ],
        telemetry,
    )

    copy_rows(
        cur,
        "recommendations",
        [
            "recommendation_id",
            "appointment_id",
            "title",
            "rationale",
            "action_type",
            "target_dock_id",
            "delay_recovered_minutes",
            "cost_avoided",
            "loads_protected",
            "confidence",
            "status",
            "created_at",
            "decided_at",
        ],
        recommendations,
    )

    copy_rows(
        cur,
        "alerts",
        [
            "alert_id",
            "appointment_id",
            "severity",
            "title",
            "message",
            "acknowledged",
            "created_at",
        ],
        alerts,
    )


def main():
    parser = argparse.ArgumentParser(
        description="Seed production-grade synthetic Turn Time + LogiRoute data."
    )
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument(
        "--replace",
        action="store_true",
        help="Replace the current CT operational dataset.",
    )
    args = parser.parse_args()

    rng = random.Random(args.seed)
    carriers = build_carriers(rng)
    customers = customer_profiles()

    now = datetime.now(timezone.utc)
    today = now.date()

    historical_plan = allocate_counts(
        rng,
        today - timedelta(days=HISTORY_DAYS),
        HISTORY_DAYS,
        HISTORICAL_APPOINTMENTS,
    )
    future_plan = allocate_counts(
        rng,
        today,
        FUTURE_DAYS,
        FUTURE_APPOINTMENTS,
    )

    with psycopg.connect(db_url()) as conn:
        with conn.cursor() as cur:
            if args.replace:
                cur.execute(
                    """
                    TRUNCATE
                        route_telemetry,
                        activity_log,
                        alerts,
                        recommendations,
                        appointments,
                        loads,
                        docks,
                        carriers,
                        facilities
                    RESTART IDENTITY CASCADE
                    """
                )

            seed_reference_data(
                cur,
                rng,
                carriers,
            )

            carrier_counts = Counter()
            batch_loads: list[tuple] = []
            batch_appointments: list[tuple] = []

            load_columns = [
                "load_id",
                "origin_name",
                "origin_city",
                "origin_state",
                "destination_name",
                "destination_city",
                "destination_state",
                "carrier_id",
                "status",
                "planned_departure",
                "actual_departure",
                "estimated_arrival",
                "distance_miles",
                "risk_score",
                "risk_level",
                "root_cause",
                "financial_exposure",
            ]

            appointment_columns = [
                "appointment_id",
                "load_id",
                "facility_id",
                "dock_id",
                "scheduled_time",
                "estimated_arrival",
                "actual_arrival",
                "status",
                "sla_minutes",
                "predicted_duration_minutes",
                "detention_cost_per_hour",
                "customer_name",
                "appointment_type",
                "load_type",
                "trailer_number",
                "priority",
                "pallet_count",
                "sku_count",
                "total_weight_lbs",
                "driver_name",
                "driver_license",
                "driver_license_state",
                "driver_phone",
                "tractor_number",
                "original_scheduled_time",
                "reschedule_count",
                "edit_count",
                "service_start",
                "service_end",
                "departed_at",
                "shipment_items",
            ]

            def flush():
                nonlocal batch_loads, batch_appointments
                if not batch_loads:
                    return
                copy_rows(
                    cur,
                    "loads",
                    load_columns,
                    batch_loads,
                )
                copy_rows(
                    cur,
                    "appointments",
                    appointment_columns,
                    batch_appointments,
                )
                batch_loads = []
                batch_appointments = []

            global_seq = 0

            for historical, plan in (
                (True, historical_plan),
                (False, future_plan),
            ):
                for facility_id, day in plan:
                    global_seq += 1
                    record = generate_record(
                        rng,
                        global_seq,
                        facility_id,
                        day,
                        historical,
                        carriers,
                        customers,
                        now,
                    )

                    carrier_counts[
                        record["carrier"]["carrier_id"]
                    ] += 1

                    facility = record["facility"]
                    lane = record["lane"]

                    batch_loads.append(
                        (
                            record["load_id"],
                            lane.name,
                            lane.city,
                            lane.state,
                            facility.name,
                            facility.city,
                            facility.state,
                            record["carrier"]["carrier_id"],
                            record["load_status"],
                            record["planned_departure"],
                            record["actual_departure"],
                            record["estimated_arrival"],
                            lane.miles,
                            record["risk_score"],
                            record["risk_level"],
                            record["root_cause"],
                            record["exposure"],
                        )
                    )

                    batch_appointments.append(
                        (
                            record["appointment_id"],
                            record["load_id"],
                            facility_id,
                            record["dock_id"],
                            record["scheduled"],
                            record["estimated_arrival"],
                            record["actual_arrival"],
                            record["status"],
                            record["sla_minutes"],
                            record["service_minutes"],
                            record["detention_rate"],
                            record["customer"]["name"],
                            record["appointment_type"],
                            record["load_type"],
                            record["trailer_number"],
                            record["priority"],
                            record["pallet_count"],
                            record["sku_count"],
                            record["total_weight"],
                            record["driver_name"],
                            record["driver_license"],
                            lane.state,
                            record["driver_phone"],
                            record["tractor_number"],
                            record["scheduled"],
                            0,
                            0,
                            record["service_start"],
                            record["service_end"],
                            record["departed_at"],
                            json.dumps(record["shipment_items"]),
                        )
                    )

                    if len(batch_loads) >= 5000:
                        flush()

                flush()

            for carrier_id, total_loads in carrier_counts.items():
                cur.execute(
                    """
                    UPDATE carriers
                    SET total_loads=%s
                    WHERE carrier_id=%s
                    """,
                    (
                        total_loads,
                        carrier_id,
                    ),
                )

            seed_live_layer(
                cur,
                rng,
                now,
            )

            # Query paths used by the CT UI.
            cur.execute(
                """
                CREATE INDEX IF NOT EXISTS ix_appointments_facility_schedule
                ON appointments(facility_id, scheduled_time)
                """
            )
            cur.execute(
                """
                CREATE INDEX IF NOT EXISTS ix_appointments_status_schedule
                ON appointments(status, scheduled_time)
                """
            )
            cur.execute(
                """
                CREATE INDEX IF NOT EXISTS ix_loads_risk_status
                ON loads(risk_level, risk_score DESC, status)
                """
            )
            cur.execute(
                """
                CREATE INDEX IF NOT EXISTS ix_route_telemetry_load_recorded
                ON route_telemetry(load_id, recorded_at DESC)
                """
            )

        conn.commit()

        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    count(*),
                    min(scheduled_time),
                    max(scheduled_time)
                FROM appointments
                """
            )
            count, min_time, max_time = cur.fetchone()

            cur.execute(
                """
                SELECT count(DISTINCT facility_id)
                FROM appointments
                """
            )
            facility_count = cur.fetchone()[0]

            cur.execute(
                """
                SELECT count(*)
                FROM route_telemetry
                """
            )
            live_points = cur.fetchone()[0]

            print(
                f"Seeded {count:,} production-grade synthetic appointments "
                f"across {facility_count} facilities."
            )
            print(
                f"Coverage: {min_time.date()} through {max_time.date()}."
            )
            print(
                f"Historical: {HISTORICAL_APPOINTMENTS:,}; "
                f"planning horizon: {FUTURE_DAYS} days / "
                f"{FUTURE_APPOINTMENTS:,} appointments."
            )
            print(
                f"Initial live telemetry points: {live_points:,}."
            )


if __name__ == "__main__":
    main()
