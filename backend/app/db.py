"""Relational data model (SRS section 6.1). SQLite for development, MySQL for deployment (NFR-12)."""
from datetime import datetime, timezone


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)
from sqlalchemy import (create_engine, Column, Integer, Float, String, DateTime, Date, ForeignKey, Text,
                        Index, Boolean)
from sqlalchemy.orm import declarative_base, sessionmaker
from . import config

_args = {"check_same_thread": False} if config.DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(config.DATABASE_URL, connect_args=_args, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
Base = declarative_base()


class User(Base):
    __tablename__ = "users"
    user_id = Column(Integer, primary_key=True)
    name = Column(String(120), nullable=False)
    email = Column(String(190), unique=True, nullable=False)
    password_hash = Column(String(200), nullable=False)
    role = Column(String(20), nullable=False)
    created_at = Column(DateTime, default=utcnow)


class Site(Base):
    __tablename__ = "sites"
    site_id = Column(Integer, primary_key=True)
    name = Column(String(120), nullable=False)
    latitude = Column(Float, nullable=False)
    longitude = Column(Float, nullable=False)
    owner_user_id = Column(Integer, ForeignKey("users.user_id"))


class Panel(Base):
    __tablename__ = "panels"
    panel_id = Column(Integer, primary_key=True)
    site_id = Column(Integer, ForeignKey("sites.site_id"), nullable=False)
    name = Column(String(120), nullable=False)
    capacity_kwp = Column(Float, nullable=False)
    tilt_deg = Column(Float, default=20)
    azimuth_deg = Column(Float, default=180)
    install_date = Column(Date)


class WeatherRecord(Base):
    __tablename__ = "weather_records"
    id = Column(Integer, primary_key=True)
    site_id = Column(Integer, ForeignKey("sites.site_id"), nullable=False)
    ts = Column(Date, nullable=False)
    rainfall_mm = Column(Float)
    humidity_pct = Column(Float)
    wind_ms = Column(Float)
    temperature_c = Column(Float)
    irradiance_wm2 = Column(Float)
    pm10 = Column(Float, nullable=True)
    source = Column(String(40), default="import")
    __table_args__ = (Index("ix_weather_site_ts", "site_id", "ts"),)


class OutputRecord(Base):
    __tablename__ = "output_records"
    id = Column(Integer, primary_key=True)
    panel_id = Column(Integer, ForeignKey("panels.panel_id"), nullable=False)
    ts = Column(Date, nullable=False)
    measured_kwh = Column(Float, nullable=True)
    expected_kwh = Column(Float, nullable=True)
    quality_flag = Column(String(30), default="ok")   # ok | missing | outlier | low_irradiance
    __table_args__ = (Index("ix_output_panel_ts", "panel_id", "ts"),)


class Prediction(Base):
    __tablename__ = "predictions"
    id = Column(Integer, primary_key=True)
    panel_id = Column(Integer, ForeignKey("panels.panel_id"), nullable=False)
    ts = Column(DateTime, default=utcnow)
    for_date = Column(Date)
    predicted_loss_pct = Column(Float)
    risk_class = Column(String(10))
    confidence = Column(Float)
    model_version = Column(String(60))
    recommended_window_start = Column(Date, nullable=True)
    recommended_window_end = Column(Date, nullable=True)
    decision = Column(String(20), nullable=True)
    reason = Column(Text, nullable=True)
    recovered_kwh = Column(Float, nullable=True)
    value_rs = Column(Float, nullable=True)
    cost_rs = Column(Float, nullable=True)
    user_id = Column(Integer, nullable=True)
    __table_args__ = (Index("ix_pred_panel_ts", "panel_id", "ts"),)


class CleaningEvent(Base):
    __tablename__ = "cleaning_events"
    id = Column(Integer, primary_key=True)
    panel_id = Column(Integer, ForeignKey("panels.panel_id"), nullable=False)
    date = Column(Date, nullable=False)
    type = Column(String(20), nullable=False)
    cost_rs = Column(Float, nullable=False)
    recorded_by = Column(Integer, ForeignKey("users.user_id"), nullable=True)
    recorded_at = Column(DateTime, default=utcnow)
    __table_args__ = (Index("ix_clean_panel_date", "panel_id", "date"),)


class CostConfig(Base):
    __tablename__ = "cost_config"
    id = Column(Integer, primary_key=True)
    site_id = Column(Integer, ForeignKey("sites.site_id"), nullable=False)
    tariff_rs_kwh = Column(Float, nullable=False)
    labour_rs = Column(Float, nullable=False)
    water_rs = Column(Float, nullable=False)
    equipment_rs = Column(Float, nullable=False)
    mobilization_rs = Column(Float, nullable=False)
    risk_low_pct = Column(Float, nullable=False)
    risk_high_pct = Column(Float, nullable=False)
    rain_threshold_mm = Column(Float, nullable=False)
    min_quality = Column(Float, nullable=False, default=0.5)
    low_irradiance_wm2 = Column(Float, nullable=False, default=200)
    valid_from = Column(DateTime, default=utcnow)
    changed_by = Column(Integer, ForeignKey("users.user_id"), nullable=True)


class Alert(Base):
    __tablename__ = "alerts"
    id = Column(Integer, primary_key=True)
    panel_id = Column(Integer, ForeignKey("panels.panel_id"), nullable=False)
    ts = Column(DateTime, default=utcnow)
    type = Column(String(30))
    message = Column(Text)
    status = Column(String(15), default="active")


class UserPanelAccess(Base):
    __tablename__ = "user_panel_access"
    user_id = Column(Integer, ForeignKey("users.user_id"), primary_key=True)
    panel_id = Column(Integer, ForeignKey("panels.panel_id"), primary_key=True)


def init_db():
    Base.metadata.create_all(engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
