"""Train a YOLOv11 image CLASSIFIER (PyTorch / Ultralytics) on the Kaggle solar-panel defect dataset
(salonipandagale/solar-panel-defect-classification-dl-project, MIT): classes Clean, Dusty, Bird-drop, Physical-Damage,
Electrical-damage, Snow-Covered.

    python train_yolo_cls.py --src data_raw/kaggle_defects/Data --epochs 15

Makes a stratified 80/20 train/val split in a NEW folder (the downloaded data is never modified), fine-tunes yolo11n-cls,
and saves the best weights to models/yolo11_solar_cls.pt plus per-class validation accuracy to models/yolo11_cls_metrics.json.
Note: image-level labels only (no boxes), ~890 images from the web -> expect domain shift on your own photos.
"""
import argparse
import json
import random
import shutil
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("--src", default="data_raw/kaggle_defects/Data")
ap.add_argument("--epochs", type=int, default=15)
ap.add_argument("--imgsz", type=int, default=224)
ap.add_argument("--base", default="yolo11n-cls.pt")
a = ap.parse_args()

here = Path(__file__).parent
src, split = (here / a.src), here / "data_raw" / "kaggle_defects_split"
if split.exists():
    shutil.rmtree(split)
random.seed(42)
classes = sorted(d.name for d in src.iterdir() if d.is_dir())
for c in classes:
    imgs = sorted(p for p in src.rglob("*") if p.is_file() and p.parent.name in (c, "New") and p.suffix.lower() in (".jpg", ".jpeg", ".png", ".bmp", ".webp")
                  and (p.parent.name == c or p.parent.parent.name == c))
    random.shuffle(imgs)
    cut = int(len(imgs) * 0.8)
    for part, files in (("train", imgs[:cut]), ("val", imgs[cut:])):
        (split / part / c).mkdir(parents=True, exist_ok=True)
        for i, f in enumerate(files):
            shutil.copy(f, split / part / c / f"{i:04d}{f.suffix.lower()}")
    print(c, len(imgs), "images")

from ultralytics import YOLO
model = YOLO(a.base)
res = model.train(data=str(split), epochs=a.epochs, imgsz=a.imgsz, seed=42, batch=32, workers=0, project=str(here / "runs"), name="solar_cls",
                  exist_ok=True, patience=6, plots=False, verbose=False)
best = Path(res.save_dir) / "weights" / "best.pt"
dest = here / "models" / "yolo11_solar_cls.pt"
dest.parent.mkdir(exist_ok=True)
shutil.copy(best, dest)

# per-class validation accuracy with the saved weights
m = YOLO(str(dest))
names = m.names
correct, total = {n: 0 for n in names.values()}, {n: 0 for n in names.values()}
for c in classes:
    files = sorted((split / "val" / c).glob("*"))
    for i in range(0, len(files), 32):
        for r, f in zip(m.predict([str(x) for x in files[i:i + 32]], imgsz=a.imgsz, verbose=False), files[i:i + 32]):
            total[c] += 1
            correct[c] += int(names[int(r.probs.top1)] == c)
acc = {c: round(correct[c] / max(1, total[c]), 3) for c in total}
overall = round(sum(correct.values()) / max(1, sum(total.values())), 3)
(here / "models" / "yolo11_cls_metrics.json").write_text(json.dumps(dict(
    overall_val_accuracy=overall, per_class=acc, val_images=total, classes=list(names.values()), epochs=a.epochs, imgsz=a.imgsz,
    dataset="Kaggle solar-panel-defect-classification-dl-project (MIT), stratified 80/20 split, seed 42"), indent=2), encoding="utf-8")
print("saved", dest, "overall val accuracy", overall, acc)
