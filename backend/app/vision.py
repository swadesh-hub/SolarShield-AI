"""Photo check: estimate visible soiling from a photo of a solar panel.

This is a lightweight COLOUR HEURISTIC, not a trained vision model. Clean PV glass looks dark/blue; dust shows up as
grey, hazy or tan/brown patches. We score each block of the image, and map overall dust coverage to a rough
performance-loss estimate. It can be fooled by glare, shadows, clouds, white frames or bird droppings, so its
confidence is capped and it is only ever used as a second opinion next to the performance-based estimate.
If ANTHROPIC_API_KEY is set, the photo is ALSO sent to the Claude API for written observations (disclosed in the UI).
"""
import base64
import io
import json
import numpy as np
import httpx
from PIL import Image, ImageDraw
from . import config

GRID = 12
MAX_SIDE = 640


class ImageError(Exception):
    pass


def load_image(content: bytes) -> Image.Image:
    try:
        im = Image.open(io.BytesIO(content))
        im.load()
    except Exception:
        raise ImageError("File is not a readable image (use JPG, PNG or WebP)")
    if im.width < 64 or im.height < 64:
        raise ImageError("Image is too small (at least 64x64 pixels)")
    from PIL import ImageOps
    im = ImageOps.exif_transpose(im).convert("RGB")
    im.thumbnail((MAX_SIDE, MAX_SIDE))
    return im


def masks(im: Image.Image):
    """Per-pixel colour classes shared by the dust check and the multi-defect detector."""
    hsv = np.asarray(im.convert("HSV"), dtype=np.float32)
    h, s, v = hsv[..., 0] / 255 * 360, hsv[..., 1] / 255, hsv[..., 2] / 255
    sky = (h >= 190) & (h <= 250) & (s > 0.25) & (v > 0.75)
    clean = ~sky & (v < 0.55) & (((h >= 190) & (h <= 270)) | ((s < 0.35) & (v < 0.30)))
    haze = (s < 0.28) & (v >= 0.35) & (v <= 0.88)
    tan = (h >= 10) & (h <= 50) & (s >= 0.12) & (s <= 0.6) & (v >= 0.25) & (v <= 0.85)
    dust = ~sky & ~clean & (haze | tan)
    return dict(h=h, s=s, v=v, sky=sky, clean=clean, dust=dust)


def analyze(im: Image.Image):
    m = masks(im)
    v, clean, dust = m["v"], m["clean"], m["dust"]
    H, W = v.shape
    bh, bw = H // GRID, W // GRID
    cover = np.full((GRID, GRID), np.nan)
    d_tot = p_tot = 0.0
    for r in range(GRID):
        for c in range(GRID):
            sl = (slice(r * bh, (r + 1) * bh), slice(c * bw, (c + 1) * bw))
            d, k = dust[sl].sum(), clean[sl].sum()
            if (d + k) >= 0.25 * bh * bw:
                cover[r, c] = d / (d + k)
                d_tot += d; p_tot += d + k
    panel_frac = p_tot / (H * W)
    valid_blocks = int(np.sum(~np.isnan(cover)))
    coverage = float(d_tot / p_tot) if p_tot > 0 else 0.0
    loss = float(np.clip(22.0 * coverage ** 1.1, 0, 25))
    conf = float(min(0.6, panel_frac / 0.45 * 0.6)) if valid_blocks >= 6 else 0.0
    return dict(dust_coverage_pct=round(coverage * 100, 1), visual_loss_pct=round(loss, 1), panel_area_pct=round(panel_frac * 100, 1),
                valid_blocks=valid_blocks, confidence=round(conf, 2), panel_detected=valid_blocks >= 6), cover


def heatmap(im: Image.Image, cover: np.ndarray) -> str:
    base = im.copy().convert("RGBA")
    ov = Image.new("RGBA", base.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    bh, bw = base.height // GRID, base.width // GRID
    for r in range(GRID):
        for c in range(GRID):
            if np.isnan(cover[r, c]):
                continue
            x = float(cover[r, c])
            col = (int(60 + 195 * x), int(200 - 150 * x), 70, 120)      # green (clean) -> red (dusty)
            d.rectangle([c * bw, r * bh, (c + 1) * bw - 1, (r + 1) * bh - 1], fill=col, outline=(255, 255, 255, 90))
    out = Image.alpha_composite(base, ov).convert("RGB")
    buf = io.BytesIO()
    out.save(buf, "JPEG", quality=82)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def llm_observations(im: Image.Image):
    """Optional written notes from a Claude vision model. Returns None if no key or on any failure."""
    if not config.ANTHROPIC_API_KEY:
        return None
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=85)
    try:
        r = httpx.post("https://api.anthropic.com/v1/messages", timeout=30.0,
                       headers={"x-api-key": config.ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                       json={"model": config.ANTHROPIC_MODEL, "max_tokens": 350, "messages": [{"role": "user", "content": [
                           {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": base64.b64encode(buf.getvalue()).decode()}},
                           {"type": "text", "text": "This is a photo of solar panels. In under 80 words, describe visible soiling (dust, bird droppings, "
                            "leaves), shading, cracks or damage, and say if it is NOT a solar panel photo. Be cautious: you cannot measure power loss from a photo."}]}]})
        r.raise_for_status()
        return "".join(b.get("text", "") for b in r.json()["content"]).strip()
    except Exception:
        return None
