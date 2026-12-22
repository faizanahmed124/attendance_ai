"""Build daily history frames from Frappe HRMS tables.

Attendance outcomes are modelled as *rates among scheduled staff* (Holiday / weekly-off rows are
not scheduled), then converted back to headcounts in the model layer.
"""
import frappe
import pandas as pd

# Real roll-out of daily attendance marking; earlier rows are ~200 test records per day.
TRAIN_START = "2026-01-06"
STD_SHIFT_HOURS = 12  # dominant shift length in this company; hours above this count as overtime

RATE_METRICS = {
	"present": "Present",
	"absent": "Absent",
	"half_day": "Half Day",
	"on_leave": "On Leave",
	"late": "Late arrivals",
	"early_exit": "Early exits",
}


def _df(rows):
	return pd.DataFrame([dict(r) for r in rows])


def attendance_daily():
	"""One row per (date, department): counts per status + late / early-exit / overtime."""
	rows = frappe.db.sql(
		"""
		SELECT attendance_date AS date, COALESCE(NULLIF(department, ''), 'Unassigned') AS department,
			SUM(status = 'Present') AS present,
			SUM(status = 'Absent') AS absent,
			SUM(status = 'Half Day') AS half_day,
			SUM(status = 'On Leave') AS on_leave,
			SUM(status IN ('Holiday', 'Rest')) AS holiday,
			SUM(status = 'Present' AND late_entry = 1) AS late,
			SUM(status = 'Present' AND early_exit = 1) AS early_exit,
			SUM(CASE WHEN status = 'Present' AND working_hours > %(h)s
				THEN working_hours - %(h)s ELSE 0 END) AS ot_hours
		FROM tabAttendance
		WHERE docstatus = 1 AND attendance_date >= %(start)s
		GROUP BY attendance_date, department
		""",
		{"start": TRAIN_START, "h": STD_SHIFT_HOURS},
		as_dict=True,
	)
	df = _df(rows)
	df["date"] = pd.to_datetime(df["date"])
	num = [c for c in df.columns if c not in ("date", "department")]
	df[num] = df[num].astype(float)
	df["scheduled"] = df[["present", "absent", "half_day", "on_leave"]].sum(axis=1)
	return df


def active_headcount():
	rows = frappe.db.sql(
		"""SELECT COALESCE(NULLIF(department, ''), 'Unassigned') AS department, COUNT(*) AS n
		FROM tabEmployee WHERE status = 'Active' GROUP BY 1""",
		as_dict=True,
	)
	return {r.department: r.n for r in rows}


def public_holidays():
	"""Non weekly-off holiday dates across all holiday lists."""
	rows = frappe.db.sql("SELECT DISTINCT holiday_date FROM tabHoliday WHERE weekly_off = 0")
	return {pd.Timestamp(r[0]) for r in rows}


def module_daily():
	"""Daily counts for other HRMS modules. Returns {key: (label, DataFrame[date, value], unit)}."""
	q = lambda sql: _df(frappe.db.sql(sql, as_dict=True))
	out = {}

	leave = q(
		"""SELECT from_date AS date, COUNT(*) AS value FROM `tabLeave Application`
		WHERE docstatus = 1 AND status = 'Approved' GROUP BY from_date"""
	)
	out["leave_applications"] = ("Leave applications starting", leave, "count")

	exp = q(
		"""SELECT posting_date AS date, COUNT(*) AS value FROM `tabExpense Claim`
		WHERE docstatus < 2 GROUP BY posting_date"""
	)
	out["expense_claims"] = ("Expense claims filed", exp, "count")

	att_req = q(
		"""SELECT from_date AS date, COUNT(*) AS value FROM `tabAttendance Request`
		WHERE docstatus < 2 GROUP BY from_date"""
	)
	out["attendance_requests"] = ("Attendance requests", att_req, "count")

	for k, (_label, df, _u) in list(out.items()):
		if len(df):
			df["date"] = pd.to_datetime(df["date"])
			df["value"] = df["value"].astype(float)
	return out


def monthly_modules():
	"""Monthly series: payroll cost, joiners, leavers."""
	q = lambda sql: _df(frappe.db.sql(sql, as_dict=True))
	pay = q(
		"""SELECT DATE_FORMAT(start_date, '%Y-%m-01') AS month, SUM(net_pay) AS value, COUNT(*) AS slips
		FROM `tabSalary Slip` WHERE docstatus = 1 GROUP BY month ORDER BY month"""
	)
	join = q(
		"""SELECT DATE_FORMAT(date_of_joining, '%Y-%m-01') AS month, COUNT(*) AS value
		FROM tabEmployee WHERE date_of_joining >= '2026-01-01' GROUP BY month ORDER BY month"""
	)
	leave = q(
		"""SELECT DATE_FORMAT(relieving_date, '%Y-%m-01') AS month, COUNT(*) AS value
		FROM tabEmployee WHERE relieving_date >= '2026-01-01' GROUP BY month ORDER BY month"""
	)
	for df in (pay, join, leave):
		if len(df):
			df["month"] = pd.to_datetime(df["month"])
			df["value"] = df["value"].astype(float)
	return {
		"payroll_net": ("Payroll net pay (PKR)", pay),
		"joiners": ("New joiners", join),
		"leavers": ("Employees leaving", leave),
	}
