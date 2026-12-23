import frappe
from frappe import _
from frappe.model.document import Document

from attendance_ai.audit import policy_parser


class AIAttendancePolicy(Document):
	def validate(self):
		if self.rule_type == "Built-in Check":
			self.parse_status = "Built-in check"
			return
		# The Policy Auditor reads the plain-English text; conditions typed by hand take priority.
		if self.policy_text and not self.conditions:
			try:
				parsed = policy_parser.parse(self.policy_text)
			except policy_parser.PolicyParseError as e:
				self.parse_status = f"Not understood: {e}"
				if self.enabled:
					frappe.throw(_("The Policy Auditor could not read this policy: {0}").format(e))
				return
			for c in parsed["conditions"]:
				self.append("conditions", c)
			t = parsed["then"]
			self.then_field, self.then_operator, self.then_value = t["field"], t["operator"], t["value"]
			if parsed["suggested_status"] and not self.suggested_status:
				self.suggested_status = parsed["suggested_status"]
			self.parse_status = "Understood ✓"
		elif self.conditions and self.then_field:
			self.parse_status = "Rule entered manually ✓"
		elif self.enabled:
			frappe.throw(_("Write the policy in plain English (If … then …) or add conditions and a THEN rule."))
