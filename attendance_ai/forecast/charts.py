"""Chart data for the Attendance Forecast dashboard (reads the cached forecast.json)."""
import json
import os

import frappe

from attendance_ai.forecast.pipeline import out_path

ROLES = {"System Manager", "HR Manager", "HR User"}


def _load():
	if not ROLES & set(frappe.get_roles()):
		frappe.throw("Not permitted", frappe.PermissionError)
	if not os.path.exists(out_path()):
		return None
	with open(out_path()) as f:
		return json.load(f)


def _label(d):
	import datetime

	return datetime.date.fromisoformat(d).strftime("%d %b")


def get_kind(kind):
	"""Returns {labels, datasets} for the named chart kind."""
	d = _load()
	if not d:
		return {"labels": [], "datasets": []}
	sc = d["scopes"]["ALL"]
	rows = [r for r in sc["forecast"] if r["scheduled"] > 0 or True]
	labels = [_label(r["date"]) for r in rows]
	col = lambda k: [round(r[k], 1) for r in rows]

	if kind == "present_absent":
		return {"labels": labels, "datasets": [{"name": "Present", "values": col("present")}, {"name": "Absent", "values": col("absent")},
			{"name": "Present (low 90%)", "values": col("present_lo")}, {"name": "Present (high 90%)", "values": col("present_hi")}]}
	if kind == "late_early":
		return {"labels": labels, "datasets": [{"name": "Late arrivals", "values": col("late")}, {"name": "Early exits", "values": col("early_exit")}]}
	if kind == "ot_hours":
		return {"labels": labels, "datasets": [{"name": "Overtime hours", "values": col("ot_hours")}]}
	if kind == "staffing":
		return {"labels": labels, "datasets": [{"name": "Scheduled staff", "values": col("scheduled")}, {"name": "Off / holiday", "values": col("holiday")}]}
	if kind == "weather":
		wx = {w["date"]: w for w in d["weather"]}
		return {"labels": labels, "datasets": [
			{"name": "Max temp °C", "values": [wx.get(r["date"], {}).get("tmax") for r in rows]},
			{"name": "Min temp °C", "values": [wx.get(r["date"], {}).get("tmin") for r in rows]},
			{"name": "Rain mm", "values": [wx.get(r["date"], {}).get("rain_mm") or 0 for r in rows]}]}
	if kind == "aqi":
		wx = {w["date"]: w for w in d["weather"]}
		return {"labels": labels, "datasets": [{"name": "Air quality (US AQI)", "values": [round(wx.get(r["date"], {}).get("aqi") or 0) for r in rows]}]}
	if kind == "accuracy":
		order = ["present", "absent", "late", "early_exit", "on_leave", "half_day"]
		bt = sc["backtest"]
		names = {"present": "Present", "absent": "Absent", "late": "Late", "early_exit": "Early exit", "on_leave": "On leave", "half_day": "Half day"}
		return {"labels": [names[k] for k in order], "datasets": [
			{"name": "Model error (people/day)", "values": [bt[k]["mae_persons"] for k in order]},
			{"name": "Simple weekday baseline", "values": [bt[k]["naive_mae_persons"] for k in order]}]}
	if kind == "weather_impact":
		wi = d["weather_impact"]
		ev = list(wi["present"].keys())
		return {"labels": [wi["present"][e]["label"] for e in ev], "datasets": [
			{"name": "Present (people/day)", "values": [wi["present"][e]["persons"] or 0 for e in ev]},
			{"name": "Late arrivals (people/day)", "values": [wi["late"][e]["persons"] or 0 for e in ev]}]}
	return {"labels": [], "datasets": []}
