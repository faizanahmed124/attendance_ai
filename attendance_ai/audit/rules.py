"""Evaluates parsed policy conditions against one attendance record (a dict, see context.py)."""
import re

NUMERIC = {"working_hours", "custom_late_minutes", "custom_duty_hours", "custom_overtime", "custom_less_duty_hour",
	"checkin_count", "punch_span_hours", "in_hour", "out_hour"}


def _num(x):
	try:
		return float(x)
	except (TypeError, ValueError):
		return None


def check(record, field, operator, value):
	"""True if `record[field] <operator> value` holds."""
	actual = record.get(field)
	if operator == "is set":
		return actual not in (None, "", 0, 0.0, False) or field in ("checkin_count",) and bool(actual)
	if operator == "is not set":
		return actual in (None, "", 0, 0.0, False)
	if operator in ("in", "not in"):
		options = [v.strip().lower() for v in re.split(r",", str(value or "")) if v.strip()]
		hit = str(actual if actual is not None else "").strip().lower() in options
		return hit if operator == "in" else not hit
	if field in NUMERIC or field in ("late_entry", "early_exit", "allow_overtime", "is_holiday", "has_in_time", "has_out_time"):
		a, b = _num(actual if actual is not None else 0), _num(value)
		if a is None or b is None:
			return False
		return {"=": a == b, "!=": a != b, ">": a > b, ">=": a >= b, "<": a < b, "<=": a <= b}[operator]
	a, b = str(actual if actual is not None else "").strip().lower(), str(value or "").strip().lower()
	if operator == "=":
		return a == b or a in [x.strip() for x in b.split(",")]
	if operator == "!=":
		return a != b and a not in [x.strip() for x in b.split(",")]
	return False


def violated(record, conditions, then):
	"""A record violates a policy when every IF-condition holds but the THEN-assertion does not."""
	for c in conditions:
		if not check(record, c["field"], c["operator"], c.get("value")):
			return False
	return not check(record, then["field"], then["operator"], then.get("value"))


def describe(c):
	if c["operator"] in ("is set", "is not set"):
		return f"{c['field']} {c['operator']}"
	return f"{c['field']} {c['operator']} {c.get('value')}"
