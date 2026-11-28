"""Panel health check: multi-defect detection (dust, bird droppings, cracks, hotspots) -> 0-100 Health Score.

Two interchangeable detection engines behind one interface:

  * "yolo11-cls" - YOLOv11 classifier trained on the Kaggle defect set (models/yolo11_solar_cls.pt, see train_yolo_cls.py)
  * "yolo11"    - Ultralytics YOLOv11 (PyTorch). Used when trained weights exist at models/yolo11_solar_defects.pt
                  (or $YOLO_WEIGHTS). Train them with `python train_yolo.py` on a labelled dataset (see that file).
  * "heuristic" - classical computer vision (colour + edges + connected components). Always available, no training, but
                  far less reliable than a trained detector. Hotspots are only checked on thermal (IR) photos.

A stock/pretrained YOLO11 model does NOT know these defect classes, so no weights are shipped. The score is an
indicative visual estimate - not an inspection report, and not a power measurement.
"""
import math
import os
from collections import Counter
import numpy as np
import cv2
from PIL import Image, ImageDraw
from . import config, vision

WEIGHTS = os.getenv("YOLO_WEIGHTS", str(config.MODEL_DIR / "yolo11_solar_defects.pt"))          # YOLO11 detector (boxes)
CLS_WEIGHTS = os.getenv("YOLO_CLS_WEIGHTS", str(config.MODEL_DIR / "yolo11_solar_cls.pt"))       # YOLO11 classifier (Kaggle defect set)
TYPES = ["dust", "bird_droppings", "crack", "hotspot", "physical_damage", "electrical_damage", "snow"]
COLORS = {"dust": (230, 160, 0), "bird_droppings": (255, 255, 255), "crack": (255, 40, 40), "hotspot": (255, 0, 200), "physical_damage": (255, 40, 40), "electrical_damage": (255, 0, 200), "snow": (120, 190, 255)}
# class names of the Kaggle defect dataset -> our defect types ("clean" -> nothing)
CLS_MAP = {"clean": None, "dusty": "dust", "bird-drop": "bird_droppings", "physical-damage": "physical_damage", "electrical-damage": "electrical_damage", "snow-covered": "snow"}
CLS_MIN_PROB = 0.30
ALIASES = {"dust": "dust", "soiling": "dust", "dirt": "dust", "dirty": "dust", "bird": "bird_droppings", "bird_droppings": "bird_droppings",
           "bird-droppings": "bird_droppings", "droppings": "bird_droppings", "crack": "crack", "cracked": "crack", "cracks": "crack",
           "hotspot": "hotspot", "hot_spot": "hotspot", "hot-spot": "hotspot", "hot": "hotspot"}
ACTIONS = {
    "dust": "Soiling reduces output. See the cost-aware cleaning recommendation: clean only when the recovered energy is worth the cost.",
    "bird_droppings": "Droppings cause local shading and can heat cells. Spot-clean soon, even when a full wash is not yet worth it.",
    "crack": "Possible glass or cell crack: moisture can enter and cells can degrade. Have a technician inspect it; do not walk on or pressure-wash it.",
    "hotspot": "Possible hot cell: a fire and degradation risk. Isolate and inspect electrically (IV curve / IR scan) before further operation.",
    "physical_damage": "Possible physical damage (cracked or broken glass, dents). Have a technician inspect it; do not walk on or pressure-wash it.",
    "electrical_damage": "Possible electrical damage (burn marks, discolouration). Isolate and inspect the module before further operation.",
    "snow": "Snow is blocking light. Wait for it to melt or clear it safely from the ground; never climb on snowy or icy panels.",
}
_model = {}


def engine_info():
    if os.path.exists(WEIGHTS):
        return dict(engine="yolo11", weights=WEIGHTS)
    if os.path.exists(CLS_WEIGHTS):
        return dict(engine="yolo11-cls", weights=CLS_WEIGHTS)
    return dict(engine="heuristic", weights=None)


def _defect(t, box, conf, im_w, im_h, area_frac, length_frac=None, **extra):
    sev = "low"
    if t == "bird_droppings": sev = "high" if area_frac > 1.2 else ("medium" if area_frac > 0.4 else "low")
    elif t == "crack": sev = "high" if (length_frac or 0) > 0.5 else ("medium" if (length_frac or 0) > 0.25 else "low")
    elif t == "hotspot": sev = "high" if area_frac > 2 else ("medium" if area_frac > 0.6 else "low")
    elif t == "dust": sev = "high" if area_frac > 40 else ("medium" if area_frac > 15 else "low")
    x, y, w, h = box
    return dict(type=t, confidence=round(float(conf), 2), severity=sev, area_pct=round(float(area_frac), 2),
                box=None if box is None else [round(x / im_w, 4), round(y / im_h, 4), round(w / im_w, 4), round(h / im_h, 4)], **extra)


