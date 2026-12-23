import frappe

from attendance_ai.forecast.charts import get_kind


@frappe.whitelist()
def get(chart_name=None, chart=None, no_cache=None, filters=None, from_date=None, to_date=None, timespan=None, time_interval=None, heatmap_year=None):
	filters = frappe.parse_json(filters) if filters else {}
	if not isinstance(filters, dict) or not filters.get("kind"):
		raw = frappe.db.get_value("Dashboard Chart", chart_name, "filters_json") if chart_name else None
		filters = frappe.parse_json(raw) if raw else {}
		filters = filters if isinstance(filters, dict) else {}
	return get_kind(filters.get("kind") or "")
