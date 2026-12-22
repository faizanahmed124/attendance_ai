import csv
import io
import json
import os

import frappe
from frappe import _

ROLES = ("System Manager", "HR Manager", "HR User")


def _check():
	if not set(ROLES) & set(frappe.get_roles()):
		frappe.throw(_("Not permitted"), frappe.PermissionError)


def _load():
	from attendance_ai.forecast.pipeline import out_path

	path = out_path()
	if not os.path.exists(path):
		return None
	with open(path) as f:
		return json.load(f)


@frappe.whitelist()
def get_forecast(scope="ALL"):
	"""Everything the Attendance Forecast page needs for one scope (ALL or a department)."""
	_check()
	d = _load()
	if not d:
		return {"ready": False}
	sc = d["scopes"].get(scope) or d["scopes"]["ALL"]
	return {
		"ready": True,
		"generated_at": d["generated_at"],
		"city": d["city"],
		"data_end": d["data_end"],
		"training_days": d["training_days"],
		"headcount": d["headcount"],
		"scope": scope if scope in d["scopes"] else "ALL",
		"departments": [k for k in d["scopes"] if k != "ALL"],
		"forecast": sc["forecast"],
		"history": sc["history"],
		"backtest": sc["backtest"],
		"avg_scheduled": sc["avg_scheduled"],
		"weather": d["weather"],
		"weather_impact": d["weather_impact"],
		"modules": d["modules"],
		"monthly": d["monthly"],
		"notes": d["notes"],
	}


@frappe.whitelist()
def refresh_forecast():
	"""Queue a full re-run (weather download + retrain, ~2 minutes) on the long queue."""
	_check()
	from frappe.utils.background_jobs import get_redis_conn
	from rq import Worker

	workers = [w for w in Worker.all(connection=get_redis_conn()) if set(w.queue_names()) & {"long", "default", "short"}]
	frappe.enqueue("attendance_ai.forecast.pipeline.run", queue="long", timeout=1800, job_id="attendance_forecast_run", deduplicate=True)
	if not workers:
		return {"queued": False, "message": _("Queued, but no background worker is running. Start it with `bench worker` (or `bench start`).")}
	return {"queued": True, "message": _("Forecast refresh started. It takes about 2 minutes; reload this dashboard afterwards.")}


# ---- Number Card methods (Workspace) -------------------------------------------------------
def _next_row():
	d = _load()
	if not d:
		return None, None
	rows = d["scopes"]["ALL"]["forecast"]
	return d, next((r for r in rows if r["scheduled"] > 0), rows[0])


def _card(key, fmt="Int"):
	_check()
	d, r = _next_row()
	if not d:
		return {"value": 0, "fieldtype": "Int"}
	return {"value": round(r[key]) if key in r else 0, "fieldtype": fmt}


@frappe.whitelist()
def card_present(filters=None):
	return _card("present")


@frappe.whitelist()
def card_absent(filters=None):
	return _card("absent")


@frappe.whitelist()
def card_late(filters=None):
	return _card("late")


@frappe.whitelist()
def card_scheduled(filters=None):
	return _card("scheduled")


@frappe.whitelist()
def card_accuracy(filters=None):
	"""Typical +/- error of the 'present' forecast, in people per day."""
	_check()
	d = _load()
	if not d:
		return {"value": 0, "fieldtype": "Int"}
	return {"value": round(d["scopes"]["ALL"]["backtest"]["present"]["mae_persons"]), "fieldtype": "Int"}


@frappe.whitelist()
def export_csv(scope="ALL"):
	_check()
	d = _load()
	rows = d["scopes"].get(scope, d["scopes"]["ALL"])["forecast"]
	wx = {w["date"]: w for w in d["weather"]}
	buf = io.StringIO()
	cols = ["date", "headcount", "scheduled", "holiday", "present", "present_lo", "present_hi", "absent", "half_day", "on_leave", "late", "early_exit", "ot_hours"]
	w = csv.writer(buf)
	w.writerow(["scope"] + cols + ["tmax", "tmin", "rain_mm", "aqi"])
	for r in rows:
		x = wx.get(r["date"], {})
		w.writerow([scope] + [r.get(c) for c in cols] + [x.get("tmax"), x.get("tmin"), x.get("rain_mm"), x.get("aqi")])
	frappe.response["filename"] = f"attendance_forecast_{scope}.csv".replace(" ", "_")
	frappe.response["filecontent"] = buf.getvalue()
	frappe.response["type"] = "download"


def daily_refresh():
	"""Scheduler entry: re-run once a day."""
	frappe.enqueue("attendance_ai.forecast.pipeline.run", queue="long", timeout=1800, job_id="attendance_forecast_run", deduplicate=True)
