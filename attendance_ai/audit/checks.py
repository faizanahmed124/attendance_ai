"""Built-in policy checks. Each takes a DayContext and returns a list of finding dicts:
{attendance, employee, issue, evidence, suggested_status, action_type}. They mirror the rules implemented in the
`attendance_custom_logic` app, so they catch records where those hooks did not run or were bypassed."""
import frappe
from frappe.utils import add_days

REGISTRY = {}


def check(name):
	def deco(fn):
		REGISTRY[name] = fn
		return fn
	return deco


def _f(rec, issue, evidence="", suggested=None, action="Manual review"):
	return {"attendance": rec["name"], "employee": rec["employee"], "issue": issue, "evidence": evidence,
		"suggested_status": suggested, "action_type": action}


# 1 ------------------------------------------------------------------------------------------------
@check("missing_attendance")
def missing_attendance(ctx):
	out = []
	have = {r["employee"] for r in ctx.records_submitted}
	for emp, e in ctx.employees.items():
		if emp in have:
			continue
		p = ctx.punches.get(emp)
		holiday = ctx.is_holiday_for(emp, ctx.date)
		sug = "Holiday" if holiday and not p else "Absent"
		evid = f"{p['count']} punch(es), first {p['first']}, last {p['last']}" if p else "no punches"
		out.append({"attendance": None, "employee": emp, "issue": "Active employee has no attendance record for the day",
			"evidence": evid, "suggested_status": sug,
			"action_type": "Re-evaluate from punches" if p and p["count"] >= 2 else "Create Attendance"})
	return out


# 2 ------------------------------------------------------------------------------------------------
@check("minimum_hours")
def minimum_hours(ctx):
	out = []
	for r in ctx.records_submitted:
		if r["status"] in ("Present", "Half Day") and r["working_hours"] > 0:
			minimum = 2 if r["allow_overtime"] else 4
			if r["working_hours"] < minimum:
				out.append(_f(r, f"Worked {r['working_hours']:.2f} h, below the {minimum} h minimum, but not marked Absent",
					f"working_hours={r['working_hours']:.2f}, overtime-allowed={bool(r['allow_overtime'])}", "Absent", "Set Absent"))
	return out


# 3 ------------------------------------------------------------------------------------------------
@check("sandwich_holiday")
def sandwich_holiday(ctx):
	"""Absent before and after a block of holidays (and not worked on them) -> the holidays count as Absent."""
	out = []
	for r in ctx.records_submitted:
		if r["status"] != "Absent" or not r.get("holiday_list"):
			continue
		hols = ctx.holidays.get(r["holiday_list"], set())
		block, cur = [], add_days(ctx.date, -1)
		while cur in hols:
			block.append(cur)
			cur = add_days(cur, -1)
		if not block:
			continue
		before = ctx.attendance_on(r["employee"], cur)
		if not before or before["status"] != "Absent":
			continue
		for hd in block:
			att = ctx.attendance_on(r["employee"], hd)
			status = att["status"] if att else None
			if status in ("Present", "Work From Home", "Half Day"):
				break  # worked on a holiday: no sandwich
			if ctx.checkins_between(r["employee"], f"{hd} 00:00:00", f"{hd} 23:59:59"):
				break
		else:
			for hd in block:
				att = ctx.attendance_on(r["employee"], hd)
				if not att or att["status"] != "Absent":
					out.append({"attendance": att["name"] if att else None, "employee": r["employee"],
						"issue": f"Sandwich rule: Absent on {cur} and {ctx.date} around holiday {hd}, but holiday is {att['status'] if att else 'missing'}",
						"evidence": f"holiday block {block[-1]}..{block[0]}", "suggested_status": "Absent",
						"action_type": "Set Absent" if att else "Create Attendance", "_date": hd})
	return out


# 4 ------------------------------------------------------------------------------------------------
@check("fake_in_time")
def fake_in_time(ctx):
	out = []
	for r in ctx.records_submitted:
		if r["status"] == "Absent" and r["in_time"] and not r["out_time"] and r["checkin_count"] == 0:
			out.append(_f(r, "Absent record has an in-time but the employee never punched", f"in_time={r['in_time']}, punches=0",
				None, "Manual review"))
	return out


# 5 ------------------------------------------------------------------------------------------------
@check("wrong_absent_has_punches")
def wrong_absent_has_punches(ctx):
	"""Absent while the day's punches, run through HRMS' own shift logic, say otherwise."""
	try:
		from attendance_custom_logic.fix_attendance import _evaluate, _logs_for
	except Exception:  # fix_attendance not importable: nothing to compare against
		return []
	out = []
	for r in ctx.records_submitted:
		if r["status"] != "Absent" or r["checkin_count"] < 2 or r.get("leave_application") or r.get("attendance_request"):
			continue
		try:
			logs = [l for l in _logs_for(r["employee"], ctx.date) if not l.skip_auto_attendance]
			shift = r.get("shift") or next((l.shift for l in logs if l.shift), None)
			if len(logs) < 2 or not shift or not all(l.shift_actual_start for l in logs):
				continue
			for l in logs:
				l.shift = shift
			new = _evaluate(shift, logs)
		except Exception:
			continue
		if new["status"] != "Absent":
			out.append(_f(r, f"Marked Absent but punches show {new['status']} ({(new['working_hours'] or 0):.2f} h)",
				f"{len(logs)} punches, first {logs[0].time}, last {logs[-1].time}", new["status"], "Re-evaluate from punches"))
	return out


