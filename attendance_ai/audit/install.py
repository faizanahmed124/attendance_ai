"""Seeds the built-in policies (never overwrites a policy that already exists) and hooks the audit into the workspace."""
import frappe

BUILTIN = [
	("Every active employee must have attendance", "High", "Attendance Marking", "missing_attendance",
	 "Active employees must have an attendance record every day (Absent, or Holiday on their holiday). Source: absent_if_no_checkin + holiday_logic."),
	("Minimum working hours", "High", "Attendance Rules", "minimum_hours",
	 "Overtime-allowed employees working under 2 hours and others under 4 hours are Absent. Source: sandwich.apply_minimum_working_hours_rule."),
	("Sandwich holiday rule", "Medium", "Attendance Rules", "sandwich_holiday",
	 "Absent before and after a holiday block, without coming on the holiday, makes the holidays Absent. Source: sandwich.py."),
	("No fake in-time on Absent", "Low", "Data Quality", "fake_in_time",
	 "An Absent record must not carry an in-time if the employee never punched. Source: in_time_logic / clear_fake_in_time."),
	("Absent with valid punches", "High", "Attendance Marking", "wrong_absent_has_punches",
	 "If punches, evaluated by HRMS shift logic, show the employee worked, Absent is wrong. Source: fix_attendance."),
	("Present needs punches", "Medium", "Data Quality", "present_without_punches",
	 "Present/Half Day without any check-in (and no attendance request or leave) should be reviewed."),
	("Duty hours slab", "Medium", "Payroll Impact", "duty_hours_slab",
	 "Duty hours = min(working hours, 8), rounded down to a 15-minute slab. Source: overtime_calculation.lock_duty_hours_to_slab."),
	("Overtime slabs", "High", "Payroll Impact", "overtime_slab",
	 "Overtime only for overtime-allowed employees, using the late/non-late slab rules and the permanent-employee holiday rule. Source: overtime_calculation."),
	("No duplicate attendance", "High", "Attendance Marking", "duplicate_attendance",
	 "One attendance per employee per day. Source: duplicate_inactive_attendance."),
]


def install():
	for name, sev, cat, check, text in BUILTIN:
		if frappe.db.exists("AI Attendance Policy", name):
			continue
		doc = frappe.get_doc({"doctype": "AI Attendance Policy", "policy_name": name, "enabled": 1, "severity": sev, "category": cat,
			"rule_type": "Built-in Check", "builtin_check": check, "policy_text": text})
		doc.insert(ignore_permissions=True)
	frappe.db.commit()  # nosemgrep
