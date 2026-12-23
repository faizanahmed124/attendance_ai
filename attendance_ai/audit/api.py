import frappe
from frappe import _

ROLES = {"System Manager", "HR Manager"}


def _check():
	if not ROLES & set(frappe.get_roles()):
		frappe.throw(_("Only HR Manager / System Manager can do this"), frappe.PermissionError)


@frappe.whitelist()
def run_audit_now(date=None):
	_check()
	frappe.enqueue("attendance_ai.audit.director.run_audit", queue="long", timeout=3000, date=date, notify=False)
	return {"message": _("Audit started. Reload the AI Attendance Audit in a minute.")}


@frappe.whitelist()
def resolve_flags(audit, rows, action):
	"""Apply the suggested fix to (or dismiss) selected flag rows of an audit."""
	_check()
	from attendance_ai.audit import fixer

	rows = frappe.parse_json(rows)
	doc = frappe.get_doc("AI Attendance Audit", audit)
	out = []
	for r in doc.issues:
		if r.name not in rows:
			continue
		label = f"{r.employee} {r.attendance_date}"
		if action == "dismiss":
			r.resolution = "Dismissed"
			out.append(f"{label}: dismissed")
			continue
		if r.resolution == "Fixed":
			out.append(f"{label}: already fixed")
			continue
		try:
			msg = fixer.apply(r)
			r.resolution = "Fixed"
			out.append(f"{label}: ✅ {msg}")
		except Exception as e:
			frappe.db.rollback()
			out.append(f"{label}: ⚠ {e}")
	doc.save(ignore_permissions=True)
	frappe.db.commit()  # nosemgrep
	return out


@frappe.whitelist()
def test_policy(policy, date):
	"""Dry-run one policy on a date and list what it would flag (nothing is written)."""
	_check()
	from attendance_ai.audit import checks, engine
	from attendance_ai.audit.context import DayContext

	ctx = DayContext(date)
	p = frappe.get_doc("AI Attendance Policy", policy)
	if p.rule_type == "Built-in Check":
		found = checks.REGISTRY[p.builtin_check](ctx)
	else:
		from attendance_ai.audit import rules

		conds, then, sug = engine._policy_rule(p)
		found = [{"employee": r["employee"], "issue": "violates rule"} for r in ctx.records_submitted if rules.violated(r, conds, then)]
	head = _("{0} record(s) would be flagged on {1} (of {2} audited).").format(len(found), date, len(ctx.records_submitted))
	sample = "".join(f"<li>{frappe.utils.escape_html(f['employee'])}: {frappe.utils.escape_html(f['issue'])}</li>" for f in found[:15])
	return head + (f"<ul>{sample}</ul>" if sample else "")


@frappe.whitelist()
def get_dashboard(days=30):
	"""Everything the AI Audit Center dashboard shows, in one call."""
	if not {"System Manager", "HR Manager", "HR User"} & set(frappe.get_roles()):
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	from frappe.utils import add_days, getdate

	days = max(7, min(int(days or 30), 180))
	since = add_days(getdate(), -days)
	audits = frappe.get_all("AI Attendance Audit", filters={"audit_date": [">=", since]}, order_by="audit_date asc",
		fields=["name", "audit_date", "result", "flags_total", "high_flags", "agent1_flags", "agent2_flags", "records_audited", "policies_checked", "run_finished", "summary"])
	series = [{"date": str(a.audit_date), "flags": a.flags_total or 0, "high": a.high_flags or 0, "a1": a.agent1_flags or 0,
		"a2": a.agent2_flags or 0, "records": a.records_audited or 0} for a in audits]
	latest = audits[-1] if audits else None

	def grouped(field, limit=10):
		rows = frappe.db.sql(
			f"""SELECT COALESCE(NULLIF(f.{field}, ''), 'Unassigned') k, COUNT(*) n FROM `tabAI Attendance Flag` f
			JOIN `tabAI Attendance Audit` a ON a.name = f.parent WHERE a.audit_date >= %s GROUP BY k ORDER BY n DESC LIMIT {limit}""", (since,))
		return [{"label": r[0], "value": r[1]} for r in rows]

	needs = frappe.db.sql(
		"""SELECT f.employee, f.employee_name, f.department, f.severity, f.issue, f.suggested_status, f.agent, f.policy, f.attendance,
			f.attendance_date, f.action_type, a.name AS audit FROM `tabAI Attendance Flag` f JOIN `tabAI Attendance Audit` a ON a.name = f.parent
		WHERE a.audit_date >= %s AND f.resolution = 'Open'
		ORDER BY FIELD(f.severity, 'High', 'Medium', 'Low'), a.audit_date DESC LIMIT 15""", (since,), as_dict=True)
	for n in needs:
		n["attendance_date"] = str(n["attendance_date"]) if n["attendance_date"] else None

	res = {r["label"]: r["value"] for r in grouped("resolution")}
	total = sum(res.values())
	policies = frappe.get_all("AI Attendance Policy", fields=["name", "enabled", "severity", "category", "last_flags", "rule_type"], order_by="enabled desc, name asc")
	return {
		"days": days,
		"latest": None if not latest else {**{k: latest[k] for k in ("name", "result", "flags_total", "high_flags", "agent1_flags", "agent2_flags", "records_audited", "policies_checked", "summary")},
			"date": str(latest.audit_date), "run_finished": str(latest.run_finished or "")},
		"previous_flags": audits[-2].flags_total if len(audits) > 1 else None,
		"series": series,
		"by_policy": grouped("policy"), "by_severity": grouped("severity"), "by_department": grouped("department", 8),
		"by_resolution": grouped("resolution"), "by_agent": grouped("agent"),
		"resolved_pct": round(100 * (res.get("Fixed", 0) + res.get("Dismissed", 0)) / total) if total else None,
		"needs_review": needs, "policies": policies,
	}
