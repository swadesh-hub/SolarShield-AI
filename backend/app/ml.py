"""Model management (FR-4.x, FR-10.x): train GB regressor + RF regressor + RF classifier, versioned joblib files."""
import json
from datetime import datetime
import numpy as np
import joblib
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor, RandomForestClassifier
from sklearn.metrics import mean_absolute_error, mean_squared_error, precision_recall_fscore_support
from . import config
from .features import FEATURES, risk_class

REGISTRY = config.MODEL_DIR / "registry.json"
_cache = {}


def _registry():
    if REGISTRY.exists():
        return json.loads(REGISTRY.read_text(encoding="utf-8"))
    return {"active": None, "versions": {}}


def _classes(vals, low, high):
    return np.array([risk_class(float(v), low, high) for v in vals])


def train(df, low=3.0, high=8.0, activate=True):
    """Chronological split: first 70 % train, last 30 % test (FR-10.1)."""
    d = df[df["valid"] & df["loss_next"].notna()].dropna(subset=FEATURES + ["loss_next"])
    d = d.sort_index()
    cut = int(len(d) * 0.7)
    tr, te = d.iloc[:cut], d.iloc[cut:]
    X, y = tr[FEATURES].values, tr["loss_next"].values
    gb = GradientBoostingRegressor(n_estimators=300, max_depth=3, learning_rate=0.05, subsample=0.8,
                                   random_state=config.RANDOM_SEED).fit(X, y)
    rf = RandomForestRegressor(n_estimators=300, min_samples_leaf=3, random_state=config.RANDOM_SEED, n_jobs=-1).fit(X, y)
    clf = RandomForestClassifier(n_estimators=300, min_samples_leaf=2, class_weight="balanced",
                                 random_state=config.RANDOM_SEED, n_jobs=-1).fit(X, _classes(y, low, high))

    Xt, yt = te[FEATURES].values, te["loss_next"].values
    pers = te["loss_pct"].values                       # persistence: tomorrow's loss = today's loss
    rep = lambda p: dict(mae=float(mean_absolute_error(yt, p)), rmse=float(np.sqrt(mean_squared_error(yt, p))))
    ct, cp = _classes(yt, low, high), clf.predict(Xt)
    def prf(pred):
        p, r, f, _ = precision_recall_fscore_support(ct, pred, average="macro", zero_division=0)
        return dict(precision=float(p), recall=float(r), f1_macro=float(f))
    metrics = dict(n_train=int(len(tr)), n_test=int(len(te)), split="chronological 70/30",
                   test_start=str(te.index[0].date()), test_end=str(te.index[-1].date()),
                   gradient_boosting=rep(gb.predict(Xt)), random_forest=rep(rf.predict(Xt)), persistence=rep(pers),
                   classifier=prf(cp), classifier_persistence=prf(_classes(pers, low, high)))
    version = "v" + datetime.now().strftime("%Y%m%d-%H%M%S")
    config.MODEL_DIR.mkdir(exist_ok=True)
    joblib.dump(dict(gb=gb, rf=rf, clf=clf, features=FEATURES, version=version, metrics=metrics,
                     thresholds=(low, high), trained_at=datetime.now().isoformat()), config.MODEL_DIR / f"{version}.joblib")
    reg = _registry()
    reg["versions"][version] = dict(metrics=metrics, trained_at=datetime.now().isoformat())
    if activate or not reg["active"]:
        reg["active"] = version
    REGISTRY.write_text(json.dumps(reg, indent=2), encoding="utf-8")
    _cache.clear()
    return version, metrics


def versions():
    return _registry()


def set_active(version):
    reg = _registry()
    if version not in reg["versions"]:
        raise KeyError(version)
    reg["active"] = version
    REGISTRY.write_text(json.dumps(reg, indent=2), encoding="utf-8")
    _cache.clear()


def load_active():
    """Return (bundle, warning). bundle None -> caller must use the persistence baseline (FR-4.5, NFR-4)."""
    reg = _registry()
    v = reg.get("active")
    if not v:
        return None, "No trained model is available; the baseline (persistence) model is being used."
    path = config.MODEL_DIR / f"{v}.joblib"
    try:
        if v not in _cache:
            _cache[v] = joblib.load(path)
        return _cache[v], None
    except Exception:
        _cache.pop(v, None)
        return None, f"Model {v} could not be loaded; the baseline (persistence) model is being used."


def predict_row(bundle, row, low, high):
    """row: Series with FEATURES. Returns dict(loss, risk, confidence_model, version, fallback)."""
    if bundle is None:
        loss = float(row["loss_ff"])
        return dict(loss=loss, risk=risk_class(loss, low, high), model_conf=0.45, version="baseline-persistence", fallback=True)
    x = row[FEATURES].values.astype(float).reshape(1, -1)
    loss = float(bundle["gb"].predict(x)[0])
    tree_std = float(np.std([t.predict(x)[0] for t in bundle["rf"].estimators_]))
    conf = float(np.clip(1.0 - tree_std / 2.5, 0.3, 0.98))
    if tuple(bundle["thresholds"]) == (low, high):
        risk = str(bundle["clf"].predict(x)[0])
    else:
        risk = risk_class(loss, low, high)
    return dict(loss=max(loss, 0.0), risk=risk, model_conf=conf, version=bundle["version"], fallback=False)
