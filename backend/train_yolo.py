"""Train the YOLOv11 (PyTorch) defect detector used by app/health.py.

You need a labelled dataset in YOLO format with these four classes (order matters):
    0 dust   1 bird_droppings   2 crack   3 hotspot
Hotspot labels normally come from thermal (IR) images; the rest from ordinary photos. Collect/label your own (e.g. with
Labelme/Roboflow/CVAT) or use a licensed public solar-panel defect dataset, then:

    dataset/
      images/train/*.jpg  images/val/*.jpg
      labels/train/*.txt  labels/val/*.txt        # "class cx cy w h" normalised, one box per line
      solar.yaml

    # solar.yaml
    path: <absolute path to dataset>
    train: images/train
    val: images/val
    names: {0: dust, 1: bird_droppings, 2: crack, 3: hotspot}

Run:   pip install ultralytics
       python train_yolo.py --data dataset/solar.yaml --epochs 100
The best weights are copied to models/yolo11_solar_defects.pt; the backend switches to the "yolo11" engine automatically
on its next start (or set YOLO_WEIGHTS=/path/to/weights.pt).
"""
import argparse
import shutil
from pathlib import Path 

ap = argparse.ArgumentParser()
ap.add_argument("--data", required=True)
ap.add_argument("--epochs", type=int, default=100)
ap.add_argument("--imgsz", type=int, default=640)
ap.add_argument("--base", default="yolo11n.pt", help="pretrained starting weights (yolo11n/s/m...)")
a = ap.parse_args()

from ultralytics import YOLO

model = YOLO(a.base)
res = model.train(data=a.data, epochs=a.epochs, imgsz=a.imgsz, seed=42, project="runs", name="solar_defects")
best = Path(res.save_dir) / "weights" / "best.pt"
dest = Path(__file__).parent / "models" / "yolo11_solar_defects.pt"
dest.parent.mkdir(exist_ok=True)
shutil.copy(best, dest)
print("Saved", dest)
metrics = model.val(data=a.data)
print("mAP50:", metrics.box.map50, "mAP50-95:", metrics.box.map)
