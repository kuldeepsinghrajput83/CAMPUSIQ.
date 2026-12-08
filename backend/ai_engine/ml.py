"""Thin scikit-learn layer: train -> store in DB -> load (cached) -> predict + per-feature contributions."""
import io

import joblib
import numpy as np
from django.conf import settings
from django.db import transaction
from rest_framework.exceptions import ValidationError
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, precision_score, recall_score, roc_auc_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from .models import TrainedModel

ALGORITHMS = ("logistic", "forest")
_CACHE = {}


def build_pipeline(algorithm):
    if algorithm == "logistic":
        clf = LogisticRegression(class_weight="balanced", max_iter=1000)
    elif algorithm == "forest":
        clf = RandomForestClassifier(n_estimators=200, max_depth=4, min_samples_leaf=3, class_weight="balanced_subsample", random_state=42)
    else:
        raise ValidationError({"algorithm": f"Use one of {ALGORITHMS}."})
    return Pipeline([("imputer", SimpleImputer(strategy="median", keep_empty_features=True)), ("scaler", StandardScaler()), ("clf", clf)])


def to_vector(features, names):
    return [np.nan if features.get(n) is None else float(features[n]) for n in names]


@transaction.atomic
def train_and_store(name, X, y, names, algorithm="logistic", min_samples=None, min_class=8):
    min_samples = min_samples if min_samples is not None else getattr(settings, "AI_MIN_TRAINING_SAMPLES", 40)
    n, pos = len(y), int(sum(y))
    if n < min_samples or pos < min_class or (n - pos) < min_class:
        raise ValidationError({"detail": f"Not enough training data: {n} samples ({pos} positive, {n - pos} negative); "
                                         f"need ≥ {min_samples} samples and ≥ {min_class} of each class. Rule-based scoring stays active."})
    X, y = np.array(X, dtype=float), np.array(y)
    metrics = {}
    if n >= 40:
        Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.25, stratify=y, random_state=42)
        probe = build_pipeline(algorithm).fit(Xtr, ytr)
        pred, proba = probe.predict(Xte), probe.predict_proba(Xte)[:, 1]
        metrics = {"holdout_size": int(len(yte)), "accuracy": round(float(accuracy_score(yte, pred)), 3),
                   "precision": round(float(precision_score(yte, pred, zero_division=0)), 3),
                   "recall": round(float(recall_score(yte, pred, zero_division=0)), 3),
                   "roc_auc": round(float(roc_auc_score(yte, proba)), 3) if len(set(yte)) == 2 else None}
    model = build_pipeline(algorithm).fit(X, y)  # final model uses all data
    buf = io.BytesIO()
    joblib.dump(model, buf)
    last = TrainedModel.objects.filter(name=name).order_by("-version").first()
    TrainedModel.objects.filter(name=name, is_active=True).update(is_active=False)
    return TrainedModel.objects.create(name=name, algorithm=algorithm, version=(last.version + 1) if last else 1, feature_names=list(names),
                                       n_samples=n, n_positive=pos, metrics=metrics, blob=buf.getvalue(), is_active=True)


def get_active(name):
    """-> (TrainedModel, pipeline) or (None, None). Blob comes only from our own trainer (never user input)."""
    obj = TrainedModel.objects.filter(name=name, is_active=True).order_by("-version").first()
    if not obj:
        return None, None
    key = (obj.id, obj.version, obj.trained_at.isoformat())  # ids can be reused after a DB reset; trained_at disambiguates
    cached = _CACHE.get(name)
    if not cached or cached[0] != key:
        _CACHE[name] = (key, joblib.load(io.BytesIO(bytes(obj.blob))))
    return obj, _CACHE[name][1]


def predict(pipeline, vec):
    return float(pipeline.predict_proba(np.array([vec], dtype=float))[0, 1])


def contributions(pipeline, vec, directions):
    """Per-feature push towards the positive class (log-odds for logistic; importance x z x direction for forest)."""
    z = pipeline.named_steps["scaler"].transform(pipeline.named_steps["imputer"].transform(np.array([vec], dtype=float)))[0]
    clf = pipeline.named_steps["clf"]
    if hasattr(clf, "coef_"):
        return [float(c) for c in clf.coef_[0] * z]
    return [float(c) for c in clf.feature_importances_ * z * np.array(directions)]
