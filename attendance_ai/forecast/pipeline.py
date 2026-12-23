"""End-to-end forecast run: weather -> history -> models -> JSON cache read by the Forecast page."""
import json
import os
from datetime import date, datetime, timedelta

import frappe
import numpy as np
import pandas as pd

from attendance_ai.forecast import model, panel, weather

SCOPE_ALL = "ALL"
MIN_DEPT_STAFF = 25  # departments with fewer scheduled staff are only part of the company total
STATUS = ["present", "absent", "half_day", "on_leave"]
RATE_KEYS = STATUS + ["late", "early_exit", "ot_hours"]

EVENTS = {
	"rain": (lambda w: w["rain_mm"] >= 2, "Rainy day (≥2 mm)"),
	"heavy_rain": (lambda w: w["rain_mm"] >= 10, "Heavy rain (≥10 mm)"),
	"heat": (lambda w: w["tmax"] >= 40, "Extreme heat (max ≥40°C)"),
	"cold": (lambda w: w["tmin"] <= 5, "Cold snap (min ≤5°C)"),
	"smog": (lambda w: w["aqi"] >= 200, "Smog (AQI ≥200)"),
	"humid": (lambda w: w["humidity"] >= 80, "Very humid (≥80%)"),
}


def out_path():
	return os.path.join(weather.cache_dir(), "forecast.json")


def _scope_frame(att, scope):
	df = att if scope == SCOPE_ALL else att[att["department"] == scope]
	return df.groupby("date")[["present", "absent", "half_day", "on_leave", "holiday", "late", "early_exit", "ot_hours", "scheduled"]].sum()


def _holiday_share(frame, hc, future_dates):
	"""Share of staff on rest/holiday per future date: marked rows when they exist, else recent same-weekday mean."""
	tot = frame["holiday"] + frame["scheduled"]
	share = (frame["holiday"] / tot).where(tot >= 0.5 * hc)
	out = {}
	for d in future_dates:
		if d in share.index and not np.isnan(share.get(d, np.nan)):
			out[d] = float(share[d])
			continue
		prev = share[(share.index < d) & (share.index.dayofweek == d.dayofweek)].dropna().tail(8)
		out[d] = float(prev.mean()) if len(prev) else 0.0
	return pd.Series(out)


def _forecast_scope(att, scope, hc, wx, future_dates, data_end):
	frame = _scope_frame(att, scope)
	floor = 0.25 * hc if scope == SCOPE_ALL else 5
	frame = frame[(frame["scheduled"] >= floor) & (frame.index <= data_end)]
	if len(frame) < model.MIN_TRAIN + model.LEVEL_LAG + 22:
		return None
	hol = _holiday_share(_scope_frame(att, scope), hc, future_dates)
	sched = (hc * (1 - hol)).round()
	res, back = {}, {}
	for k in RATE_KEYS:
		y = frame[k] / frame["scheduled"]
		r = model.forecast_series(y, wx, future_dates, clip=(0.0, 1.0 if k != "ot_hours" else None))
		if r is None:
			return None
		res[k] = r
	# keep the four status shares summing to 100% of scheduled staff
	tot = sum(res[k]["pred"] for k in STATUS)
	scale = np.where(tot > 0, 1 / tot, 1)
	avg_sched = float(frame["scheduled"].tail(56).mean())
	rows = []
	for i, d in enumerate(future_dates):
		s = float(sched.iloc[i])
		row = {"date": d.strftime("%Y-%m-%d"), "headcount": hc, "scheduled": s, "holiday": round(hc * hol.iloc[i])}
		for k in RATE_KEYS:
			f = scale[i] if k in STATUS else 1.0
			row[k] = round(float(res[k]["pred"][i]) * f * s, 1)
			row[k + "_lo"] = round(float(res[k]["lo"][i]) * f * s, 1)
			row[k + "_hi"] = round(float(res[k]["hi"][i]) * f * s, 1)
		rows.append(row)
	for k in RATE_KEYS:
		r, y = res[k], frame[k] / frame["scheduled"]
		st = r["stats"][r["model"]]
		back[k] = {
			"model": r["model"],
			"mae_pp": round(st["mae"] * 100, 2) if k != "ot_hours" else None,
			"mae_persons": round(st["mae"] * avg_sched, 1),
			"wape": round(st["mae"] / y.mean(), 3) if y.mean() > 0 else None,
			"naive_mae_persons": round(r["stats"]["naive"]["mae"] * avg_sched, 1) if "naive" in r["stats"] else None,
			"weather_lift": round(r["weather_lift"], 3) if r["weather_lift"] is not None else None,
			"n_test": st["n"],
		}
	return {"rows": rows, "backtest": back, "avg_scheduled": round(avg_sched), "headcount": hc, "frame": frame, "res": res}


