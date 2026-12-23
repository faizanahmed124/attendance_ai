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


def _latest():
	return frappe.db.get_value("AI Attendance Audit", {}, ["name", "audit_date", "result", "flags_total", "records_audited"], order_by="audit_date desc", as_dict=True)


@frappe.whitelist()
def card_open_flags(filters=None):
	_check()
	a = _latest()
	if not a:
		return {"value": 0, "fieldtype": "Int"}
	n = frappe.db.count("AI Attendance Flag", {"parent": a.name, "resolution": "Open"})
	return {"value": n, "fieldtype": "Int", "route": ["Form", "AI Attendance Audit", a.name]}


@frappe.whitelist()
def card_audited_records(filters=None):
	_check()
	a = _latest()
	return {"value": a.records_audited if a else 0, "fieldtype": "Int", "route": ["Form", "AI Attendance Audit", a.name] if a else None}
