"""Agent 1 - Policy Auditor. Applies every enabled `AI Attendance Policy` to the day's attendance."""
import frappe

from attendance_ai.audit import checks, policy_parser, rules


def _policy_rule(p):
	"""(conditions, then, suggested_status) for a plain-English/condition policy, parsing the text if the table is empty."""
	conds = [{"field": c.field, "operator": c.operator, "value": c.value} for c in p.conditions]
	then = {"field": p.then_field, "operator": p.then_operator or "=", "value": p.then_value} if p.then_field else None
	sug = p.suggested_status or None
	if (not conds or not then) and p.policy_text:
		parsed = policy_parser.parse(p.policy_text)
		conds, then, sug = parsed["conditions"], parsed["then"], sug or parsed["suggested_status"]
	if not conds or not then:
		raise policy_parser.PolicyParseError("no rule: add conditions or readable policy text")
	if not sug and then["field"] == "status" and then["operator"] == "=" and "," not in (then.get("value") or ""):
		sug = then["value"]
	return conds, then, sug


def run(ctx):
	"""Returns (flags, policies_checked, stats, problems)."""
	flags, stats, problems, checked = [], {}, [], 0
	emp_name = {e: v.employee_name for e, v in ctx.employees.items()}
	by_name = {r["name"]: r for r in ctx.records}

	for row in frappe.get_all("AI Attendance Policy", filters={"enabled": 1}, pluck="name"):
		p = frappe.get_doc("AI Attendance Policy", row)
		try:
			if p.rule_type == "Built-in Check":
				fn = checks.REGISTRY.get(p.builtin_check)
				if not fn:
					raise ValueError(f"unknown built-in check “{p.builtin_check}”")
				found = fn(ctx)
			else:
				conds, then, sug = _policy_rule(p)
				found = []
				for r in ctx.records_submitted:
					if rules.violated(r, conds, then):
						found.append({
							"attendance": r["name"], "employee": r["employee"], "suggested_status": sug,
							"issue": f"Violates: IF {' AND '.join(rules.describe(c) for c in conds)} THEN {rules.describe(then)}",
							"evidence": f"status={r['status']}, working_hours={r['working_hours']:.2f}, late_min={r['custom_late_minutes']:.0f}, "
								f"overtime={r['custom_overtime']:.2f}, punches={r['checkin_count']}",
							"action_type": "Set Absent" if sug == "Absent" else "Manual review"})
		except Exception as e:  # a broken policy must not stop the audit
			problems.append(f"Policy “{p.name}” could not run: {e}")
			continue
		checked += 1
		stats[p.name] = len(found)
		for f in found:
			rec = by_name.get(f["attendance"]) or {}
			emp = f["employee"]
			e = ctx.employees.get(emp)
			flags.append({
				"attendance": f["attendance"], "employee": emp,
				"employee_name": rec.get("employee_name") or (e.employee_name if e else emp_name.get(emp)),
				"department": rec.get("department") or (e.department if e else None),
				"attendance_date": f.get("_date") or ctx.date, "agent": "Policy Auditor", "policy": p.name, "severity": p.severity,
				"issue": f["issue"], "evidence": f.get("evidence"), "current_status": rec.get("status") or "No record",
				"suggested_status": f.get("suggested_status"), "action_type": f.get("action_type") or "Manual review", "score": 0,
			})
	return flags, checked, stats, problems
