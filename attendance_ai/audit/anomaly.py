"""Agent 2 - Anomaly Detector. An Isolation Forest trained on this company's own recent attendance (no external
model, no API). It scores the audit day against the last 60 days and explains every flag in plain words, so it
catches odd records that no written policy covers (e.g. 3-hour Present from a 12-hour-shift employee)."""
import numpy as np
import pandas as pd
import frappe
from frappe.utils import add_days
from sklearn.ensemble import IsolationForest

LOOKBACK_DAYS = 60
STATUS_CODE = {"Present": 0, "Half Day": 1, "Absent": 2}
FEATURES = ["working_hours", "duty", "overtime", "late_min", "punches", "span", "in_offset", "out_offset", "span_gap", "emp_dev", "status_code"]
LABEL = {
	"working_hours": "working hours", "duty": "duty hours", "overtime": "overtime", "late_min": "late minutes", "punches": "punch count",
	"span": "first-to-last punch hours", "in_offset": "arrival vs shift start (h)", "out_offset": "leaving vs shift end (h)",
	"span_gap": "gap between punches and recorded hours (h)", "emp_dev": "difference from this employee's usual hours (h)", "status_code": "status",
}
SENSITIVITY = 0.003  # roughly the most unusual 0.3% of records become candidates
MIN_Z = 5.0  # ...and at least one feature must be clearly outside the normal range
MAX_FLAGS = 25  # keep the daily report short: only the most unusual records


def _load(date):
	start = add_days(date, -LOOKBACK_DAYS)
	df = pd.DataFrame([dict(r) for r in frappe.db.sql(
		"""SELECT a.name, a.employee, a.employee_name, a.department, a.attendance_date AS date, a.status, a.working_hours,
			a.custom_duty_hours AS duty, a.custom_overtime AS overtime, a.custom_late_minutes AS late_min,
			a.in_time, a.out_time, st.start_time, st.end_time, a.leave_application, a.attendance_request
		FROM tabAttendance a LEFT JOIN `tabShift Type` st ON st.name = a.shift
		WHERE a.docstatus = 1 AND a.status IN ('Present', 'Half Day', 'Absent') AND a.attendance_date BETWEEN %s AND %s""",
		(start, date), as_dict=True)])
	if df.empty:
		return df
	punches = pd.DataFrame([dict(r) for r in frappe.db.sql(
		"""SELECT employee, DATE(shift_start) AS date, COUNT(*) AS punches,
			TIMESTAMPDIFF(MINUTE, MIN(time), MAX(time)) / 60 AS span
		FROM `tabEmployee Checkin` WHERE time >= %s AND time < %s AND shift_start IS NOT NULL
		GROUP BY employee, DATE(shift_start)""", (add_days(start, -1), add_days(date, 2)), as_dict=True)])
	df["date"] = pd.to_datetime(df["date"])
	if punches.empty:
		df["punches"], df["span"] = 0, 0.0
		return df
	punches["date"] = pd.to_datetime(punches["date"])
	return df.merge(punches, on=["employee", "date"], how="left")


def _prepare(df):
	for c in ("working_hours", "duty", "overtime", "late_min", "punches", "span"):
		df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0.0)
	df["status_code"] = df["status"].map(STATUS_CODE).fillna(0)
	day = pd.to_datetime(df["date"])
	ss = pd.to_timedelta(df["start_time"]).fillna(pd.Timedelta(0))
	se = pd.to_timedelta(df["end_time"]).fillna(pd.Timedelta(0))
	se = se.where(se > ss, se + pd.Timedelta(days=1))
	has_in, has_out = df["in_time"].notna(), df["out_time"].notna()
	df["in_offset"] = np.where(has_in, (pd.to_datetime(df["in_time"]) - (day + ss)).dt.total_seconds() / 3600, 0.0)
	df["out_offset"] = np.where(has_out, (pd.to_datetime(df["out_time"]) - (day + se)).dt.total_seconds() / 3600, 0.0)
	df["span_gap"] = df["span"] - df["working_hours"]
	df["emp_dev"] = 0.0
	return df


def run(date, skip_attendance=()):
	"""Returns (flags, info). `skip_attendance`: records already flagged by the Policy Auditor."""
	df = _prepare(_load(date))
	today = df[pd.to_datetime(df["date"]).dt.date == pd.Timestamp(date).date()].copy()
	train = df[pd.to_datetime(df["date"]).dt.date < pd.Timestamp(date).date()].copy()
	info = {"train_rows": int(len(train)), "scored_rows": int(len(today))}
	if len(train) < 5000 or today.empty:
		info["note"] = "not enough history to train yet"
		return [], info

	# employee-relative deviation: today's hours vs the employee's own median over the lookback
	med = train[train["status"] != "Absent"].groupby("employee")["working_hours"].median()
	for frame in (train, today):
		frame["emp_dev"] = frame["working_hours"] - frame["employee"].map(med).fillna(frame["working_hours"])

	X = train[FEATURES].astype(float).values
	model = IsolationForest(n_estimators=200, max_samples=min(4096, len(X)), random_state=7, n_jobs=1).fit(X)
	threshold = np.quantile(model.score_samples(X), SENSITIVITY)
	scores = model.score_samples(today[FEATURES].astype(float).values)

	center = np.median(X, axis=0)
	mad = np.median(np.abs(X - center), axis=0) * 1.4826
	mad = np.where(mad < 0.25, np.where(np.abs(X).std(axis=0) > 0.25, np.abs(X).std(axis=0), 0.25), mad)

	flags = []
	for i, (_, r) in enumerate(today.iterrows()):
		if scores[i] > threshold or r["name"] in skip_attendance:
			continue
		if r.get("leave_application") or r.get("attendance_request"):
			continue
		z = (r[FEATURES].astype(float).values - center) / mad
		top = [j for j in np.argsort(-np.abs(z)) if abs(z[j]) >= MIN_Z][:3]
		if not top:
			continue
		why = "; ".join(f"{LABEL[FEATURES[j]]} {r[FEATURES[j]]:.1f} (usual {center[j]:.1f})" for j in top)
		severity = "High" if scores[i] < threshold - 0.04 else "Medium"
		flags.append({
			"attendance": r["name"], "employee": r["employee"], "employee_name": r["employee_name"], "department": r["department"],
			"attendance_date": date, "agent": "Anomaly Detector", "policy": "Statistical anomaly", "severity": severity,
			"issue": "Unusual record compared with the last 60 days", "evidence": why, "current_status": r["status"],
			"suggested_status": None, "action_type": "Manual review", "score": round(float(-scores[i]), 3),
		})
	flags = sorted(flags, key=lambda f: -f["score"])[:MAX_FLAGS]
	info["flagged"] = len(flags)
	return flags, info
