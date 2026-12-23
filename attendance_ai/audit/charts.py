"""Chart data for the AI Attendance Audit dashboard (last 30 days of audits)."""
import frappe
from frappe.utils import add_days, getdate

ROLES = {"System Manager", "HR Manager", "HR User"}
WINDOW = 30


def get_kind(kind):
	if not ROLES & set(frappe.get_roles()):
		frappe.throw("Not permitted", frappe.PermissionError)
	since = add_days(getdate(), -WINDOW)

	if kind == "flags_per_day":
		rows = frappe.get_all("AI Attendance Audit", filters={"audit_date": [">=", since]}, fields=["audit_date", "agent1_flags", "agent2_flags"], order_by="audit_date")
		return {"labels": [r.audit_date.strftime("%d %b") for r in rows], "datasets": [
			{"name": "Policy Auditor", "values": [r.agent1_flags or 0 for r in rows]},
			{"name": "Anomaly Detector", "values": [r.agent2_flags or 0 for r in rows]}]}
	if kind == "records_per_day":
		rows = frappe.get_all("AI Attendance Audit", filters={"audit_date": [">=", since]}, fields=["audit_date", "records_audited"], order_by="audit_date")
		return {"labels": [r.audit_date.strftime("%d %b") for r in rows], "datasets": [{"name": "Records audited", "values": [r.records_audited or 0 for r in rows]}]}

	group = {"by_policy": "policy", "by_severity": "severity", "by_department": "department", "by_resolution": "resolution", "by_agent": "agent"}.get(kind)
	if not group:
		return {"labels": [], "datasets": []}
	rows = frappe.db.sql(
		f"""SELECT COALESCE(NULLIF(f.{group}, ''), 'Unassigned') AS k, COUNT(*) AS n
		FROM `tabAI Attendance Flag` f JOIN `tabAI Attendance Audit` a ON a.name = f.parent
		WHERE a.audit_date >= %s GROUP BY k ORDER BY n DESC LIMIT 10""", (since,))
	if group == "severity":
		order = {"High": 0, "Medium": 1, "Low": 2}
		rows = sorted(rows, key=lambda r: order.get(r[0], 3))
	return {"labels": [r[0] for r in rows], "datasets": [{"name": "Flags", "values": [r[1] for r in rows]}]}
