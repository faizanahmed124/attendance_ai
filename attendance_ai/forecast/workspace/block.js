// Attendance Forecast dashboard. Runs inside a Workspace "Custom HTML Block" (root_element = shadow root).
const root = root_element.querySelector("#af-root");
const esc = (s) => frappe.utils.escape_html(String(s ?? ""));
const fmt = (n) => (n == null ? "–" : Math.round(n).toLocaleString());
const MODEL = { naive: "Same-weekday baseline", ridge: "Calendar model", naive_wx: "Baseline + weather", ridge_wx: "Calendar + weather model" };
const METRIC = { present: "Present", absent: "Absent", half_day: "Half day", on_leave: "On leave", late: "Late arrivals", early_exit: "Early exits", ot_hours: "Overtime hours" };
const BADGE = { ok: "green", low: "orange", insufficient: "red" };
let scope = "ALL";

function load() {
	root.innerHTML = '<p class="text-muted">Loading forecast…</p>';
	frappe.call({
		method: "attendance_ai.forecast.api.get_forecast",
		args: { scope },
		callback: (r) => render(r.message),
		error: () => (root.innerHTML = '<p class="text-danger">Could not load the forecast (check permissions / server log).</p>'),
	});
}

function refresh() {
	frappe.call({
		method: "attendance_ai.forecast.api.refresh_forecast",
		callback: (r) =>
			frappe.show_alert({ message: r.message.message, indicator: r.message.queued ? "blue" : "orange" }),
	});
}

function card(label, value, sub) {
	return `<div class="af-card"><div class="af-card-label">${label}</div><div class="af-card-value">${value}</div><div class="af-card-sub text-muted small">${sub}</div></div>`;
}

