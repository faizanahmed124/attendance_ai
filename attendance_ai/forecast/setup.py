"""Creates/updates the 'Attendance Forecast' workspace: number cards, the dashboard block and shortcuts.
Idempotent; also runs after every migrate (see hooks.after_migrate)."""
import json
import os

import frappe

WORKSPACE = "Attendance Forecast"
BLOCK = "Attendance Forecast Dashboard"
ROLES = ["System Manager", "HR Manager", "HR User"]
API = "attendance_ai.forecast.api."
CARDS = [
	("Forecast: Present (next day)", "card_present", "#2e8b57"),
	("Forecast: Absent (next day)", "card_absent", "#d9534f"),
	("Forecast: Late (next day)", "card_late", "#f0ad4e"),
	("Forecast: Scheduled Staff", "card_scheduled", "#4f8fd9"),
	("Forecast: Typical Error (people)", "card_accuracy", "#8e6bbf"),
]


def _read(name):
	with open(os.path.join(os.path.dirname(__file__), "workspace", name)) as f:
		return f.read()


def _upsert(doctype, name, values, children=None):
	"""Create or update by name (Number Card is hash-named, so it is matched on label)."""
	existing = frappe.db.get_value(doctype, {"label": name}) if doctype == "Number Card" else (name if frappe.db.exists(doctype, name) else None)
	doc = frappe.get_doc(doctype, existing) if existing else frappe.new_doc(doctype)
	doc.update(values)
	if not existing and doctype == "Custom HTML Block":
		doc.name = name
	for table, rows in (children or {}).items():
		doc.set(table, [])
		for row in rows:
			doc.append(table, row)
	doc.flags.ignore_permissions = True
	doc.save() if existing else doc.insert()
	return doc


def install():
	for label, method, color in CARDS:
		_upsert("Number Card", label, {
			"label": label, "type": "Custom", "method": API + method, "is_public": 1,
			"color": color, "show_percentage_stats": 0,
		})

	_upsert("Custom HTML Block", BLOCK, {
		"html": _read("block.html"), "script": _read("block.js"), "style": _read("block.css"), "private": 0,
	}, {"roles": [{"role": r} for r in ROLES]})

	def hdr(text, i):
		return {"id": f"h{i}", "type": "header", "data": {"text": f'<span class="h4"><b>{text}</b></span>', "col": 12}}

	content = [hdr("Attendance Forecast — Lahore weather based", 1)]
	content += [{"id": f"n{i}", "type": "number_card", "data": {"number_card_name": c[0], "col": 4}} for i, c in enumerate(CARDS)]
	content += [{"id": "b1", "type": "custom_block", "data": {"custom_block_name": BLOCK, "col": 12}}, hdr("Source data", 2)]
	shortcuts = [
		{"label": "Attendance", "type": "DocType", "link_to": "Attendance", "doc_view": "List"},
		{"label": "Employee Checkin", "type": "DocType", "link_to": "Employee Checkin", "doc_view": "List"},
		{"label": "Leave Application", "type": "DocType", "link_to": "Leave Application", "doc_view": "List"},
		{"label": "Expense Claim", "type": "DocType", "link_to": "Expense Claim", "doc_view": "List"},
	]
	content += [{"id": f"s{i}", "type": "shortcut", "data": {"shortcut_name": s["label"], "col": 3}} for i, s in enumerate(shortcuts)]

	_upsert("Workspace", WORKSPACE, {
		"label": WORKSPACE, "title": WORKSPACE, "module": "Attendance Ai", "public": 1, "is_hidden": 0,
		"icon": "chart", "content": json.dumps(content), "sequence_id": 1.5,
	}, {
		"roles": [{"role": r} for r in ROLES],
		"shortcuts": shortcuts,
		"number_cards": [{"number_card_name": c[0], "label": c[0]} for c in CARDS],
		"custom_blocks": [{"custom_block_name": BLOCK, "label": BLOCK}],
	})
	frappe.db.commit()
	frappe.clear_cache()
	return "installed"
