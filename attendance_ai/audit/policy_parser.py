"""Policy Interpreter: turns a plain-English attendance policy into a structured rule.

    "If working hours < 4 and allow overtime is no then status must be Absent"
      -> conditions [working_hours < 4, allow_overtime = 0]   then [status = Absent]

It is a small hand-built grammar (no external model, no network). Anything it cannot read is reported back
with a hint so the policy can be rewritten or entered with the condition builder instead.
"""
import re

FIELD_PHRASES = {
	"working_hours": ["working hours", "hours worked", "worked hours", "working hour", "total hours"],
	"custom_late_minutes": ["late minutes", "minutes late", "late by", "late mins"],
	"custom_duty_hours": ["duty hours", "duty hour"],
	"custom_overtime": ["overtime hours", "overtime", "ot hours", "ot"],
	"custom_less_duty_hour": ["less duty hours", "less duty hour", "less duty"],
	"allow_overtime": ["allow overtime", "overtime allowed", "overtime is allowed", "ot allowed", "allowed overtime"],
	"checkin_count": ["checkins", "check-ins", "check ins", "punches", "checkin count", "number of punches"],
	"punch_span_hours": ["punch span", "first to last punch hours", "span hours"],
	"late_entry": ["late entry", "late arrival"],
	"early_exit": ["early exit", "early leaving"],
	"is_holiday": ["is holiday", "holiday", "public holiday"],
	"has_in_time": ["in time", "check in time"],
	"has_out_time": ["out time", "check out time", "checkout time"],
	"in_hour": ["in hour", "arrival hour"],
	"out_hour": ["out hour", "leaving hour"],
	"employment_type": ["employment type", "employee type"],
	"department": ["department"],
	"shift": ["shift"],
	"weekday": ["weekday", "day of week", "day"],
	"status": ["attendance status", "status", "attendance"],
}
OPERATORS = [
	(r"is not set|is empty|is missing|not set|missing", "is not set"),
	(r"is set|is filled|exists", "is set"),
	(r"is not equal to|not equal to|is not|isn't|!=|<>", "!="),
	(r"greater than or equal to|at least|>=|not less than", ">="),
	(r"less than or equal to|at most|up to|<=|not more than", "<="),
	(r"greater than|more than|above|over|exceeds|>", ">"),
	(r"less than|below|under|fewer than|<", "<"),
	(r"not in", "not in"),
	(r"equals|equal to|is equal to|==|=|is|are|must be|should be|be", "="),
	(r"\bin\b", "in"),
]
STATUS_WORDS = {"present": "Present", "absent": "Absent", "half day": "Half Day", "halfday": "Half Day",
	"on leave": "On Leave", "leave": "On Leave", "holiday": "Holiday", "work from home": "Work From Home", "wfh": "Work From Home"}
YES = {"yes", "true", "checked", "on", "1", "marked", "set"}
NO = {"no", "false", "unchecked", "off", "0", "not marked"}
BOOL_FIELDS = {"allow_overtime", "late_entry", "early_exit", "is_holiday", "has_in_time", "has_out_time"}
DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


class PolicyParseError(Exception):
	pass


def _find_field(text):
	"""Longest matching field phrase at the start of `text`. Returns (field, rest)."""
	best = None
	for fname, phrases in FIELD_PHRASES.items():
		for p in phrases:
			if text.startswith(p + " ") or text == p or re.match(re.escape(p) + r"\b", text):
				if best is None or len(p) > len(best[1]):
					best = (fname, p)
	if not best:
		raise PolicyParseError(f"could not find a known field at: “{text[:40]}”. Known fields: working hours, late minutes, duty hours, overtime, status, allow overtime, check-ins, late entry, early exit, holiday, in time, out time, shift, department, weekday")
	return best[0], text[len(best[1]):].strip()


