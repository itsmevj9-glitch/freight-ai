from functools import lru_cache
from pathlib import Path
import joblib
import pandas as pd
from ..models import Prediction
from .features import FEATURES, shipment_to_features

MODEL_PATH = Path(__file__).parent / "artifacts" / "delay_model.joblib"


def risk_level(p):
    return "high" if p >= 0.6 else "medium" if p >= 0.35 else "low"


@lru_cache(maxsize=1)
def load_model():
    return joblib.load(MODEL_PATH) if MODEL_PATH.exists() else None


def refresh_predictions(shipments):
    """Score active shipments in one batch and store the result. Returns {shipment.pk: {...}}."""
    bundle = load_model()
    active = [s for s in shipments if s.status != "delivered"]
    if bundle is None or not active:
        return {}

    rows = [shipment_to_features(s) for s in active]
    probs = bundle["pipeline"].predict_proba(pd.DataFrame(rows, columns=FEATURES))[:, 1]

    out = {}
    for s, f, p in zip(active, rows, probs):
        p = float(p)
        level = risk_level(p)
        Prediction.objects.update_or_create(
            shipment=s,
            stage=f["stage"],
            defaults={
                "delay_probability": round(p, 3),
                "risk_level": level,
                "lag_hours": round(f["delay_so_far_hours"], 1),
                "model_name": bundle["name"],
            },
        )
        # drop the stale prefetched copy so the serializer sees the new prediction
        getattr(s, "_prefetched_objects_cache", {}).pop("predictions", None)
        out[s.pk] = {"delay_probability": p, "risk_level": level}
    return out