# 6 ------------------------------------------------------------------------------------------------
@check("present_without_punches")
def present_without_punches(ctx):
	out = []
	for r in ctx.records_submitted:
		if r["status"] in ("Present", "Half Day") and r["checkin_count"] == 0 and not r.get("attendance_request") \
				and not r.get("leave_application") and not r["is_holiday"]:
			out.append(_f(r, "Marked Present with no check-in punches at all", f"working_hours={r['working_hours']:.2f}, in={r['in_time']}, out={r['out_time']}",
				"Absent", "Manual review"))
	return out


# 7 ------------------------------------------------------------------------------------------------
def _locked_duty(duty_hours):
	total = int(float(duty_hours) * 60)
	rem = total % 60
	slab = 0 if rem < 15 else 15 if rem < 30 else 30 if rem < 45 else 45
	return ((total // 60) * 60 + slab) / 60


def _holiday_ot_case(r):
	return (r["employment_type"] or "").lower() == "permanent" and r["is_holiday"] and r["status"] == "Present" and r["allow_overtime"]


@check("duty_hours_slab")
def duty_hours_slab(ctx):
	out = []
	for r in ctx.records_submitted:
		if r["status"] not in ("Present", "Half Day") or r["working_hours"] <= 0:
			continue
		if _holiday_ot_case(r):
			expected = 0.0
		else:
			expected = _locked_duty(min(r["working_hours"], 8.0))
		if abs(expected - r["custom_duty_hours"]) > 0.02:
			out.append(_f(r, f"Duty hours {r['custom_duty_hours']:.2f} but policy gives {expected:.2f}",
				f"working_hours={r['working_hours']:.2f} (duty = min(hours, 8) rounded down to a 15-minute slab)", None, "Recalculate duty/overtime"))
	return out


# 8 ------------------------------------------------------------------------------------------------
def expected_overtime(r):
	"""Same slab logic as attendance_custom_logic.overtime_calculation.calculate_overtime."""
	if r["status"] not in ("Present", "Half Day") or r["working_hours"] <= 0:
		return 0.0
	wh = r["working_hours"]
	if _holiday_ot_case(r):
		return float(f"{(15 * round(int(wh * 60) / 15)) / 60:.2f}")
	if wh < 8 or not r["allow_overtime"] or wh <= 8 or not (r["in_time"] and r["out_time"]):
		return 0.0
	diff = r["out_time"] - r["in_time"]
	worked = diff.days * 24 * 60 + diff.seconds // 60
	ot = worked - 480
	if ot <= 0:
		return 0.0
	late = r["custom_late_minutes"] or 0
	if late == 0:
		rounded = (ot // 30) * 30
	elif ot < 15:
		rounded = 0
	elif ot < 30:
		rounded = 15
	elif ot < 45:
		rounded = 30
	elif ot < 70:
		rounded = 45
	else:
		rounded = (ot // 15) * 15
	return float(f"{rounded / 60:.2f}")


@check("overtime_slab")
def overtime_slab(ctx):
	out = []
	for r in ctx.records_submitted:
		if r["custom_overtime"] < 0 or r.get("leave_application"):
			continue  # short-leave deductions are stored as negative overtime on purpose
		expected = expected_overtime(r)
		if abs(expected - r["custom_overtime"]) > 0.02:
			who = "overtime not allowed for this employee" if not r["allow_overtime"] and r["custom_overtime"] > 0 else "slab mismatch"
			out.append(_f(r, f"Overtime {r['custom_overtime']:.2f} h but policy gives {expected:.2f} h ({who})",
				f"status={r['status']}, working_hours={r['working_hours']:.2f}, late_minutes={r['custom_late_minutes']:.0f}, "
				f"in={r['in_time']}, out={r['out_time']}", None, "Recalculate duty/overtime"))
	return out


# 9 ------------------------------------------------------------------------------------------------
@check("duplicate_attendance")
def duplicate_attendance(ctx):
	out = []
	for emp, recs in ctx.by_employee.items():
		if len(recs) > 1:
			prio = {"Present": 2, "Half Day": 1, "Work From Home": 1}
			keep = max(recs, key=lambda r: (prio.get(r["status"], 0), r["working_hours"]))
			for r in recs:
				if r["name"] != keep["name"]:
					out.append(_f(r, f"Duplicate attendance for the day (keeping {keep['name']}: {keep['status']})",
						f"{len(recs)} records: " + ", ".join(f"{x['name']}={x['status']}" for x in recs), None, "Manual review"))
	return out
