"""Audit Director: runs both agents, writes the AI Attendance Audit, and tells HR the outcome."""
from collections import Counter
from datetime import datetime

import frappe
from frappe.utils import add_days, getdate

from attendance_ai.audit import anomaly, engine
from attendance_ai.audit.context import DayContext

SEVERITY_ORDER = {"High": 0, "Medium": 1, "Low": 2}


def _keep_db_usable():
	"""Agent 2 can outlast MariaDB's wait_timeout (60s on some servers): reopen the connection before writing."""
	try:
		frappe.db.sql("select 1")
	except Exception:
		frappe.db.connect()


def daily_audit():
	"""Scheduler entry (11:00): audit yesterday on the long queue."""
	frappe.enqueue("attendance_ai.audit.director.run_audit", queue="long", timeout=3000, job_id="attendance_ai_daily_audit", deduplicate=True)


def _summary(date, ctx, flags, checked, stats, a2info, problems):
	n = len(ctx.records_submitted)
	if not flags and not problems:
		return (f"✅ All attendance for {date} is fine.\n\n{n:,} attendance records and {len(ctx.employees):,} active employees were audited against "
			f"{checked} policies and screened for unusual patterns. No wrong attendance was found.")
	lines = []
	if flags:
		hi = sum(1 for f in flags if f["severity"] == "High")
		lines.append(f"⚠ {len(flags)} attendance issue(s) found for {date} ({hi} high severity) out of {n:,} records.\n")
		lines.append("By policy:")
		for pol, c in Counter(f["policy"] for f in flags).most_common():
			lines.append(f"  • {pol}: {c}")
		top = sorted(flags, key=lambda f: SEVERITY_ORDER.get(f["severity"], 3))[:8]
		lines.append("\nMost important:")
		for f in top:
			fix = f" → suggested: {f['suggested_status']}" if f.get("suggested_status") else ""
			lines.append(f"  • {f['employee']} {f.get('employee_name') or ''} [{f['severity']}]: {f['issue']}{fix}")
	else:
		lines.append(f"✅ No wrong attendance found for {date} ({n:,} records).")
	if a2info.get("note"):
		lines.append(f"\nAnomaly Detector: {a2info['note']}.")
	if problems:
		lines.append("\nPolicies that could not be evaluated (please fix them):")
		lines += [f"  • {p}" for p in problems]
	return "\n".join(lines)


def _notify(audit, ok):
	users = frappe.db.sql_list(
		"""SELECT DISTINCT u.name FROM tabUser u JOIN `tabHas Role` r ON r.parent = u.name AND r.parenttype = 'User'
		WHERE r.role IN ('HR Manager') AND u.enabled = 1 AND u.name NOT IN ('Administrator', 'Guest')""")
	subject = (f"✅ Attendance audit {audit.audit_date}: all attendance is fine" if ok
		else f"⚠ Attendance audit {audit.audit_date}: {audit.flags_total} issue(s) need review")
	for u in users:
		frappe.get_doc({"doctype": "Notification Log", "for_user": u, "type": "Alert", "subject": subject,
			"document_type": "AI Attendance Audit", "document_name": audit.name, "from_user": "Administrator"}).insert(ignore_permissions=True)


def run_audit(date=None, notify=True):
	date = getdate(date) if date else add_days(getdate(), -1)
	started = datetime.now()
	# ---- read phase (all DB reads, then the heavy modelling) -------------------------------------
	ctx = DayContext(date)
	flags, checked, stats, problems = engine.run(ctx)
	skip = {f["attendance"] for f in flags if f["attendance"]}
	try:
		a2_flags, a2info = anomaly.run(date, skip)
	except Exception:
		frappe.log_error(frappe.get_traceback(), "AI Attendance Audit: anomaly detector failed")
		a2_flags, a2info = [], {"note": "anomaly detector failed (see Error Log)"}
	flags += a2_flags

	# ---- write phase --------------------------------------------------------------------------
	_keep_db_usable()
	name = f"AUD-{date}"
	audit = frappe.get_doc("AI Attendance Audit", name) if frappe.db.exists("AI Attendance Audit", name) else frappe.new_doc("AI Attendance Audit")
	prior = {(r.attendance, r.employee, r.policy): r.resolution for r in (audit.get("issues") or [])}
	audit.audit_date = date
	audit.run_started, audit.run_finished = started, datetime.now()
	audit.records_audited, audit.policies_checked = len(ctx.records_submitted), checked
	audit.set("issues", [])
	for f in sorted(flags, key=lambda x: (SEVERITY_ORDER.get(x["severity"], 3), x["employee"])):
		res = prior.get((f["attendance"], f["employee"], f["policy"]), "Open")
		audit.append("issues", {**{k: f.get(k) for k in ("attendance", "employee", "employee_name", "department", "attendance_date", "agent", "policy",
			"severity", "issue", "evidence", "current_status", "suggested_status", "action_type", "score")}, "resolution": res})
	audit.flags_total = len(flags)
	audit.high_flags = sum(1 for f in flags if f["severity"] == "High")
	audit.agent1_flags = sum(1 for f in flags if f["agent"] == "Policy Auditor")
	audit.agent2_flags = len(a2_flags)
	audit.result = "Failed" if problems and not flags and checked == 0 else ("Flags Found" if flags or problems else "All Clear")
	audit.summary = _summary(date, ctx, flags, checked, stats, a2info, problems)
	audit.flags_total = len(audit.issues)
	audit.save(ignore_permissions=True) if audit.get("creation") else audit.insert(ignore_permissions=True)

	for pol, n in stats.items():
		frappe.db.set_value("AI Attendance Policy", pol, {"last_flags": n, "last_run_on": datetime.now()}, update_modified=False)
	frappe.db.commit()  # nosemgrep
	if notify:
		_notify(audit, ok=audit.result == "All Clear")
		frappe.db.commit()  # nosemgrep
	return {"audit": audit.name, "result": audit.result, "flags": audit.flags_total, "records": audit.records_audited}
