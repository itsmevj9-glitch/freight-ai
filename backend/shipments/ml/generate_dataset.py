from pathlib import Path
import numpy as np
import pandas as pd
from .features import (
    CITIES,
    CARGO_TYPES,
    FEATURES,
    MONSOON_MONTHS,
    DELAY_THRESHOLD_HOURS,
    distance_km,
)

N = 3000
rng = np.random.default_rng(42)
CARGO_RISK = {
    "general": 0,
    "perishable": 1.5,
    "fragile": 1,
    "hazardous": 2.5,
    "bulk": 1,
}
STAGE_FRACTION = {
    1: 0.1,
    2: 0.4,
    3: 0.75,
}  # how much of the final delay is visible at each stage

rows = []
cities = list(CITIES)
for _ in range(N):
    origin, dest = rng.choice(cities, 2, replace=False)
    dist = distance_km(origin, dest)
    cargo = str(rng.choice(CARGO_TYPES, p=[0.4, 0.15, 0.15, 0.1, 0.2]))
    weight = float(rng.integers(100, 20000))
    planned = max(6, int(round(dist / rng.uniform(32, 60))))  # planned transit hours
    month, weekday = int(rng.integers(1, 13)), int(rng.integers(0, 7))
    monsoon = int(month in MONSOON_MONTHS)
    req_speed = dist / planned
    tight = max(0, req_speed - 42) / 18  # 0 = relaxed plan, 1 = very tight plan

    # Hidden "true" delay in hours, with random noise so it is not perfectly predictable
    mu = (
        -8
        + 0.002 * dist
        + 8 * tight
        + 4 * monsoon
        + CARGO_RISK[cargo]
        + 0.0002 * weight
        + (1.5 if weekday >= 5 else 0)
    )
    final_delay = rng.normal(mu, 5)

    stage = int(rng.integers(1, 4))  # snapshot taken after 1, 2 or 3 milestones
    lag = STAGE_FRACTION[stage] * final_delay + rng.normal(0, 1.5)

    rows.append(
        {
            "distance_km": dist,
            "weight_kg": weight,
            "planned_transit_hours": planned,
            "required_speed_kmh": round(req_speed, 2),
            "booking_month": month,
            "monsoon": monsoon,
            "booking_weekday": weekday,
            "stage": stage,
            "delay_so_far_hours": round(lag, 1),
            "cargo_type": cargo,
            "final_delay_hours": round(final_delay, 1),
            "delayed": int(final_delay > DELAY_THRESHOLD_HOURS),
        }
    )

df = pd.DataFrame(rows, columns=FEATURES + ["final_delay_hours", "delayed"])
out = Path(__file__).parent / "data"
out.mkdir(exist_ok=True)
df.to_csv(out / "shipments_simulated.csv", index=False)
print(f'Saved {len(df)} rows. Delayed share: {df["delayed"].mean():.1%}')