function render(d) {
	if (!d || !d.ready) {
		root.innerHTML = '<p class="text-muted">No forecast generated yet. Run <code>bench --site &lt;site&gt; execute attendance_ai.forecast.pipeline.run</code> or press Refresh.</p><button class="btn btn-primary btn-sm" id="af-refresh">Refresh forecast</button>';
		root.querySelector("#af-refresh").onclick = refresh;
		return;
	}
	const f = d.forecast;
	const next = f.find((r) => r.scheduled > 0) || f[0];
	const wx = Object.fromEntries(d.weather.map((w) => [w.date, w]));

	let h = `<div class="af-toolbar">
		<select class="form-control input-sm" id="af-scope">${["ALL"].concat(d.departments).map((x) => `<option ${x === d.scope ? "selected" : ""}>${esc(x)}</option>`).join("")}</select>
		<button class="btn btn-default btn-sm" id="af-export">Export CSV</button>
		<button class="btn btn-primary btn-sm" id="af-refresh">Refresh forecast</button>
	</div>`;
	h += `<div class="text-muted small">Weather: ${esc(d.city)} · history through <b>${d.data_end}</b> · generated ${d.generated_at} · ${d.training_days} training days · active headcount <b>${fmt(d.headcount)}</b></div>`;
	d.notes.forEach((n) => (h += n.startsWith("Attendance is only marked") ? `<div class="af-warn">⚠ ${esc(n)}</div>` : ""));

	h += `<div class="af-cards">
		${card("Next working day", next.date, "Scheduled: " + fmt(next.scheduled))}
		${card("Expected present", fmt(next.present), `${fmt(next.present_lo)} – ${fmt(next.present_hi)} (90%)`)}
		${card("Expected absent", fmt(next.absent), `${fmt(next.absent_lo)} – ${fmt(next.absent_hi)} (90%)`)}
		${card("Expected late", fmt(next.late), "Early exit: " + fmt(next.early_exit))}
		${card("Typical error (present)", "±" + fmt(d.backtest.present.mae_persons), "people / day, backtested")}
	</div>`;

	h += `<h5>Daily forecast</h5><div id="af-chart"></div><div class="af-table-wrap"><table class="table table-bordered table-sm af-table"><thead><tr>
		<th>Date</th><th>Day</th><th>Weather</th><th class="text-right">Scheduled</th><th class="text-right">Off / holiday</th>
		<th class="text-right">Present</th><th class="text-right">Absent</th><th class="text-right">Late</th><th class="text-right">Early exit</th>
		<th class="text-right">Half day</th><th class="text-right">On leave</th><th class="text-right">OT hrs</th></tr></thead><tbody>`;
	f.forEach((r) => {
		const w = wx[r.date];
		const dow = new Date(r.date + "T00:00:00").toLocaleDateString("en", { weekday: "short" });
		const wt = w ? `${Math.round(w.tmin)}–${Math.round(w.tmax)}°C${w.rain_mm >= 1 ? " 🌧 " + w.rain_mm + "mm" : ""}${w.aqi >= 200 ? " 😷 AQI " + Math.round(w.aqi) : ""}` : "";
		h += `<tr><td>${r.date}</td><td>${dow}</td><td>${wt}</td><td class="text-right">${fmt(r.scheduled)}</td><td class="text-right">${fmt(r.holiday)}</td>
			<td class="text-right"><b>${fmt(r.present)}</b> <span class="text-muted small">(${fmt(r.present_lo)}–${fmt(r.present_hi)})</span></td>
			<td class="text-right">${fmt(r.absent)}</td><td class="text-right">${fmt(r.late)}</td><td class="text-right">${fmt(r.early_exit)}</td>
			<td class="text-right">${fmt(r.half_day)}</td><td class="text-right">${fmt(r.on_leave)}</td><td class="text-right">${fmt(r.ot_hours)}</td></tr>`;
	});
	h += "</tbody></table></div>";

	// weather impact
	const wi = d.weather_impact;
	const cell = (m, e) => {
		const x = wi[m][e];
		if (x.persons == null) return '<td class="text-muted text-right">n/a</td>';
		const sig = x.p != null && x.p < 0.05;
		return `<td class="text-right ${sig ? "af-sig" : "text-muted"}">${x.persons > 0 ? "+" : ""}${x.persons}${sig ? " ★" : ""}</td>`;
	};
	h += `<h5>Weather impact (company-wide, people per day vs nearby same-weekday days)</h5><table class="table table-bordered table-sm af-table"><thead><tr>
		<th>Condition</th><th class="text-right">Days</th><th class="text-right">Present</th><th class="text-right">Absent</th><th class="text-right">Late</th><th class="text-right">Early exit</th></tr></thead><tbody>`;
	Object.keys(wi.present).forEach((e) => {
		h += `<tr><td>${esc(wi.present[e].label)}</td><td class="text-right">${wi.present[e].n}</td>${cell("present", e)}${cell("absent", e)}${cell("late", e)}${cell("early_exit", e)}</tr>`;
	});
	h += `</tbody></table><p class="text-muted small">★ = statistically significant (p&lt;0.05). Un-starred values are within normal day-to-day noise: a hint, not a rule.</p>`;

	// accuracy
	h += `<h5>Model accuracy (rolling backtest, 14-day horizon)</h5><table class="table table-bordered table-sm af-table"><thead><tr><th>Metric</th><th>Model used</th>
		<th class="text-right">Typical error (people/day)</th><th class="text-right">Same-weekday baseline</th><th class="text-right">Weather adds</th></tr></thead><tbody>`;
	Object.keys(d.backtest).forEach((k) => {
		const b = d.backtest[k];
		const lift = b.weather_lift == null ? "–" : (b.weather_lift > 0 ? "+" : "") + Math.round(b.weather_lift * 100) + "%";
		h += `<tr><td>${METRIC[k] || k}</td><td>${MODEL[b.model] || b.model}</td><td class="text-right">${b.mae_persons}</td><td class="text-right">${b.naive_mae_persons ?? "–"}</td><td class="text-right">${lift}</td></tr>`;
	});
	h += `</tbody></table><p class="text-muted small">The best of four models per metric is chosen on held-out data, so weather is only used where it improved accuracy (negative “weather adds” = it did not help).</p>`;

	// other modules
	h += `<h5>Other HR modules</h5><table class="table table-bordered table-sm af-table"><thead><tr><th>Module</th><th>Confidence</th><th>Forecast</th><th>Notes</th></tr></thead><tbody>`;
	Object.values(d.modules).forEach((m) => {
		const fc = m.rows && m.rows.length ? `next 7 days: <b>${Math.round(m.rows.slice(0, 7).reduce((a, r) => a + r.value, 0))}</b>` : "–";
		h += `<tr><td>${esc(m.label)}</td><td><span class="indicator-pill ${BADGE[m.status]}">${m.status}</span></td><td>${fc}</td><td class="text-muted small">${esc(m.note)}</td></tr>`;
	});
	Object.values(d.monthly).forEach((m) => {
		const fc = m.rows ? m.rows.map((r) => `${r.month}: <b>${Math.round(r.value).toLocaleString()}</b>`).join("<br>") : "–";
		h += `<tr><td>${esc(m.label)}</td><td><span class="indicator-pill ${BADGE[m.status]}">${m.status}</span></td><td>${fc}</td><td class="text-muted small">${esc(m.note)}</td></tr>`;
	});
	h += `</tbody></table><h5>Notes</h5><ul class="text-muted small">${d.notes.map((n) => `<li>${esc(n)}</li>`).join("")}</ul>`;

	root.innerHTML = h;
	root.querySelector("#af-scope").onchange = (e) => ((scope = e.target.value), load());
	root.querySelector("#af-refresh").onclick = refresh;
	root.querySelector("#af-export").onclick = () => window.open(`/api/method/attendance_ai.forecast.api.export_csv?scope=${encodeURIComponent(d.scope)}`);

	const hist = d.history.slice(-21);
	const pad = (n) => new Array(n).fill(null);
	const hv = hist.map((r) => r.present);
	new frappe.Chart(root.querySelector("#af-chart"), {
		type: "line",
		height: 260,
		colors: ["#2e8b57", "#1b5e20", "#bbb", "#bbb"],
		lineOptions: { hideDots: 1, regionFill: 0 },
		axisOptions: { xIsSeries: 1 },
		data: {
			labels: hist.map((r) => r.date).concat(f.map((r) => r.date)),
			datasets: [
				{ name: "Actual present", values: hv.concat(pad(f.length)), chartType: "line" },
				{ name: "Forecast present", values: pad(hist.length - 1).concat([hv[hv.length - 1]], f.map((r) => r.present)), chartType: "line" },
				{ name: "Lower (90%)", values: pad(hist.length).concat(f.map((r) => r.present_lo)), chartType: "line" },
				{ name: "Upper (90%)", values: pad(hist.length).concat(f.map((r) => r.present_hi)), chartType: "line" },
			],
		},
	});
}

load();