def _find_operator(text, field):
	for pattern, op in OPERATORS:
		# comparison words may follow a linking verb: "is less than 4", "must be at least 8"
		prefix = r"(?:(?:is|are|be|must be|should be)\s+)?" if op not in ("=", "in") else ""
		m = re.match(prefix + r"(?:" + pattern + r")(?:\s+|(?=\d)|$)", text) if not pattern.startswith(r"\b") else re.match(pattern, text)
		if m:
			return op, text[m.end():].strip()
	if field in BOOL_FIELDS and not text:
		return "=", "yes"
	raise PolicyParseError(f"could not find an operator (is / < / > / at least …) at: “{text[:40]}”")


def _norm_value(field, op, raw):
	raw = raw.strip().strip(".").strip()
	low = raw.lower()
	if op in ("is set", "is not set"):
		return ""
	if field in BOOL_FIELDS:
		if low in YES or (field == "allow_overtime" and low == "allowed"):
			return "1"
		if low in NO or low in ("not allowed", "none"):
			return "0"
		raise PolicyParseError(f"“{raw}” is not yes/no for {field}")
	if field == "status":
		parts = [p.strip() for p in re.split(r",|\bor\b", low) if p.strip()]
		out = []
		for p in parts:
			p = re.sub(r"^(marked|marked as|as)\s+", "", p)
			if p not in STATUS_WORDS:
				raise PolicyParseError(f"unknown status “{p}” (use Present, Absent, Half Day, On Leave, Holiday, Work From Home)")
			out.append(STATUS_WORDS[p])
		return ", ".join(out)
	if field == "weekday":
		parts = [p.strip() for p in re.split(r",|\bor\b", low) if p.strip()]
		for p in parts:
			if p not in DAYS:
				raise PolicyParseError(f"unknown weekday “{p}”")
		return ", ".join(p.title() for p in parts)
	if field in ("working_hours", "custom_late_minutes", "custom_duty_hours", "custom_overtime", "custom_less_duty_hour", "checkin_count", "punch_span_hours", "in_hour", "out_hour"):
		m = re.match(r"^-?\d+(\.\d+)?", low)
		if not m:
			raise PolicyParseError(f"“{raw}” is not a number for {field}")
		return m.group(0)
	return raw


def _parse_clause(clause):
	clause = clause.strip().strip(",.").strip()
	clause = re.sub(r"^(the|an?)\s+", "", clause)
	clause = re.sub(r"^(attendance\s+)?(of\s+)?", "", clause) if clause.startswith("attendance ") and not clause.startswith("attendance status") else clause
	field, rest = _find_field(clause)
	op, value = _find_operator(rest, field)
	return {"field": field, "operator": op, "value": _norm_value(field, op, value)}


def parse(text):
	"""Returns {'conditions': [...], 'then': {...}, 'suggested_status': str|None}. Raises PolicyParseError."""
	if not text or not text.strip():
		raise PolicyParseError("policy text is empty")
	t = re.sub(r"\s+", " ", text.strip().lower().replace("’", "'"))
	t = re.sub(r"[;\n]", " ", t)
	m = re.match(r"^(?:if|when|whenever|for|where)\s+(.*?)\s*(?:,\s*)?\b(?:then|:)\s+(.*)$", t)
	if not m:
		raise PolicyParseError("write it as: “If <condition> [and <condition>] then <what must be true>”")
	left, right = m.groups()
	conditions = [_parse_clause(c) for c in re.split(r"\s+and\s+", left)]
	right = re.sub(r"^(the\s+)?(attendance\s+)?(?=status)", "", right)
	right = re.sub(r"^(the\s+)?(?=[a-z])", "", right)
	right = re.sub(r"\b(must|should|has to|have to|needs to|need to)\s+be\b", "is", right, count=1)
	right = re.sub(r"\b(must|should)\s+(not\s+)?", lambda mm: "not " if mm.group(2) else "", right, count=1)
	then = _parse_clause(right)
	suggested = None
	if then["field"] == "status" and then["operator"] == "=" and "," not in then["value"]:
		suggested = then["value"]
	return {"conditions": conditions, "then": then, "suggested_status": suggested}
