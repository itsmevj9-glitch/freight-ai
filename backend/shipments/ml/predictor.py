from functools import lru_cache
from pathlib import Path

import joblib
import pandas as pd

from ..models import Prediction
from .features import FEATURES, shipment_to_features

MODEL_PATH = Path(__file__).parent / 'artifacts' / 'delay_model.joblib'
LABELS = {
    'distance_km': 'Route distance', 'weight_kg': 'Cargo weight', 'planned_transit_hours': 'Planned transit time',
    'required_speed_kmh': 'Average speed the plan needs', 'booking_month': 'Month of booking',
    'monsoon': 'Monsoon season', 'booking_weekday': 'Day of the week booked', 'stage': 'Journey stage',
    'delay_so_far_hours': 'Delay so far', 'cargo_type': 'Cargo type',
}
MIN_EFFECT_HOURS = 0.5       # smaller effects are not worth showing
STALE_LAG_HOURS = 1.0        # re-predict only if the delay so far has moved by this much


def risk_level(p):
    return 'high' if p >= 0.6 else 'medium' if p >= 0.35 else 'low'


@lru_cache(maxsize=1)
def load_model():
    return joblib.load(MODEL_PATH) if MODEL_PATH.exists() else None


def _explain(reg, medians, row, base):
    """Model-agnostic explanation: swap one feature at a time for a typical value and see how many
    hours the prediction moves. Positive effect means this feature adds delay for this shipment."""
    variants = []
    for f in FEATURES:
        alt = dict(row)
        alt[f] = medians[f]
        variants.append(alt)
    preds = reg.predict(pd.DataFrame(variants, columns=FEATURES))
    effects = [{'feature': f, 'label': LABELS[f], 'value': row[f], 'effect_hours': round(float(base - p), 1)}
               for f, p in zip(FEATURES, preds)]
    effects = [e for e in effects if abs(e['effect_hours']) >= MIN_EFFECT_HOURS]
    return sorted(effects, key=lambda e: -abs(e['effect_hours']))[:4]


def _from_stored(p):
    return {'delay_probability': p.delay_probability, 'risk_level': p.risk_level,
            'predicted_delay_hours': p.predicted_delay_hours}


def refresh_predictions(shipments, force=False):
    """Score active shipments and store the result. Returns {shipment.pk: {...}}.

    A shipment is only re-scored when its inputs have really changed (a new journey stage, or the
    delay so far moved by an hour or more) or when `force` is set after a confirmed operational
    event. Otherwise the stored prediction is returned, so loading a dashboard never rewrites data."""
    bundle = load_model()
    active = [s for s in shipments if s.status not in ('delivered', 'cancelled')]
    if bundle is None or not active:
        return {}
    reg = bundle.get('regressor')

    rows = [shipment_to_features(s) for s in active]
    out, todo = {}, []
    for s, f in zip(active, rows):
        stored = next((p for p in s.predictions.all() if p.stage == f['stage']), None)
        fresh = (stored is not None and not force
                 and abs(stored.lag_hours - f['delay_so_far_hours']) < STALE_LAG_HOURS
                 and (reg is None or stored.predicted_delay_hours is not None))
        if fresh:
            out[s.pk] = _from_stored(stored)
        else:
            todo.append((s, f))
    if not todo:
        return out

    frame = pd.DataFrame([f for _, f in todo], columns=FEATURES)
    probs = bundle['pipeline'].predict_proba(frame)[:, 1]
    hours = reg.predict(frame) if reg is not None else [None] * len(todo)

    for (s, f), p, h in zip(todo, probs, hours):
        p = float(p)
        level = risk_level(p)
        h = round(float(h), 1) if h is not None else None
        factors = _explain(reg, bundle['medians'], f, float(h)) if reg is not None and 'medians' in bundle else []
        Prediction.objects.update_or_create(
            shipment=s, stage=f['stage'],
            defaults={'delay_probability': round(p, 3), 'risk_level': level,
                      'lag_hours': round(f['delay_so_far_hours'], 1), 'predicted_delay_hours': h,
                      'factors': factors, 'model_name': bundle['name']},
        )
        getattr(s, '_prefetched_objects_cache', {}).pop('predictions', None)   # drop the stale prefetched copy
        out[s.pk] = {'delay_probability': p, 'risk_level': level, 'predicted_delay_hours': h}
    return out
