"""Creates/updates the Attendance AI workspaces: 'Attendance Forecast' and 'AI Audit Center'. Each page is built from
custom HTML blocks (hand-drawn SVG charts, see forecast/workspace/). Idempotent; runs after every migrate."""
import json
import os

import frappe

FORECAST_WS = "Attendance Forecast"
AUDIT_WS = "AI Audit Center"
MODULE = "Attendance Ai"
ROLES = ["System Manager", "HR Manager", "HR User"]
HERE = os.path.dirname(__file__)

# block name -> script file (viz.js, the shared chart toolkit, is prepended to each)
BLOCKS = {
	"Attendance Forecast Outlook": "forecast_outlook.js",
	"Attendance Forecast Details": "forecast_detail.js",
	"AI Audit Dashboard": "audit_dashboard.js",
}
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
	with open(os.path.join(HERE, "workspace", name)) as f:
		return f.read()


def _upsert(doctype, name, values, children=None):
	existing = name if frappe.db.exists(doctype, name) else None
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


def _block(name, i):
	return {"id": f"b{i}", "type": "custom_block", "data": {"custom_block_name": name, "col": 12}}


def _shortcuts(shortcuts):
	return [{"id": f"s{i}", "type": "shortcut", "data": {"shortcut_name": s["label"], "col": 3}} for i, s in enumerate(shortcuts)]


def _workspace(name, icon, seq, blocks, shortcuts):
	content = [_block(b, i) for i, b in enumerate(blocks)] + [{"id": "hs", "type": "header", "data": {"text": '<span class="h5"><b>Shortcuts</b></span>', "col": 12}}] + _shortcuts(shortcuts)
	_upsert("Workspace", name, {
		"label": name, "title": name, "module": MODULE, "public": 1, "is_hidden": 0, "icon": icon,
		"content": json.dumps(content), "sequence_id": seq,
	}, {
		"roles": [{"role": r} for r in ROLES],
		"shortcuts": shortcuts,
		"number_cards": [], "charts": [],
		"custom_blocks": [{"custom_block_name": b, "label": b} for b in blocks],
	})


def _remove_legacy():
	"""Earlier versions used native Number Cards / Dashboard Charts / a plain HTML block; remove them."""
	for dt, filt in (("Number Card", {"label": ["like", "Forecast:%"]}), ("Number Card", {"label": ["like", "AI Audit:%"]}),
			("Dashboard Chart", {"chart_name": ["like", "Forecast:%"]}), ("Dashboard Chart", {"chart_name": ["like", "AI Audit:%"]})):
		for n in frappe.get_all(dt, filters=filt, pluck="name"):
			frappe.delete_doc(dt, n, force=True, ignore_permissions=True)
	for n in ("AI Attendance Forecast Series", "AI Attendance Audit Series"):
		if frappe.db.exists("Dashboard Chart Source", n):
			frappe.delete_doc("Dashboard Chart Source", n, force=True, ignore_permissions=True)
	if frappe.db.exists("Custom HTML Block", "Attendance Forecast Dashboard"):
		frappe.delete_doc("Custom HTML Block", "Attendance Forecast Dashboard", force=True, ignore_permissions=True)


def install():
	viz, css = _read("viz.js"), _read("ax.css")
	for name, script in BLOCKS.items():
		_upsert("Custom HTML Block", name, {"html": _read("block_ax.html"), "script": viz + "\n" + _read(script), "style": css, "private": 0},
			{"roles": [{"role": r} for r in ROLES]})

	_workspace(FORECAST_WS, "chart", 1.5, ["Attendance Forecast Outlook", "Attendance Forecast Details"], FORECAST_SHORTCUTS)
	_workspace(AUDIT_WS, "shield", 1.6, ["AI Audit Dashboard"], AUDIT_SHORTCUTS)
	_remove_legacy()

	frappe.db.commit()  # nosemgrep
	frappe.clear_cache()
	return "installed"
