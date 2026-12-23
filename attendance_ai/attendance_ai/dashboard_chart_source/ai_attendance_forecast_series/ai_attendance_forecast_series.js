frappe.provide("frappe.dashboards.chart_sources");

frappe.dashboards.chart_sources["AI Attendance Forecast Series"] = {
	method: "attendance_ai.attendance_ai.dashboard_chart_source.ai_attendance_forecast_series.ai_attendance_forecast_series.get",
	filters: [],
};
