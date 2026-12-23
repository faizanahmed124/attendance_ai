frappe.ui.form.on("AI Attendance Audit", {
	refresh(frm) {
		const color = { "All Clear": "green", "Flags Found": "orange", Failed: "red", Running: "blue" }[frm.doc.result] || "gray";
		frm.page.set_indicator(frm.doc.result || "", color);
		if (frm.is_new()) return;

		frm.add_custom_button(__("Fix selected"), () => frm.trigger("act_on_selected", "fix") || run("fix"), __("Flags"));
		frm.add_custom_button(__("Dismiss selected"), () => run("dismiss"), __("Flags"));
		frm.add_custom_button(__("Re-run audit for this date"), () => {
			frappe.call({
				method: "attendance_ai.audit.api.run_audit_now",
				args: { date: frm.doc.audit_date },
				callback: (r) => frappe.show_alert({ message: r.message.message, indicator: "blue" }),
			});
		});

		function run(action) {
			const rows = (frm.fields_dict.issues.grid.get_selected_children() || []).map((r) => r.name);
			if (!rows.length) return frappe.msgprint(__("Tick one or more rows in the Issues table first."));
			frappe.confirm(
				action === "fix"
					? __("Apply the suggested fix to {0} selected row(s)? Rows marked “Manual review” are skipped.", [rows.length])
					: __("Dismiss {0} selected row(s) as not a problem?", [rows.length]),
				() =>
					frappe.call({
						method: "attendance_ai.audit.api.resolve_flags",
						args: { audit: frm.doc.name, rows, action },
						freeze: true,
						callback: (r) => {
							frappe.msgprint({ title: __("Result"), message: (r.message || []).join("<br>"), indicator: "blue" });
							frm.reload_doc();
						},
					})
			);
		}
	},
});
