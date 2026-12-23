"""Creates/updates the Attendance AI workspaces: 'Attendance Forecast' and 'AI Audit Center' (number cards, charts,
the forecast dashboard block, shortcuts). Idempotent; also runs after every migrate (see hooks.after_migrate)."""
import json
import os

import frappe

FORECAST_WS = "Attendance Forecast"
AUDIT_WS = "AI Audit Center"
BLOCK = "Attendance Forecast Dashboard"
ROLES = ["System Manager", "HR Manager", "HR User"]
MODULE = "Attendance Ai"
FORECAST_API = "attendance_ai.forecast.api."
AUDIT_API = "attendance_ai.audit.api."
FORECAST_SRC = "AI Attendance Forecast Series"
AUDIT_SRC = "AI Attendance Audit Series"

# (label, method, color)
FORECAST_CARDS = [
	("Forecast: Present (next day)", FORECAST_API + "card_present", "#2e8b57"),
	("Forecast: Absent (next day)", FORECAST_API + "card_absent", "#d9534f"),
	("Forecast: Late (next day)", FORECAST_API + "card_late", "#f0ad4e"),
	("Forecast: Scheduled Staff", FORECAST_API + "card_scheduled", "#4f8fd9"),
	("Forecast: Typical Error (people)", FORECAST_API + "card_accuracy", "#8e6bbf"),
]
AUDIT_CARDS = [
	("AI Audit: Open Flags (latest day)", AUDIT_API + "card_open_flags", "#d9534f"),
	("AI Audit: Records Audited (latest day)", AUDIT_API + "card_audited_records", "#2e8b57"),
]
# (chart name, source, kind, chart type, color)
FORECAST_CHARTS = [
	("Forecast: Present vs Absent (next days)", FORECAST_SRC, "present_absent", "Line", "#2e8b57"),
	("Forecast: Late Arrivals & Early Exits", FORECAST_SRC, "late_early", "Bar", "#f0ad4e"),
	("Forecast: Weather (Lahore)", FORECAST_SRC, "weather", "Line", "#4f8fd9"),
	("Forecast: Air Quality (AQI)", FORECAST_SRC, "aqi", "Bar", "#8e6bbf"),
	("Forecast: Overtime Hours", FORECAST_SRC, "ot_hours", "Line", "#d9534f"),
	("Forecast: Scheduled Staff vs Off/Holiday", FORECAST_SRC, "staffing", "Bar", "#4f8fd9"),
	("Forecast: Model Accuracy vs Baseline", FORECAST_SRC, "accuracy", "Bar", "#2e8b57"),
	("Forecast: Weather Impact (people/day)", FORECAST_SRC, "weather_impact", "Bar", "#f0ad4e"),
]
AUDIT_CHARTS = [
	("AI Audit: Flags per Day by Agent", AUDIT_SRC, "flags_per_day", "Bar", "#d9534f"),
	("AI Audit: Records Audited per Day", AUDIT_SRC, "records_per_day", "Line", "#2e8b57"),
	("AI Audit: Flags by Policy", AUDIT_SRC, "by_policy", "Bar", "#f0ad4e"),
	("AI Audit: Flags by Severity", AUDIT_SRC, "by_severity", "Donut", "#d9534f"),
	("AI Audit: Flags by Department (top 10)", AUDIT_SRC, "by_department", "Bar", "#4f8fd9"),
	("AI Audit: Flags by Resolution", AUDIT_SRC, "by_resolution", "Donut", "#2e8b57"),
]
FORECAST_SHORTCUTS = [
	{"label": "Attendance", "type": "DocType", "link_to": "Attendance", "doc_view": "List"},
	{"label": "Employee Checkin", "type": "DocType", "link_to": "Employee Checkin", "doc_view": "List"},
	{"label": "Leave Application", "type": "DocType", "link_to": "Leave Application", "doc_view": "List"},
	{"label": "Expense Claim", "type": "DocType", "link_to": "Expense Claim", "doc_view": "List"},
]
AUDIT_SHORTCUTS = [
	{"label": "AI Attendance Audit", "type": "DocType", "link_to": "AI Attendance Audit", "doc_view": "List"},
	{"label": "AI Attendance Policy", "type": "DocType", "link_to": "AI Attendance Policy", "doc_view": "List"},
	{"label": "New Policy", "type": "DocType", "link_to": "AI Attendance Policy", "doc_view": "New"},
	{"label": "Attendance", "type": "DocType", "link_to": "Attendance", "doc_view": "List"},
]


def _read(name):
	with open(os.path.join(os.path.dirname(__file__), "workspace", name)) as f:
		return f.read()


