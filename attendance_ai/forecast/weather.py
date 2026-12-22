"""Lahore weather + air quality from Open-Meteo (free, no API key).

History and forecast are cached in a CSV under the site's private files so the
pipeline only downloads missing days.
"""
import os
from datetime import date, timedelta

import frappe
import pandas as pd
import requests

LAT, LON = 31.55, 74.34  # Lahore
TZ = "Asia/Karachi"
ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
AQI_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"

DAILY_VARS = [
	"temperature_2m_max",
	"temperature_2m_min",
	"apparent_temperature_max",
	"precipitation_sum",
	"relative_humidity_2m_mean",
	"wind_speed_10m_max",
]
WEATHER_COLS = ["tmax", "tmin", "feels_max", "rain_mm", "humidity", "wind", "pm25", "aqi"]
_RENAME = dict(zip(DAILY_VARS, WEATHER_COLS[:6]))


def cache_dir():
	path = frappe.get_site_path("private", "attendance_forecast")
	os.makedirs(path, exist_ok=True)
	return path


def _cache_file():
	return os.path.join(cache_dir(), "weather_lahore.csv")


def _get(url, params):
	r = requests.get(url, params={"latitude": LAT, "longitude": LON, "timezone": TZ, **params}, timeout=60)
	r.raise_for_status()
	return r.json()


def _daily(url, start, end):
	d = _get(url, {"start_date": start, "end_date": end, "daily": ",".join(DAILY_VARS)})["daily"]
	df = pd.DataFrame(d).rename(columns={"time": "date", **_RENAME})
	df["date"] = pd.to_datetime(df["date"])
	return df


def _aqi(start=None, end=None, past_days=None, forecast_days=None):
	params = {"hourly": "pm2_5,us_aqi"}
	if start:
		params.update(start_date=start, end_date=end)
	else:
		params.update(past_days=past_days, forecast_days=forecast_days)
	h = _get(AQI_URL, params)["hourly"]
	df = pd.DataFrame(h)
	df["date"] = pd.to_datetime(df["time"]).dt.normalize()
	return df.groupby("date").agg(pm25=("pm2_5", "mean"), aqi=("us_aqi", "mean")).dropna(how="all").reset_index()


def refresh(start="2025-12-01", horizon_days=16):
	"""Download/refresh weather from `start` through today + horizon_days. Returns the full frame."""
	today = date.today()
	cache = _cache_file()
	old = pd.read_csv(cache, parse_dates=["date"]) if os.path.exists(cache) else pd.DataFrame()

	# Archive lags ~5 days behind today; stitch archive (settled) + forecast API (recent + future).
	archive_end = today - timedelta(days=6)
	have = old["date"].max().date() if len(old) else None
	a_start = (have - timedelta(days=7)) if have else date.fromisoformat(start)
	parts = []
	if a_start <= archive_end:
		parts.append(_daily(ARCHIVE_URL, a_start.isoformat(), archive_end.isoformat()))
		aq_hist = _aqi(a_start.isoformat(), archive_end.isoformat())
		parts[-1] = parts[-1].merge(aq_hist, on="date", how="left")

	fc = _get(FORECAST_URL, {"daily": ",".join(DAILY_VARS), "past_days": 7, "forecast_days": horizon_days})["daily"]
	fc = pd.DataFrame(fc).rename(columns={"time": "date", **_RENAME})
	fc["date"] = pd.to_datetime(fc["date"])
	fc = fc.merge(_aqi(past_days=7, forecast_days=5), on="date", how="left")
	parts.append(fc[fc["date"].dt.date > archive_end])

	new = pd.concat(parts, ignore_index=True)
	df = pd.concat([old, new], ignore_index=True) if len(old) else new
	df = df.drop_duplicates("date", keep="last").sort_values("date").reset_index(drop=True)
	df.to_csv(cache, index=False)
	return df


def load(fill_future=True):
	"""Cached weather frame indexed by date. Missing AQI/PM2.5 (past the ~5 day air-quality horizon) is
	filled with the trailing 7-day mean of what is known; `aqi_estimated` marks those rows."""
	df = pd.read_csv(_cache_file(), parse_dates=["date"]).set_index("date").sort_index()
	df["aqi_estimated"] = df["aqi"].isna()
	if fill_future:
		for c in ("aqi", "pm25"):
			known = df[c].dropna()
			df[c] = df[c].fillna(known.tail(7).mean())
		df[WEATHER_COLS[:6]] = df[WEATHER_COLS[:6]].ffill()
	return df