# ---------------------------------------------------------------- heuristic engine
def _droppings(m, W, H):
    white = ((m["v"] > 0.78) & (m["s"] < 0.22)).astype(np.uint8)
    white = cv2.morphologyEx(white, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(white, 8)
    out, A = [], W * H
    clean = m["clean"].astype(np.uint8)
    for i in range(1, n):
        x, y, w, h, a = st[i]
        frac = a / A * 100
        if not (0.02 <= frac <= 2.5) or a / (w * h) < 0.35 or max(w, h) / max(1, min(w, h)) > 4:
            continue
        pad = max(4, int(0.6 * max(w, h)))
        y0, y1, x0, x1 = max(0, y - pad), min(H, y + h + pad), max(0, x - pad), min(W, x + w + pad)
        ring = np.ones((y1 - y0, x1 - x0), bool)
        ring[y - y0:y - y0 + h, x - x0:x - x0 + w] = False
        if ring.sum() == 0 or clean[y0:y1, x0:x1][ring].mean() < 0.5:     # must sit on dark panel glass, not frame/sky/clouds
            continue
        out.append(_defect("bird_droppings", (x, y, w, h), 0.35 + min(0.2, frac / 5), W, H, frac))
    return sorted(out, key=lambda d: -d["area_pct"])[:8]


def _cracks(im, m, W, H):
    g = cv2.GaussianBlur(cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2GRAY), (5, 5), 0)
    edges = cv2.Canny(g, 50, 150)
    L = max(20, int(0.16 * min(W, H)))
    segs = cv2.HoughLinesP(edges, 1, np.pi / 180, 40, minLineLength=L, maxLineGap=6)
    if segs is None:
        return []
    segs = segs[:, 0, :]
    ang = (np.degrees(np.arctan2(segs[:, 3] - segs[:, 1], segs[:, 2] - segs[:, 0])) % 180)
    ln = np.hypot(segs[:, 2] - segs[:, 0], segs[:, 3] - segs[:, 1])
    # dominant structure directions (cell grid / frame) from the image gradient field, so that a crack - a thin line in a
    # different direction - is not mistaken for the grid even when it is the only strong line Hough finds
    gx = cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3)
    mag = np.hypot(gx, gy)
    gang = (np.degrees(np.arctan2(gy, gx)) + 90) % 180
    sel = mag > 20
    hist = np.bincount((gang[sel] // 5).astype(int) % 36, weights=mag[sel], minlength=36).astype(float)
    modes = []
    for _ in range(2):
        k = int(hist.argmax())
        modes.append(k * 5 + 2.5)
        for d in (-2, -1, 0, 1, 2):
            hist[(k + d) % 36] = 0
    diff = lambda a, b: min(abs(a - b), 180 - abs(a - b))
    panel = (m["clean"] | m["dust"]).astype(np.uint8)
    out, total = [], 0.0
    for (x1, y1, x2, y2), a, l in zip(segs, ang, ln):
        if min(diff(a, md) for md in modes) < 15:
            continue
        xs, ys = np.linspace(x1, x2, 15).astype(int), np.linspace(y1, y2, 15).astype(int)
        if panel[np.clip(ys, 0, H - 1), np.clip(xs, 0, W - 1)].mean() < 0.6:
            continue
        total += l
        out.append((l, (min(x1, x2), min(y1, y2), abs(x2 - x1) + 2, abs(y2 - y1) + 2)))
    if not out or (total < 0.3 * min(W, H) and len(out) < 2):
        return []
    out.sort(key=lambda t: -t[0])
    lf = min(1.0, total / (1.2 * min(W, H)))
    return [_defect("crack", b, 0.3 + 0.3 * min(1.0, l / (0.5 * min(W, H))), W, H, b[2] * b[3] / (W * H) * 100, length_frac=lf) for l, b in out[:5]]


def _hotspots(m, rgb, W, H):
    r, g, b = rgb[..., 0].astype(int), rgb[..., 1].astype(int), rgb[..., 2].astype(int)
    hot = (((m["h"] <= 60) | (m["h"] >= 345)) & (m["s"] > 0.5) & (m["v"] > 0.8)) | ((m["v"] > 0.95) & (m["s"] < 0.1) & (r > 235))
    hot = cv2.morphologyEx(hot.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    n, _, st, _ = cv2.connectedComponentsWithStats(hot, 8)
    out = []
    for i in range(1, n):
        x, y, w, h, a = st[i]
        frac = a / (W * H) * 100
        if 0.05 <= frac <= 12 and a / (w * h) > 0.3:
            out.append(_defect("hotspot", (x, y, w, h), 0.4 + min(0.2, frac / 10), W, H, frac))
    return sorted(out, key=lambda d: -d["area_pct"])[:6]


def heuristic_detect(im, kind):
    m = vision.masks(im)
    W, H = im.size
    notes = []
    d = _droppings(m, W, H) + _cracks(im, m, W, H)
    if kind == "thermal":
        d += _hotspots(m, np.asarray(im), W, H)
    else:
        notes.append("Hotspots can only be checked on a thermal (IR) photo; choose 'Thermal photo' and upload one.")
    return d, notes


# ---------------------------------------------------------------- YOLO11 engine
def yolo_detect(im):
    from ultralytics import YOLO
    if WEIGHTS not in _model:
        _model[WEIGHTS] = YOLO(WEIGHTS)
    mdl = _model[WEIGHTS]
    r = mdl.predict(im, conf=0.25, verbose=False)[0]
    W, H = im.size
    out = []
    for b in r.boxes:
        name = ALIASES.get(str(r.names[int(b.cls)]).lower().strip())
        if not name:
            continue
        x1, y1, x2, y2 = [float(v) for v in b.xyxy[0]]
        area = (x2 - x1) * (y2 - y1) / (W * H) * 100
        out.append(_defect(name, (x1, y1, x2 - x1, y2 - y1), float(b.conf), W, H, area, length_frac=min(1.0, max(x2 - x1, y2 - y1) / max(W, H))))
    return out, []


def cls_predict(im):
    """YOLO11 classifier -> {class name: probability}. Image-level (no boxes)."""
    from ultralytics import YOLO
    if CLS_WEIGHTS not in _model:
        _model[CLS_WEIGHTS] = YOLO(CLS_WEIGHTS)
    m = _model[CLS_WEIGHTS]
    r = m.predict(im, imgsz=224, verbose=False)[0]
    return {str(m.names[i]).lower(): float(p) for i, p in enumerate(r.probs.data.tolist())}


# ---------------------------------------------------------------- scoring
def score(defects, dust_loss_pct):
    """0-100 Health Score = 100 - capped penalties per defect family. Returns (score, grade, breakdown).
    Defects from the classifier carry a probability `prob`; box-based ones use their area / length."""
    by = {t: [d for d in defects if d["type"] == t] for t in TYPES}
    pr = lambda t: max((d.get("prob") or 0) for d in by[t]) if by[t] else 0.0
    box_based = lambda t: [d for d in by[t] if d.get("prob") is None]
    pen = {
        "dust": min(35.0, 1.6 * dust_loss_pct),
        "bird_droppings": min(20.0, max(5.0 * len(box_based("bird_droppings")) + 4.0 * sum(d["area_pct"] for d in box_based("bird_droppings")),
                                         (8.0 + 12.0 * pr("bird_droppings")) if by["bird_droppings"] and pr("bird_droppings") else 0.0)),
        "crack": min(30.0, (15.0 + 15.0 * max((d.get("length_frac") or 0) for d in by["crack"])) if by["crack"] else 0.0),
        "hotspot": min(40.0, 18.0 * len(by["hotspot"]) + 3.0 * sum(d["area_pct"] for d in by["hotspot"])),
        "physical_damage": min(30.0, 15.0 + 15.0 * pr("physical_damage")) if by["physical_damage"] else 0.0,
        "electrical_damage": min(40.0, 15.0 + 25.0 * pr("electrical_damage")) if by["electrical_damage"] else 0.0,
        "snow": min(45.0, 25.0 + 20.0 * pr("snow")) if by["snow"] else 0.0,
    }
    s = int(round(max(0.0, 100.0 - sum(pen.values()))))
    grade = "Excellent" if s >= 85 else "Good" if s >= 70 else "Needs attention" if s >= 50 else "Poor"
    if by["crack"] or by["hotspot"] or by["physical_damage"] or by["electrical_damage"]:     # safety-relevant: never better than "Needs attention"
        s = min(s, 79)
        grade = "Poor" if s < 50 else "Needs attention"
    return s, grade, {k: round(v, 1) for k, v in pen.items()}


def annotate(im, defects):
    out = im.copy()
    d = ImageDraw.Draw(out)
    for df in defects:
        if not df.get("box"):
            continue
        x, y, w, h = df["box"]
        W, H = out.size
        col = COLORS[df["type"]]
        d.rectangle([x * W, y * H, (x + w) * W, (y + h) * H], outline=col, width=3)
        d.text((x * W + 3, max(0, y * H - 12)), df["type"].replace("_", " "), fill=col)
    import base64, io
    buf = io.BytesIO()
    out.save(buf, "JPEG", quality=84)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def check(im, dust_loss_pct, dust_coverage_pct, kind="visual"):
    eng = engine_info()
    notes, classifier = [], None
    try:
        if eng["engine"] == "yolo11":
            defects, notes = yolo_detect(im)
            dust_boxes = [d for d in defects if d["type"] == "dust"]
            if dust_boxes:      # prefer the detector's dust area when it has dust boxes
                cov = min(1.0, sum(d["area_pct"] for d in dust_boxes) / 100)
                dust_loss_pct = float(np.clip(22.0 * cov ** 1.1, 0, 25)); dust_coverage_pct = cov * 100
        elif eng["engine"] == "yolo11-cls":
            probs = cls_predict(im)
            top = max(probs, key=probs.get)
            classifier = dict(top=top, top_prob=round(probs[top], 3), probs={k: round(v, 3) for k, v in sorted(probs.items(), key=lambda kv: -kv[1])})
            heur, _ = heuristic_detect(im, kind)                       # boxes only; presence is decided by the trained classifier
            defects = []
            for cname, p in probs.items():
                t = CLS_MAP.get(cname)
                if t is None or p < CLS_MIN_PROB:
                    continue
                sev = "high" if p >= 0.7 else "medium" if p >= 0.5 else "low"
                box = next((d for d in heur if d["type"] == {"physical_damage": "crack"}.get(t, t) and d.get("box")), None)
                defects.append(dict(type=t, confidence=round(p, 2), severity=sev, area_pct=None, prob=p, box=box["box"] if box else None))
            if probs.get("dusty", 0) >= CLS_MIN_PROB:                   # trust the classifier for dust too, never below the colour estimate
                dust_loss_pct = max(dust_loss_pct, 15.0 * probs["dusty"]); dust_coverage_pct = max(dust_coverage_pct, 100 * probs["dusty"] * 0.5)
            else:
                dust_loss_pct = min(dust_loss_pct, 3.0); dust_coverage_pct = min(dust_coverage_pct, 5.0)
            notes.append("Defect types come from a YOLOv11 classifier trained on a public Kaggle defect set (image-level; boxes shown only where the colour/edge detector agrees).")
        else:
            defects, notes = heuristic_detect(im, kind)
    except Exception as e:   # never fail the whole request because a detector broke
        eng = dict(engine="heuristic", weights=None)
        defects, notes = heuristic_detect(im, kind)
        notes.append(f"YOLO11 detector failed ({type(e).__name__}); used the heuristic detector instead.")
    # dust is summarised (no box) so it shows in the list and the score
    if dust_coverage_pct >= 3 and not any(d["type"] == "dust" for d in defects):
        defects.append(dict(type="dust", confidence=0.5, severity="high" if dust_coverage_pct > 40 else "medium" if dust_coverage_pct > 15 else "low",
                            area_pct=round(dust_coverage_pct, 1), box=None))
    s, grade, pen = score(defects, dust_loss_pct)
    for d in defects:
        d["action"] = ACTIONS[d["type"]]
    counts = Counter(d["type"] for d in defects)
    disc = {"heuristic": "Heuristic detector: expect false alarms and misses; train YOLO11 weights for reliable results.",
            "yolo11-cls": "Trained on ~890 web photos with image-level labels: accuracy on your own photos (angle, light, panel type) can be much lower than on its test set.",
            "yolo11": "YOLO11 detections depend on the quality of the training data."}[eng["engine"]]
    return dict(score=s, grade=grade, penalties=pen, defects=defects, counts=dict(counts), engine=eng["engine"], notes=notes, classifier=classifier,
                annotated=annotate(im, defects), disclaimer="Indicative visual health estimate, not an inspection report. " + disc)