def _upsert(doctype, name, values, children=None, key="name"):
	"""Create or update by name (hash-named Number Card / Dashboard Chart are matched on label / chart_name)."""
	match = {"Number Card": "label", "Dashboard Chart": "chart_name"}.get(doctype)
	existing = frappe.db.get_value(doctype, {match: name}) if match else (name if frappe.db.exists(doctype, name) else None)
	doc = frappe.get_doc(doctype, existing) if existing else frappe.new_doc(doctype)
	doc.update(values)
	if not existing and doctype in ("Custom HTML Block", "Dashboard Chart Source"):
		doc.name = name
	for table, rows in (children or {}).items():
		doc.set(table, [])
		for row in rows:
			doc.append(table, row)
	doc.flags.ignore_permissions = True
	doc.save() if existing else doc.insert()
	return doc


def _hdr(text, i):
	return {"id": f"h{i}", "type": "header", "data": {"text": f'<span class="h4"><b>{text}</b></span>', "col": 12}}


def _cards(prefix, cards, col=4):
	return [{"id": f"{prefix}{i}", "type": "number_card", "data": {"number_card_name": c[0], "col": col}} for i, c in enumerate(cards)]


def _charts(prefix, charts, col=6):
	return [{"id": f"{prefix}{i}", "type": "chart", "data": {"chart_name": c[0], "col": col}} for i, c in enumerate(charts)]


def _shortcuts(prefix, shortcuts, col=3):
	return [{"id": f"{prefix}{i}", "type": "shortcut", "data": {"shortcut_name": s["label"], "col": col}} for i, s in enumerate(shortcuts)]


def _workspace(name, icon, seq, content, shortcuts, cards, charts, blocks=()):
	_upsert("Workspace", name, {
		"label": name, "title": name, "module": MODULE, "public": 1, "is_hidden": 0,
		"icon": icon, "content": json.dumps(content), "sequence_id": seq,
	}, {
		"roles": [{"role": r} for r in ROLES],
		"shortcuts": shortcuts,
		"number_cards": [{"number_card_name": c[0], "label": c[0]} for c in cards],
		"charts": [{"chart_name": c[0], "label": c[0]} for c in charts],
		"custom_blocks": [{"custom_block_name": b, "label": b} for b in blocks],
	})


def install():
	for label, method, color in FORECAST_CARDS + AUDIT_CARDS:
		_upsert("Number Card", label, {"label": label, "type": "Custom", "method": method, "is_public": 1, "color": color, "show_percentage_stats": 0})

	for src in (FORECAST_SRC, AUDIT_SRC):
		_upsert("Dashboard Chart Source", src, {"source_name": src, "module": MODULE, "timeseries": 0})

	for name, src, kind, ctype, color in FORECAST_CHARTS + AUDIT_CHARTS:
		_upsert("Dashboard Chart", name, {
			"chart_name": name, "chart_type": "Custom", "source": src, "type": ctype, "color": color, "is_public": 1,
			"timeseries": 0, "filters_json": json.dumps({"kind": kind}), "module": MODULE,
		}, {"roles": [{"role": r} for r in ROLES]})

	_upsert("Custom HTML Block", BLOCK, {"html": _read("block.html"), "script": _read("block.js"), "style": _read("block.css"), "private": 0},
		{"roles": [{"role": r} for r in ROLES]})

	forecast = [_hdr("Attendance Forecast — Lahore weather based", 1)] + _cards("n", FORECAST_CARDS) \
		+ [{"id": "b1", "type": "custom_block", "data": {"custom_block_name": BLOCK, "col": 12}}] \
		+ [_hdr("Forecast dashboard", 2)] + _charts("c", FORECAST_CHARTS) \
		+ [_hdr("Source data", 3)] + _shortcuts("s", FORECAST_SHORTCUTS)
	_workspace(FORECAST_WS, "chart", 1.5, forecast, FORECAST_SHORTCUTS, FORECAST_CARDS, FORECAST_CHARTS, [BLOCK])

	audit = [_hdr("AI Attendance Audit — daily at 11:00, covers yesterday", 1)] + _cards("n", AUDIT_CARDS, 6) \
		+ [_hdr("Audit dashboard (last 30 days)", 2)] + _charts("c", AUDIT_CHARTS) \
		+ [_hdr("Audits & policies", 3)] + _shortcuts("s", AUDIT_SHORTCUTS)
	_workspace(AUDIT_WS, "shield", 1.6, audit, AUDIT_SHORTCUTS, AUDIT_CARDS, AUDIT_CHARTS)

	frappe.db.commit()  # nosemgrep
	frappe.clear_cache()
	return "installed"
