// AI Audit Center dashboard (Workspace Custom HTML Block). Needs viz.js (AX) in the same script.
const root = root_element.querySelector("#ax-root");
let days = 30;
const { fmt, esc, PAL } = AX;

function load() {
	frappe.call({
		method: "attendance_ai.audit.api.get_dashboard",
		args: { days },
		callback: (r) => render(r.message),
		error: () => (root.innerHTML = '<div class="ax-empty">Could not load the audit dashboard (check permissions / server log).</div>'),
	});
}

const open_audit = (name) => frappe.set_route("Form", "AI Attendance Audit", name);

function render(d) {
	const L = d.latest;
	const tone = !L ? "idle" : L.result === "All Clear" ? "" : L.high_flags ? "bad" : "warn";
	const title = !L ? "No audit has run yet" : L.result === "All Clear" ? "All attendance is fine" : `${L.flags_total} attendance issue${L.flags_total === 1 ? "" : "s"} need review`;
	const sub = !L
		? "The audit runs every day at 11:00 and checks the previous day. You can also run it now."
		: L.result === "All Clear"
		? `${fmt(L.records_audited)} records for ${L.date} were checked against ${L.policies_checked} policies and screened for unusual patterns. Nothing wrong was found.`
		: `${fmt(L.records_audited)} records for ${L.date} were audited. ${L.high_flags} high severity — ${L.agent1_flags} found by the Policy Auditor, ${L.agent2_flags} by the Anomaly Detector.`;

	let h = `<div class="ax-hero ${tone}"><div class="ax-hero-top"><span class="ax-kicker">AI Attendance Audit${L ? " · " + L.date : ""}</span>
		<span class="ax-hero-pill">${L ? (L.result === "All Clear" ? "✓ All clear" : "● Flags found") : "Waiting for first run"}</span></div>
		<h2>${esc(title)}</h2><p>${esc(sub)}</p><div class="ax-hero-row">
		${L ? `<button class="ax-btn ax-btn-light" data-act="open">Open audit</button>` : ""}
		<button class="ax-btn ax-btn-glass" data-act="run">Run audit now</button>
		<button class="ax-btn ax-btn-glass" data-act="policy">+ New policy</button>
		${L && L.run_finished ? `<span class="ax-hero-pill">Last run ${esc(L.run_finished.slice(0, 16))}</span>` : ""}</div></div>`;

	// KPIs
	const s = d.series, last = (k) => s.map((x) => x[k]);
	const delta = d.previous_flags == null || !L ? null : L.flags_total - d.previous_flags;
	const dchip = delta == null ? "" : `<span class="ax-delta ${delta > 0 ? "up-bad" : delta < 0 ? "down-good" : "flat"}">${delta > 0 ? "▲" : delta < 0 ? "▼" : "•"} ${Math.abs(delta)} vs prev</span>`;
	const kpi = (l, v, sub, spark, acc, extra = "") => `<div class="ax-kpi" style="--acc:${acc}"><span class="ax-kpi-l">${l}</span><span class="ax-kpi-v">${v}</span>
		<div class="ax-kpi-f"><span class="ax-kpi-s">${sub}</span>${extra || spark || ""}</div></div>`;
	h += `<div class="ax-kpis">
		${kpi("Records audited", fmt(L ? L.records_audited : 0), "latest day", AX.spark(last("records"), PAL.green), PAL.green)}
		${kpi("Issues flagged", fmt(L ? L.flags_total : 0), "latest day", AX.spark(last("flags"), PAL.amber), PAL.amber, dchip)}
		${kpi("High severity", fmt(L ? L.high_flags : 0), "need attention first", AX.spark(last("high"), PAL.red), PAL.red)}
		${kpi("Resolved", d.resolved_pct == null ? "–" : d.resolved_pct + "%", `fixed or dismissed · ${d.days}d`, "", PAL.blue)}
		${kpi("Active policies", fmt(d.policies.filter((p) => p.enabled).length), `${d.policies.length} in the library`, "", PAL.violet)}</div>`;

	// range switch
	h += `<div class="ax-section">Trends<span style="margin-left:auto;display:flex;gap:6px;letter-spacing:0;text-transform:none">
		${[14, 30, 90].map((n) => `<button class="ax-btn ax-btn-ghost ${n === d.days ? "on" : ""}" data-days="${n}">${n}d</button>`).join("")}</span></div>`;
	h += `<div class="ax-grid2"><div class="ax-panel"><div class="ax-panel-h"><h3>Issues found per day</h3><span>by agent</span></div><div id="c-flags"></div></div>
		<div class="ax-panel"><div class="ax-panel-h"><h3>Records audited per day</h3><span>last ${d.days} days</span></div><div id="c-records"></div></div></div>`;

	h += `<div class="ax-section">Where the issues come from</div><div class="ax-grid3">
		<div class="ax-panel ax-wide-2"><div class="ax-panel-h"><h3>By policy</h3><span>top ${d.by_policy.length}</span></div><div id="c-policy"></div></div>
		<div class="ax-panel"><div class="ax-panel-h"><h3>Severity</h3></div><div id="c-sev"></div><div class="ax-panel-h" style="margin-top:18px"><h3>Resolution</h3></div><div id="c-res"></div></div>
		<div class="ax-panel"><div class="ax-panel-h"><h3>By department</h3><span>top ${d.by_department.length}</span></div><div id="c-dept"></div></div></div>`;

	h += `<div class="ax-section">Needs review</div><div class="ax-panel"><div class="ax-panel-h"><h3>Open issues</h3><span>highest severity first</span></div>`;
	h += d.needs_review.length
		? `<div class="ax-list">${d.needs_review.map((n, i) => `<div class="ax-row" data-audit="${esc(n.audit)}" data-i="${i}">
			<div>${AX.sev(n.severity)}</div><div class="ax-row-emp"><b>${esc(n.employee_name || n.employee)}</b><span>${esc(n.employee)}${n.department ? " · " + esc(n.department.replace(/ - ATS$/, "")) : ""}</span></div>
			<div class="ax-row-issue"><div title="${esc(n.issue)}">${esc(n.issue)}</div><span>${esc(n.policy)}${n.attendance_date ? " · " + n.attendance_date : ""}</span></div>
			<div>${n.suggested_status ? AX.chip("→ " + n.suggested_status, "blue") : AX.chip(n.action_type === "Manual review" ? "Manual" : n.action_type, "slate")}</div></div>`).join("")}</div>`
		: `<div class="ax-empty">🎉 Nothing is waiting for review.</div>`;
	h += `</div><div class="ax-section">Policy library · the agents read these every day</div><div class="ax-pol">${d.policies.map((p) => `<div class="ax-polcard" data-p="${esc(p.name)}" style="cursor:pointer">
		<span class="ax-dot" style="background:${p.enabled ? PAL.green : "#98a2b3"}"></span><div><b>${esc(p.name)}</b><span>${esc(p.category || p.rule_type)} · ${p.enabled ? (p.last_flags ? p.last_flags + " flagged last run" : "no issues last run") : "disabled"}</span></div></div>`).join("")}</div>`;
	root.innerHTML = h;

	// charts
	const lab = (x) => new Date(x.date + "T00:00:00").toLocaleDateString("en", { day: "numeric", month: "short" });
	const draw = () => {
		AX.bars(root.querySelector("#c-flags"), { labels: s.map(lab), stacked: true, height: 230, series: [{ name: "Policy Auditor", color: PAL.amber, values: s.map((x) => x.a1) }, { name: "Anomaly Detector", color: PAL.violet, values: s.map((x) => x.a2) }] });
		AX.line(root.querySelector("#c-records"), { labels: s.map(lab), height: 230, yMin: 0, series: [{ name: "Records", color: PAL.green, area: true, values: s.map((x) => x.records) }] });
	};
	draw();
	const sevColor = { High: PAL.red, Medium: PAL.amber, Low: PAL.slate }, resColor = { Open: PAL.amber, Fixed: PAL.green, Dismissed: "#98a2b3" };
	AX.ranked(root.querySelector("#c-policy"), d.by_policy.map((x, i) => ({ label: x.label, value: x.value, color: [PAL.amber, PAL.blue, PAL.violet, PAL.teal, PAL.red][i % 5] })));
	AX.donut(root.querySelector("#c-sev"), d.by_severity.map((x) => ({ label: x.label, value: x.value, color: sevColor[x.label] || PAL.slate })), { label: "issues" });
	AX.donut(root.querySelector("#c-res"), d.by_resolution.map((x) => ({ label: x.label, value: x.value, color: resColor[x.label] || PAL.slate })), { label: "issues" });
	AX.ranked(root.querySelector("#c-dept"), d.by_department.map((x) => ({ label: x.label.replace(/ - ATS$/, ""), value: x.value })), { color: PAL.blue });

	// actions
	root.querySelectorAll("[data-act]").forEach((b) => (b.onclick = () => {
		const a = b.dataset.act;
		if (a === "open") open_audit(L.name);
		if (a === "policy") frappe.new_doc("AI Attendance Policy");
		if (a === "run") frappe.call({ method: "attendance_ai.audit.api.run_audit_now", callback: (r) => frappe.show_alert({ message: r.message.message, indicator: "blue" }) });
	}));
	root.querySelectorAll("[data-days]").forEach((b) => (b.onclick = () => ((days = +b.dataset.days), load())));
	root.querySelectorAll(".ax-row").forEach((r) => (r.onclick = () => open_audit(r.dataset.audit)));
	root.querySelectorAll(".ax-polcard").forEach((r) => (r.onclick = () => frappe.set_route("Form", "AI Attendance Policy", r.dataset.p)));
	if (window.ResizeObserver) { let t; new ResizeObserver(() => { clearTimeout(t); t = setTimeout(draw, 120); }).observe(root); }
}
load();
