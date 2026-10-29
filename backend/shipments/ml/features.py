import math

# Reference table so free-text city names can be turned into a distance
CITIES = {
    'kochi': (9.9312, 76.2673), 'thiruvananthapuram': (8.5241, 76.9366),
    'coimbatore': (11.0168, 76.9558), 'chennai': (13.0827, 80.2707),
    'bangalore': (12.9716, 77.5946), 'hyderabad': (17.3850, 78.4867),
    'mumbai': (19.0760, 72.8777), 'pune': (18.5204, 73.8567),
    'ahmedabad': (23.0225, 72.5714), 'delhi': (28.6139, 77.2090),
    'kolkata': (22.5726, 88.3639), 'jaipur': (26.9124, 75.7873),
    'visakhapatnam': (17.6868, 83.2185), 'nagpur': (21.1458, 79.0882),
}
ALIASES = {'cochin': 'kochi', 'ernakulam': 'kochi', 'trivandrum': 'thiruvananthapuram',
           'bengaluru': 'bangalore', 'new delhi': 'delhi', 'madras': 'chennai'}

ROAD_FACTOR = 1.3            # road distance is longer than the straight line
DEFAULT_DISTANCE_KM = 800    # used when a city is not in the table
MONSOON_MONTHS = (6, 7, 8, 9)
DELAY_THRESHOLD_HOURS = 6    # "delayed" = delivered more than 6 h after plan

CARGO_TYPES = ['general', 'perishable', 'fragile', 'hazardous', 'bulk']
NUMERIC_FEATURES = ['distance_km', 'weight_kg', 'planned_transit_hours', 'required_speed_kmh',
                    'booking_month', 'monsoon', 'booking_weekday', 'stage', 'delay_so_far_hours']
CATEGORICAL_FEATURES = ['cargo_type']
FEATURES = NUMERIC_FEATURES + CATEGORICAL_FEATURES

# The detailed freight milestones are grouped into four phases. The model was trained on
# stage 1 to 3, so the stage is the furthest phase reached, not the number of milestones.
PHASE_STAGE = {'booked': 1, 'dispatched': 2, 'in_transit': 3, 'delivered': 4}


def _lookup(name):
    key = (name or '').split(',')[0].strip().lower()
    return CITIES.get(ALIASES.get(key, key))


def distance_km(origin, destination):
    a, b = _lookup(origin), _lookup(destination)
    if not a or not b:
        return DEFAULT_DISTANCE_KM
    lat1, lon1, lat2, lon2 = map(math.radians, [*a, *b])
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return round(2 * 6371 * math.asin(math.sqrt(h)) * ROAD_FACTOR, 1)


def shipment_to_features(shipment):
    """Turn a Shipment (with its milestones) into one row of model input."""
    from django.utils import timezone
    now = timezone.now()

    ms = sorted(shipment.milestones.all(), key=lambda m: m.sequence)
    done = [m for m in ms if m.actual_at]
    pending = next((m for m in ms if not m.actual_at), None)

    # How far behind plan is the shipment? Take the worst of three confirmed signals:
    # the last completed step's delay, a revision the administrator recorded, and the
    # next step being overdue against the original plan.
    lag = done[-1].delay_hours if done else 0.0
    if shipment.estimated_arrival and shipment.scheduled_arrival:
        lag = max(lag, (shipment.estimated_arrival - shipment.scheduled_arrival).total_seconds() / 3600)
    if pending and pending.expected_at < now:
        lag = max(lag, (now - pending.expected_at).total_seconds() / 3600)

    dist = distance_km(shipment.origin, shipment.destination)
    planned = max(int(shipment.planned_transit_hours), 1)
    created = shipment.created_at
    stage = max((PHASE_STAGE.get(m.name, 1) for m in done), default=1)
    return {
        'distance_km': dist,
        'weight_kg': float(shipment.weight_kg),
        'planned_transit_hours': planned,
        'required_speed_kmh': round(dist / planned, 2),
        'booking_month': created.month,
        'monsoon': int(created.month in MONSOON_MONTHS),
        'booking_weekday': created.weekday(),
        'stage': stage,
        'delay_so_far_hours': float(max(lag, 0.0)),
        'cargo_type': shipment.cargo_type,
    }
