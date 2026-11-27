"""Photo check: a clean-looking panel image must score lower than a dusty one; bad uploads are rejected."""
import io
import numpy as np
from PIL import Image


def _panel(dust=0.0, seed=1):
    rng = np.random.default_rng(seed)
    img = np.zeros((480, 640, 3), dtype=np.float32)
    img[...] = (20, 35, 90)                                     # dark blue cells
    img[::40, :, :] = (160, 170, 180)                           # busbars / grid lines
    img[:, ::60, :] = (160, 170, 180)
    img += rng.normal(0, 4, img.shape)
    if dust:
        dustc = np.array([150, 125, 95], dtype=np.float32)       # tan dust film
        m = rng.random((480, 640, 1)) < dust
        img = np.where(m, 0.35 * img + 0.65 * dustc, img)
    buf = io.BytesIO()
    Image.fromarray(np.clip(img, 0, 255).astype("uint8")).save(buf, "PNG")
    return buf.getvalue()


def test_dusty_scores_higher_than_clean(client, operator):
    r1 = client.post("/vision/analyze", headers=operator, files={"file": ("a.png", _panel(0.0), "image/png")}, data={"panel_id": "1"})
    r2 = client.post("/vision/analyze", headers=operator, files={"file": ("b.png", _panel(0.7), "image/png")}, data={"panel_id": "1"})
    assert r1.status_code == 200 and r2.status_code == 200
    a, b = r1.json(), r2.json()
    assert a["visual"]["panel_detected"] and b["visual"]["panel_detected"]
    assert b["visual"]["visual_loss_pct"] > a["visual"]["visual_loss_pct"] + 5
    assert b["heatmap"].startswith("data:image/jpeg;base64,") and b["estimate"] is True
    assert b["recommendation"]["decision"] in ("clean", "wait", "insufficient_data") and b["blend"]["photo_weight"] <= 0.3


def test_vision_rejects_bad_files_and_enforces_access(client, operator, owner):
    assert client.post("/vision/analyze", headers=operator, files={"file": ("a.txt", b"not an image")}).status_code == 400
    assert client.post("/vision/analyze", files={"file": ("a.png", _panel())}).status_code == 401
    assert client.post("/vision/analyze", headers=owner, files={"file": ("a.png", _panel(), "image/png")}, data={"panel_id": "1"}).status_code == 403


def test_non_panel_photo_warns(client, operator):
    buf = io.BytesIO(); Image.new("RGB", (300, 300), (30, 160, 40)).save(buf, "PNG")     # plain green image
    r = client.post("/vision/analyze", headers=operator, files={"file": ("g.png", buf.getvalue(), "image/png")})
    assert r.status_code == 200 and r.json()["visual"]["panel_detected"] is False and "warning" in r.json()
