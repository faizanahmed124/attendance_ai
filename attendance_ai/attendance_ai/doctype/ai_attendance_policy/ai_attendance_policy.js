frappe.ui.form.on("AI Attendance Policy", {
	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(__("Test on a date"), () => {
			frappe.prompt({ fieldname: "date", fieldtype: "Date", label: __("Date"), reqd: 1, default: frappe.datetime.add_days(frappe.datetime.get_today(), -1) }, (v) => {
				frappe.call({
					method: "attendance_ai.audit.api.test_policy",
					args: { policy: frm.doc.name, date: v.date },
					freeze: true,
					callback: (r) => frappe.msgprint({ title: __("Policy test"), message: r.message, indicator: "blue" }),
				});
			}, __("Test this policy"));
		});
	},
});
