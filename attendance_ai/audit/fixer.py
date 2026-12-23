"""Applies a suggested fix for one flag. Mirrors how attendance_custom_logic itself corrects attendance."""
import frappe
from frappe.utils import getdate

ABSENT_VALUES = {"status": "Absent", "working_hours": 0, "late_entry": 0, "early_exit": 0, "custom_duty_hours": 0,
	"custom_overtime": 0, "custom_less_duty_hour": 0}


def _create(employee, date, status):
	if frappe.db.exists("Attendance", {"employee": employee, "attendance_date": date, "docstatus": ["!=", 2]}):
		raise frappe.ValidationError("an attendance record already exists for that day")
	att = frappe.new_doc("Attendance")
	att.employee, att.attendance_date, att.status = employee, date, status
	att.company = frappe.db.get_value("Employee", employee, "company")
	att.insert(ignore_permissions=True)
	att.submit()
	return att.name


def _reevaluate(employee, date, attendance=None):
	from attendance_custom_logic.fix_attendance import _evaluate, _logs_for
	from hrms.hr.doctype.employee_checkin.employee_checkin import mark_attendance_and_link_log

	logs = [l for l in _logs_for(employee, date) if not l.skip_auto_attendance]
	shift = next((l.shift for l in logs if l.shift), None)
	if len(logs) < 2 or not shift or not all(l.shift_actual_start for l in logs):
		raise frappe.ValidationError("not enough punches/shift information to re-evaluate")
	for l in logs:
		l.shift = shift
	new = _evaluate(shift, logs)
	if attendance:
		doc = frappe.get_doc("Attendance", attendance)
		if doc.status == new["status"]:
			raise frappe.ValidationError(f"HRMS evaluation also gives {new['status']}; nothing to change")
		if doc.docstatus == 1:
			doc.flags.ignore_permissions = True
			doc.cancel()
		frappe.db.sql("UPDATE `tabEmployee Checkin` SET attendance = NULL WHERE attendance = %s", attendance)
		frappe.delete_doc("Attendance", attendance, ignore_permissions=True, force=True)
	mark_attendance_and_link_log(logs, new["status"], date, new["working_hours"], new["late_entry"], new["early_exit"],
		new["in_time"], new["out_time"], shift)
	return f"re-evaluated from punches: {new['status']} ({(new['working_hours'] or 0):.2f} h)"


def apply(row):
	"""`row` is an AI Attendance Flag child row. Returns a short result message; raises on failure."""
	action, att, emp, date = row.action_type, row.attendance, row.employee, getdate(row.attendance_date)
	if action == "Set Absent":
		if att and frappe.db.exists("Attendance", att):
			frappe.db.set_value("Attendance", att, ABSENT_VALUES)
			return "set to Absent"
		return f"created {_create(emp, date, 'Absent')} as Absent"
	if action == "Create Attendance":
		return f"created {_create(emp, date, row.suggested_status or 'Absent')} as {row.suggested_status or 'Absent'}"
	if action == "Re-evaluate from punches":
		return _reevaluate(emp, date, att if att and frappe.db.exists("Attendance", att) else None)
	if action == "Recalculate duty/overtime":
		from attendance_custom_logic.attendance_custom_logic.overtime_calculation import calculate_overtime

		calculate_overtime(frappe.get_doc("Attendance", att))
		return "duty hours and overtime recalculated"
	raise frappe.ValidationError("this flag needs a manual decision")