def _history(frame, days=45):
	f = frame.tail(days)
	return [
		{"date": d.strftime("%Y-%m-%d"), **{k: round(float(r[k]), 1) for k in RATE_KEYS + ["scheduled", "holiday"]}}
		for d, r in f.iterrows()
	]


def _module_forecasts(data_end, future_dates, wx, module_data):
	out = {}
	for key, (label, df, unit) in module_data.items():
		if len(df) < 20:
			out[key] = {"label": label, "status": "insufficient", "note": f"Only {int(len(df))} days with activity in history — not enough to forecast."}
			continue
		s = df.groupby("date")["value"].sum()
		idx = pd.date_range(s.index.min(), max(s.index.max(), data_end))
		y = s.reindex(idx, fill_value=0.0)
		if len(y) < model.MIN_TRAIN + model.LEVEL_LAG + 22:
			vals = np.full(len(future_dates), y.tail(28).mean())
			out[key] = {"label": label, "status": "low", "note": f"Only {len(y)} days of history; using the 4-week average.",
				"rows": [{"date": d.strftime("%Y-%m-%d"), "value": round(float(v), 1)} for d, v in zip(future_dates, vals)]}
			continue
		r = model.forecast_series(y, wx, future_dates, backtest_origins=4, clip=(0.0, None))
		if r is None:
			continue
		st = r["stats"][r["model"]]
		out[key] = {
			"label": label, "status": "low" if len(y) < 180 else "ok", "model": r["model"],
			"note": f"{len(y)} days of history; backtest MAE {st['mae']:.1f}/day vs mean {y.mean():.1f}/day.",
			"mae": round(st["mae"], 2), "mean": round(float(y.mean()), 2), "weather_lift": r["weather_lift"],
			"rows": [{"date": d.strftime("%Y-%m-%d"), "value": round(float(v), 1), "lo": round(float(l), 1), "hi": round(float(h), 1)}
				for d, v, l, h in zip(future_dates, r["pred"], r["lo"], r["hi"])],
		}
	return out


def _monthly_forecasts(today, monthly_data):
	out = {}
	months = [(pd.Timestamp(today.replace(day=1)) + pd.DateOffset(months=i)) for i in range(0, 3)]
	for key, (label, df) in monthly_data.items():
		if len(df) < 3:
			out[key] = {"label": label, "status": "insufficient", "note": "Fewer than 3 months of history."}
			continue
		# payroll jumped when the full workforce was onboarded: only use the stable recent months
		recent = df.tail(4 if key == "payroll_net" else 6)["value"]
		mean, sd = float(recent.mean()), float(recent.std(ddof=0))
		out[key] = {
			"label": label, "status": "low",
			"note": f"Trend-free estimate: mean of last {len(recent)} months with ±1 SD band (too little history for seasonality/weather).",
			"history": [{"month": m.strftime("%Y-%m"), "value": round(float(v), 1)} for m, v in zip(df["month"], df["value"])],
			"rows": [{"month": m.strftime("%Y-%m"), "value": round(mean, 1), "lo": round(max(0, mean - sd), 1), "hi": round(mean + sd, 1)} for m in months],
		}
	return out


def _keep_db_usable():
	"""Modelling can outlast MariaDB's wait_timeout (60s on some servers). Re-open the connection so the
	caller's final commit/close (bench execute, RQ worker) does not fail with 'server has gone away'."""
	try:
		frappe.db.sql("select 1")
	except Exception:
		frappe.db.connect()


