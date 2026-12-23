frappe.provide("frappe.dashboards.chart_sources");

frappe.dashboards.chart_sources["AI Attendance Audit Series"] = {
	method: "attendance_ai.attendance_ai.dashboard_chart_source.ai_attendance_audit_series.ai_attendance_audit_series.get",
	filters: [],
};
