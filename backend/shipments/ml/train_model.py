import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import GradientBoostingClassifier, GradientBoostingRegressor, RandomForestClassifier
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (accuracy_score, confusion_matrix, f1_score, mean_absolute_error,
                             precision_score, r2_score, recall_score, roc_auc_score)
from sklearn.model_selection import cross_val_score, train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from .features import (CATEGORICAL_FEATURES, DELAY_THRESHOLD_HOURS,
                       FEATURES, NUMERIC_FEATURES)

BASE = Path(__file__).parent
MODELS = {
    'Logistic Regression': LogisticRegression(max_iter=1000, class_weight='balanced'),
    'Random Forest': RandomForestClassifier(n_estimators=150, max_depth=10, min_samples_leaf=5,
                                            class_weight='balanced', random_state=42),
    'Gradient Boosting': GradientBoostingClassifier(random_state=42),
}


def build(model):
    pre = ColumnTransformer([
        ('num', StandardScaler(), NUMERIC_FEATURES),
        ('cat', OneHotEncoder(handle_unknown='ignore'), CATEGORICAL_FEATURES),
    ])
    return Pipeline([('pre', pre), ('model', model)])


def main():
    df = pd.read_csv(BASE / 'data' / 'shipments_simulated.csv')
    X, y = df[FEATURES], df['delayed']
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, stratify=y, random_state=42)

    # ---- 1. classifier: probability that the shipment arrives more than 6 hours late
    results, best = {}, (None, -1, None)
    print(f'{"Model":<22}{"CV F1":>8}{"Acc":>8}{"Prec":>8}{"Recall":>8}{"F1":>8}{"AUC":>8}')
    for name, model in MODELS.items():
        pipe = build(model)
        cv_f1 = cross_val_score(pipe, X_train, y_train, cv=5, scoring='f1').mean()
        pipe.fit(X_train, y_train)
        pred = pipe.predict(X_test)
        proba = pipe.predict_proba(X_test)[:, 1]
        m = {
            'cv_f1': cv_f1,
            'accuracy': accuracy_score(y_test, pred),
            'precision': precision_score(y_test, pred),
            'recall': recall_score(y_test, pred),
            'f1': f1_score(y_test, pred),
            'roc_auc': roc_auc_score(y_test, proba),
            'confusion_matrix': confusion_matrix(y_test, pred).tolist(),
        }
        results[name] = {k: (round(v, 4) if isinstance(v, float) else v) for k, v in m.items()}
        print(f'{name:<22}{m["cv_f1"]:>8.3f}{m["accuracy"]:>8.3f}{m["precision"]:>8.3f}'
              f'{m["recall"]:>8.3f}{m["f1"]:>8.3f}{m["roc_auc"]:>8.3f}')
        if cv_f1 > best[1]:          # choose using cross-validation, not the test set
            best = (name, cv_f1, pipe)

    name, _, pipe = best
    imp = permutation_importance(pipe, X_test, y_test, scoring='f1', n_repeats=5, random_state=42)
    importance = dict(sorted(((f, round(float(v), 4)) for f, v in zip(FEATURES, imp.importances_mean)),
                             key=lambda t: -t[1]))

    # ---- 2. regressor: expected delay in hours (how late versus the plan; negative means early)
    ytr, yte = df.loc[X_train.index, 'final_delay_hours'], df.loc[X_test.index, 'final_delay_hours']
    reg = build(GradientBoostingRegressor(random_state=42))
    reg.fit(X_train, ytr)
    rp = reg.predict(X_test)
    reg_metrics = {'mae_hours': round(float(mean_absolute_error(yte, rp)), 2),
                   'r2': round(float(r2_score(yte, rp)), 3),
                   'baseline_mae_hours': round(float(mean_absolute_error(yte, np.full(len(yte), ytr.median()))), 2)}
    print(f'\nDelay-hours regressor: MAE {reg_metrics["mae_hours"]} h '
          f'(always guessing the median would give {reg_metrics["baseline_mae_hours"]} h), R2 {reg_metrics["r2"]}')

    # typical values, used to explain a single prediction ("what if this feature were typical?")
    medians = {f: float(X_train[f].median()) for f in NUMERIC_FEATURES}
    medians.update({f: str(X_train[f].mode()[0]) for f in CATEGORICAL_FEATURES})

    out = BASE / 'artifacts'
    out.mkdir(exist_ok=True)
    joblib.dump({'pipeline': pipe, 'name': name, 'features': FEATURES,
                 'threshold_hours': DELAY_THRESHOLD_HOURS,
                 'regressor': reg, 'regressor_name': 'Gradient Boosting Regressor', 'medians': medians},
                out / 'delay_model.joblib')
    (out / 'metrics.json').write_text(json.dumps(
        {'best_model': name, 'models': results, 'feature_importance': importance,
         'delay_hours_regressor': reg_metrics,
         'train_rows': len(X_train), 'test_rows': len(X_test)}, indent=2))

    print(f'\nBest classifier: {name} (saved to artifacts/delay_model.joblib)')
    print('Confusion matrix [[TN, FP], [FN, TP]]:', results[name]['confusion_matrix'])
    print('Most important features:', list(importance.items())[:5])


if __name__ == '__main__':
    main()
