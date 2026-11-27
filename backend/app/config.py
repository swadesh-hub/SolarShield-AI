"""Configuration. Secrets come from environment variables (NFR-6); costs/thresholds are DB config (NFR-10)."""
import os
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent


def _load_dotenv():
    f = BASE / ".env"
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


_load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{(BASE / 'solarshield.db').as_posix()}")
SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-change-me")
TOKEN_MINUTES = int(os.getenv("TOKEN_MINUTES", "30"))   # session expiry (FR-9.4)
MODEL_DIR = Path(os.getenv("MODEL_DIR", str(BASE / "models")))
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
ANTHROPIC_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-5")
WEATHER_ENABLED = os.getenv("WEATHER_ENABLED", "1") == "1"
RANDOM_SEED = 42                                         # NFR-13

# Default cost configuration (A5): Rs 5/kWh, Rs 2,500 per cleaning -> break-even 500 kWh
DEFAULT_CONFIG = dict(
    tariff_rs_kwh=5.0, labour_rs=1200.0, water_rs=300.0, equipment_rs=500.0, mobilization_rs=500.0,
    risk_low_pct=3.0, risk_high_pct=8.0, rain_threshold_mm=5.0,
    min_quality=0.5, low_irradiance_wm2=200.0,
)
# Max days a wash is assumed to pay back when no rain is forecast (shown in every recommendation's assumptions)
BENEFIT_HORIZON_DAYS = 10
ROLES = ["operator", "maintenance", "manager", "owner", "admin"]
