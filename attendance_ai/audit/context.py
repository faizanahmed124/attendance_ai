"""Loads everything the agents need for one audit day in a handful of bulk queries."""
from datetime import timedelta

import frappe
from frappe.utils import add_days, getdate

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _td_hours(td):
	return None if td is None else td.total_seconds() / 3600


class DayContext:
	def __init__(self, date):
		self.date = getdate(date)
		self.records = []  # one dict per submitted Attendance on the day
		self.by_employee = {}
		self.employees = {}  # active employees: name -> dict
		self.holidays = {}  # holiday_list -> set(date)
		self.punches = {}  # employee -> dict(count, first, last, span_hours)
		self._load()

	# ---------------------------------------------------------------
	def _load(self):
		d = self.date
		emp_rows = frappe.db.sql(
			"""SELECT name, employee_name, department, holiday_list, employment_type, custom_allow_overtime AS allow_overtime,
				date_of_joining, relieving_date, default_shift
			FROM tabEmployee WHERE status = 'Active' AND date_of_joining <= %s
				AND (relieving_date IS NULL OR relieving_date >= %s)""",
			(d, d), as_dict=True,
		)
		self.employees = {e.name: e for e in emp_rows}

		lists = {e.holiday_list for e in emp_rows if e.holiday_list}
		if lists:
			rows = frappe.db.sql(
				"SELECT parent, holiday_date FROM tabHoliday WHERE parent IN %s AND holiday_date BETWEEN %s AND %s",
				(tuple(lists), add_days(d, -14), add_days(d, 2)),
			)
			for parent, hd in rows:
				self.holidays.setdefault(parent, set()).add(hd)

		# punches belonging to this day's shift (night shifts clock out next morning).
		# Two steps on purpose: (employee, time) is index-covered; shift_start is then fetched by primary key.
		# A single query filtering on shift_start scans the whole 1M+ row table (minutes).
		logs = frappe.db.sql(
			"SELECT name, employee, time FROM `tabEmployee Checkin` WHERE time >= %s AND time < %s", (add_days(d, -1), add_days(d, 2)))
		shift_start = {}
		names = [r[0] for r in logs]
		for i in range(0, len(names), 2000):
			for n, ss in frappe.db.sql("SELECT name, shift_start FROM `tabEmployee Checkin` WHERE name IN %s", (tuple(names[i:i + 2000]),)):
				shift_start[n] = ss
		grouped = {}
		for n, emp, t in logs:
			ss = shift_start.get(n)
			if (ss.date() if ss else t.date()) == d:
				grouped.setdefault(emp, []).append(t)
		for emp, times in grouped.items():
			first, last = min(times), max(times)
			span = (last - first).total_seconds() / 3600 if len(times) > 1 else 0.0
			self.punches[emp] = {"count": len(times), "first": first, "last": last, "span": round(span, 2)}

		att = frappe.db.sql(
			"""SELECT a.name, a.employee, a.employee_name, a.department, a.status, a.working_hours, a.shift, a.in_time, a.out_time,
				a.late_entry, a.early_exit, a.custom_late_minutes, a.custom_duty_hours, a.custom_overtime, a.custom_less_duty_hour,
				a.leave_application, a.attendance_request, a.docstatus, a.attendance_date,
				e.custom_allow_overtime AS allow_overtime, e.holiday_list, e.employment_type,
				st.start_time AS shift_start, st.end_time AS shift_end
			FROM tabAttendance a
			LEFT JOIN tabEmployee e ON e.name = a.employee
			LEFT JOIN `tabShift Type` st ON st.name = a.shift
			WHERE a.attendance_date = %s AND a.docstatus < 2""",
			(d,), as_dict=True,
		)
		for a in att:
			a["allow_overtime"] = 1 if a.get("allow_overtime") else 0
			p = self.punches.get(a["employee"], {})
			a["checkin_count"] = p.get("count", 0)
			a["punch_span_hours"] = p.get("span", 0.0)
			a["is_holiday"] = 1 if d in self.holidays.get(a.get("holiday_list"), set()) else 0
			a["weekday"] = WEEKDAYS[d.weekday()]
			a["has_in_time"] = 1 if a.get("in_time") else 0
			a["has_out_time"] = 1 if a.get("out_time") else 0
			a["in_hour"] = a["in_time"].hour + a["in_time"].minute / 60 if a.get("in_time") else None
			a["out_hour"] = a["out_time"].hour + a["out_time"].minute / 60 if a.get("out_time") else None
			a["working_hours"] = float(a.get("working_hours") or 0)
			for k in ("custom_late_minutes", "custom_duty_hours", "custom_overtime", "custom_less_duty_hour"):
				a[k] = float(a.get(k) or 0)
			self.records.append(a)
		self.records_submitted = [a for a in self.records if a["docstatus"] == 1]
		for a in self.records:
			self.by_employee.setdefault(a["employee"], []).append(a)

	# helpers ---------------------------------------------------------
	def is_holiday_for(self, employee, day):
		e = self.employees.get(employee)
		return bool(e and day in self.holidays.get(e.holiday_list, set()))

	def attendance_on(self, employee, day):
		"""Submitted attendance of an employee on another (nearby) day."""
		return frappe.db.get_value("Attendance", {"employee": employee, "attendance_date": day, "docstatus": 1}, ["name", "status"], as_dict=True)

	def checkins_between(self, employee, start, end):
		return frappe.db.exists("Employee Checkin", {"employee": employee, "time": ["between", [start, end]]})