def run():
	frappe.flags.in_forecast = True
	wx_raw = weather.refresh()
	wx = weather.load()
	# Read everything from the database up front: modelling takes minutes and MariaDB may close the idle connection.
	att = panel.attendance_daily()
	hc_map = panel.active_headcount()
	module_data = panel.module_daily()
	monthly_data = panel.monthly_modules()
	hc_total = sum(hc_map.values())

	tot = _scope_frame(att, SCOPE_ALL)
	full_days = tot[tot["scheduled"] >= 0.3 * hc_total]
	data_end = full_days.index.max()
	today = pd.Timestamp(date.today())
	last_day = max(today + pd.Timedelta(days=model.HORIZON), data_end + pd.Timedelta(days=model.HORIZON))
	last_day = min(last_day, wx.index.max())
	future = pd.date_range(data_end + pd.Timedelta(days=1), last_day)

	scopes = {}
	all_res = _forecast_scope(att, SCOPE_ALL, hc_total, wx, future, data_end)
	scopes[SCOPE_ALL] = all_res

	recent = att[att["date"] >= data_end - pd.Timedelta(days=56)]
	avg_dept = recent.groupby("department").apply(lambda g: g.groupby("date")["scheduled"].sum().mean())
	for dept in sorted(avg_dept[avg_dept >= MIN_DEPT_STAFF].index):
		hc = hc_map.get(dept)
		if not hc:
			continue
		r = _forecast_scope(att, dept, hc, wx, future, data_end)
		if r:
			scopes[dept] = r

	# weather-event impact on company-wide rates, expressed in people per day
	impact = {}
	for k in ("present", "absent", "late", "early_exit"):
		y = all_res["frame"][k] / all_res["frame"]["scheduled"]
		eff = model.event_study(y, wx, EVENTS)
		impact[k] = {
			n: {"label": e["label"], "n": e["n"], "p": None if e["p"] is None else round(e["p"], 3),
				"persons": None if e["delta"] is None else round(e["delta"] * all_res["avg_scheduled"], 1),
				"pp": None if e["delta"] is None else round(e["delta"] * 100, 2)}
			for n, e in eff.items()
		}

	wx_rows = [
		{"date": d.strftime("%Y-%m-%d"), **{c: (None if pd.isna(r[c]) else round(float(r[c]), 1)) for c in weather.WEATHER_COLS}, "aqi_estimated": bool(r["aqi_estimated"])}
		for d, r in wx[wx.index >= data_end - pd.Timedelta(days=45)].iterrows()
	]

	payload = {
		"generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
		"city": "Lahore",
		"data_end": data_end.strftime("%Y-%m-%d"),
		"train_start": panel.TRAIN_START,
		"training_days": int(len(full_days)),
		"headcount": hc_total,
		"horizon_dates": [d.strftime("%Y-%m-%d") for d in future],
		"weather": wx_rows,
		"weather_impact": impact,
		"scopes": {
			name: {"headcount": s["headcount"], "avg_scheduled": s["avg_scheduled"], "forecast": s["rows"], "backtest": s["backtest"],
				"history": _history(s["frame"])}
			for name, s in scopes.items()
		},
		"modules": _module_forecasts(data_end, future, wx, module_data),
		"monthly": _monthly_forecasts(date.today(), monthly_data),
		"notes": ([
			"Attendance is only marked through %s (%d days ago) — days after that are forecast, not actual. Mark/sync recent attendance to improve accuracy."
			% (data_end.strftime("%Y-%m-%d"), (today - data_end).days)
		] if (today - data_end).days > 3 else []) + [
			"Backtests use observed (not forecast) weather for the held-out days, so live accuracy can be slightly lower.",
			"Rates are modelled among scheduled staff; weekly-off/holiday share comes from marked holiday rows, else the recent same-weekday average.",
			"Training uses %s onward (~1 year of data): seasons are seen once, so weather effects are indicative." % panel.TRAIN_START,
		],
	}
	with open(out_path(), "w") as f:
		json.dump(payload, f, default=str)
	_keep_db_usable()
	return {"scopes": len(scopes), "data_end": payload["data_end"], "forecast_days": len(future)}
