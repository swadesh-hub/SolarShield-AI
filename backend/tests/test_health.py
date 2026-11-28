"""Multi-defect health check (heuristic engine; YOLO11 weights are not shipped)."""
import io
import numpy as np
from PIL import Image, ImageDraw


def _png(im):
    b = io.BytesIO(); im.save(b, "PNG"); return b.getvalue()


def _panel(seed=1):
    rng = np.random.default_rng(seed)
    a = np.zeros((480, 640, 3), np.float32); a[...] = (20, 35, 90)
    a[::40, :, :] = (60, 75, 130); a[:, ::60, :] = (60, 75, 130)          # axis-aligned cell grid
    a += rng.normal(0, 3, a.shape)
    return Image.fromarray(np.clip(a, 0, 255).astype("uint8"))


def _post(client, headers, img, **data):
    d = {"panel_id": "1", "full": "true", **{k: str(v) for k, v in data.items()}}
    return client.post("/vision/analyze", headers=headers, files={"file": ("p.png", _png(img), "image/png")}, data=d)


def test_clean_panel_scores_high(client, operator):
    r = _post(client, operator, _panel())
    assert r.status_code == 200
    h = r.json()["health"]
    assert h["score"] >= 85 and h["grade"] == "Excellent" and h["counts"] == {} and h["engine"] in ("heuristic", "yolo11")


def test_droppings_detected_and_lower_score(client, operator):
    im = _panel(); d = ImageDraw.Draw(im)
    d.ellipse([200, 150, 232, 178], fill=(240, 240, 235)); d.ellipse([400, 300, 424, 322], fill=(235, 235, 230))
    h = _post(client, operator, im).json()["health"]
    assert h["counts"].get("bird_droppings", 0) >= 1 and h["score"] < 95
    assert all(0 <= v <= 1 for v in h["defects"][0]["box"])


def test_crack_detected_and_safety_capped(client, operator):
    im = _panel(); d = ImageDraw.Draw(im)
    d.line([(60, 60), (330, 400)], fill=(170, 180, 190), width=2); d.line([(330, 400), (420, 440)], fill=(170, 180, 190), width=2)
    h = _post(client, operator, im).json()["health"]
    assert h["counts"].get("crack", 0) >= 1 and h["score"] <= 79 and h["grade"] != "Excellent"


def test_hotspot_only_on_thermal(client, operator):
    t = np.zeros((480, 640, 3), np.uint8); t[...] = (40, 10, 90)            # cool purple background
    t[200:260, 300:380] = (255, 200, 40)                                    # hot yellow cell
    im = Image.fromarray(t)
    r = _post(client, operator, im, kind="thermal").json()
    assert r["health"]["counts"].get("hotspot", 0) >= 1 and r["health"]["score"] < 80
    r2 = _post(client, operator, im, kind="visual").json()
    assert "health" not in r2 or r2["health"]["counts"].get("hotspot", 0) == 0


def test_bad_kind_and_penalty_math():
    from app import health
    s, g, pen = health.score([], 0.0)
    assert s == 100 and g == "Excellent"
    s2, g2, _ = health.score([dict(type="hotspot", area_pct=3.0), dict(type="hotspot", area_pct=1.0), dict(type="crack", area_pct=1, length_frac=0.8)], 10.0)
    assert 0 <= s2 < 50 and g2 == "Poor"


def test_bad_kind_rejected(client, operator):
    assert _post(client, operator, _panel(), kind="xray").status_code == 400
