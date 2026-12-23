// Attendance Forecast "Outlook" dashboard (Workspace Custom HTML Block). Needs viz.js (AX) in the same script.
const root = root_element.querySelector("#ax-root");
const { fmt, esc, PAL } = AX;
let scope = "ALL";

function load() {
	frappe.call({
		method: "attendance_ai.forecast.api.get_forecast",
		args: { scope },
		callback: (r) => render(r.message),
		error: () => (root.innerHTML = '<div class="ax-empty">Could not load the forecast (check permissions / server log).</div>'),
	});
}

const dayName = (s, o = { weekday: "short", day: "numeric", month: "short" }) => new Date(s + "T00:00:00").toLocaleDateString("en", o);
const todayStr = () => { const t = new Date(); return `${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, "0")}-${String(t.getDate()).padStart(2, "0")}`; };
const aqiBand = (v) => (v <= 100 ? PAL.green : v <= 150 ? PAL.amber : v <= 200 ? "#f97316" : PAL.red);

function render(d) {
	if (!d || !d.ready) {
		root.innerHTML = '<div class="ax-hero idle"><span class="ax-kicker">Attendance forecast</span><h2>No forecast yet</h2><p>Generate it once with <code>bench execute attendance_ai.forecast.pipeline.run</code>, or press the button below.</p><div class="ax-hero-row"><button class="ax-btn ax-btn-light" id="rf">Refresh forecast</button></div></div>';
		root.querySelector("#rf").onclick = refresh;
		return;
	}
	const f = d.forecast, wx = Object.fromEntries(d.weather.map((w) => [w.date, w]));
	const today = todayStr();
	const next = f.find((r) => r.date >= today && r.scheduled > 0) || f.find((r) => r.scheduled > 0) || f[0];
	const w = wx[next.date] || {};
	const mae = d.backtest.present.mae_persons;
	const rainy = f.filter((r) => (wx[r.date] || {}).rain_mm >= 5).length, smoggy = f.filter((r) => { const x = wx[r.date] || {}; return x.aqi >= 200 && !x.aqi_estimated; }).length;
	const working = f.filter((r) => r.scheduled > 0.6 * d.headcount);
	const low = working.reduce((a, b) => (b.present < a.present ? b : a), working[0] || next), high = working.reduce((a, b) => (b.present > a.present ? b : a), working[0] || next);
	const stale = d.notes.find((n) => n.startsWith("Attendance is only marked"));

	let h = `<div class="ax-hero ax-hero-blue"><div class="ax-hero-top"><span class="ax-kicker">Attendance forecast · ${esc(d.city)} weather</span>
		<span class="ax-hero-pill">History through ${d.data_end}</span></div>
		<h2>${fmt(next.present)} employees expected on ${dayName(next.date)}</h2>
		<p>Between ${fmt(next.present_lo)} and ${fmt(next.present_hi)} with 90% confidence, out of ${fmt(next.scheduled)} scheduled. About ${fmt(next.absent)} absent and ${fmt(next.late)} arriving late.</p>
		<div class="ax-hero-row">
		${w.tmax != null ? `<span class="ax-hero-pill">🌡 ${Math.round(w.tmin)}–${Math.round(w.tmax)}°C</span>` : ""}
		${w.rain_mm >= 1 ? `<span class="ax-hero-pill">🌧 ${w.rain_mm} mm rain</span>` : ""}
		${w.aqi ? `<span class="ax-hero-pill">😷 AQI ${Math.round(w.aqi)}</span>` : ""}
		<span class="ax-hero-pill">Typical error ±${fmt(mae)} people</span>
		<button class="ax-btn ax-btn-glass" id="rf">Refresh</button><button class="ax-btn ax-btn-glass" id="ex">Export CSV</button>
		<select class="ax-select" id="sc">${["ALL"].concat(d.departments).map((x) => `<option value="${esc(x)}" ${x === d.scope ? "selected" : ""}>${esc(x === "ALL" ? "Whole company" : x.replace(/ - ATS$/, ""))}</option>`).join("")}</select>
		</div></div>`;
	if (stale) h += `<div class="ax-note">⚠ ${esc(stale)}</div>`;

	h += `<div class="ax-kpis">
		${kpi("Expected present", fmt(next.present), dayName(next.date), PAL.green, AX.spark(f.map((r) => r.present), PAL.green))}
		${kpi("Expected absent", fmt(next.absent), `${(100 * next.absent / (next.scheduled || 1)).toFixed(1)}% of scheduled`, PAL.red, AX.spark(f.map((r) => r.absent), PAL.red))}
		${kpi("Late arrivals", fmt(next.late), `early exits ${fmt(next.early_exit)}`, PAL.amber, AX.spark(f.map((r) => r.late), PAL.amber))}
		${kpi("Overtime hours", fmt(next.ot_hours), "expected that day", PAL.violet, AX.spark(f.map((r) => r.ot_hours), PAL.violet))}
		${kpi("Weather alerts", rainy + smoggy, `${rainy} rainy · ${smoggy} smoggy day${smoggy === 1 ? "" : "s"} (AQI forecast: ~5 days)`, PAL.blue, "")}</div>`;

	h += `<div class="ax-section">Outlook</div><div class="ax-grid2">
		<div class="ax-panel ax-wide"><div class="ax-panel-h"><h3>Employees present</h3><span>last 14 days actual · ${f.length} days forecast</span></div><div id="c-present"></div></div>
		<div class="ax-panel"><div class="ax-panel-h"><h3>Absent &amp; late</h3><span>people per day</span></div><div id="c-abs"></div></div>
		<div class="ax-panel"><div class="ax-panel-h"><h3>Scheduled vs off / holiday</h3><span>staffing</span></div><div id="c-staff"></div></div></div>`;

	h += `<div class="ax-section">Weather</div><div class="ax-grid3">
		<div class="ax-panel"><div class="ax-panel-h"><h3>Temperature</h3><span>°C</span></div><div id="c-temp"></div></div>
		<div class="ax-panel"><div class="ax-panel-h"><h3>Rain</h3><span>mm per day</span></div><div id="c-rain"></div></div>
		<div class="ax-panel"><div class="ax-panel-h"><h3>Air quality</h3><span>US AQI · grey = no forecast yet</span></div><div id="c-aqi"></div></div></div>`;

	h += `<div class="ax-section">What the model learned</div><div class="ax-grid2">
		<div class="ax-panel"><div class="ax-panel-h"><h3>Weather effect on attendance</h3><span>vs nearby same weekdays</span></div><div id="c-impact"></div>
			<p class="ax-mut" style="margin:10px 0 0;font-size:11.5px">Only the late-arrival effect of rain is statistically solid. Other bars are within day-to-day noise.</p></div>
		<div class="ax-panel"><div class="ax-panel-h"><h3>Model accuracy</h3><span>people per day, backtested</span></div><div id="c-acc"></div></div>
		<div class="ax-panel ax-wide"><div class="ax-panel-h"><h3>Insights</h3></div><div class="ax-insights">
			<div><b>${dayName(low.date)}</b><span>lowest expected attendance (${fmt(low.present)})</span></div>
			<div><b>${dayName(high.date)}</b><span>highest expected attendance (${fmt(high.present)})</span></div>
			<div><b>${rainy}</b><span>rainy day${rainy === 1 ? "" : "s"} (≥5 mm) in the forecast window</span></div>
			<div><b>±${fmt(mae)}</b><span>typical daily error for present headcount (${(100 * d.backtest.present.wape).toFixed(1)}% WAPE)</span></div></div></div></div>`;
	root.innerHTML = h;

	const hist = d.history.slice(-14), lab = (s) => dayName(s, { day: "numeric", month: "short" });
	const draw = () => {
		const labels = hist.map((r) => lab(r.date)).concat(f.map((r) => lab(r.date))), nh = hist.length, pad = (n) => new Array(n).fill(null);
		const off = (sch) => sch < 0.25 * d.headcount; // whole-company holiday: no meaningful headcount
		const hv = hist.map((r) => (off(r.scheduled) ? null : r.present)), fv = f.map((r) => (off(r.scheduled) ? null : r.present));
		const known = hv.concat(fv, f.map((r) => (off(r.scheduled) ? null : r.present_lo))).filter((v) => v != null);
		const lastActual = hv.length - 1 - [...hv].reverse().findIndex((v) => v != null);
		AX.line(root.querySelector("#c-present"), { labels, height: 280, split: nh, yMin: Math.max(0, Math.floor(Math.min(...known) / 100 - 1) * 100), series: [
			{ name: "Actual", color: PAL.blue, values: hv.concat(pad(f.length)) },
			{ name: "Forecast", color: PAL.green, dash: true, area: true, values: pad(nh).concat(fv).map((v, i) => (i === nh - 1 ? hv[lastActual] : v)) }],
			band: { lo: pad(nh).concat(f.map((r, i) => (fv[i] == null ? null : r.present_lo))), hi: pad(nh).concat(f.map((r, i) => (fv[i] == null ? null : r.present_hi))), color: PAL.green } });
		const L = f.map((r) => lab(r.date));
		AX.line(root.querySelector("#c-abs"), { labels: L, height: 230, yMin: 0, series: [{ name: "Absent", color: PAL.red, area: true, values: f.map((r) => (off(r.scheduled) ? null : r.absent)) }, { name: "Late", color: PAL.amber, values: f.map((r) => (off(r.scheduled) ? null : r.late)) }] });
		AX.bars(root.querySelector("#c-staff"), { labels: L, stacked: true, height: 230, series: [{ name: "Scheduled", color: PAL.blue, values: f.map((r) => r.scheduled) }, { name: "Off / holiday", color: "#cbd5e1", values: f.map((r) => r.holiday) }] });
		const W = f.map((r) => wx[r.date] || {});
		AX.line(root.querySelector("#c-temp"), { labels: L, height: 210, series: [{ name: "Max", color: PAL.amber, values: W.map((x) => x.tmax) }, { name: "Min", color: PAL.blue, values: W.map((x) => x.tmin) }], yFmt: (v) => v + "°" });
		AX.bars(root.querySelector("#c-rain"), { labels: L, height: 210, series: [{ name: "Rain mm", color: PAL.blue, values: W.map((x) => x.rain_mm || 0) }], yFmt: (v) => v + "" });
		AX.bars(root.querySelector("#c-aqi"), { labels: L, height: 210, series: [{ name: "AQI", color: PAL.green, values: W.map((x) => Math.round(x.aqi || 0)) }], colorFn: (i, v) => (W[i].aqi_estimated ? "#cbd5e1" : aqiBand(v)) });
		const wi = d.weather_impact, ev = Object.keys(wi.present);
		AX.bars(root.querySelector("#c-impact"), { labels: ev.map((e) => wi.present[e].label.replace(/\s*\(.*\)/, "")), height: 240, series: [
			{ name: "Present", color: PAL.green, values: ev.map((e) => wi.present[e].persons || 0) }, { name: "Late arrivals", color: PAL.amber, values: ev.map((e) => wi.late[e].persons || 0) }] });
		const keys = ["present", "absent", "late", "early_exit"], nm = { present: "Present", absent: "Absent", late: "Late", early_exit: "Early exit" };
		AX.bars(root.querySelector("#c-acc"), { labels: keys.map((k) => nm[k]), height: 240, series: [
			{ name: "This model", color: PAL.green, values: keys.map((k) => d.backtest[k].mae_persons) }, { name: "Same-weekday baseline", color: "#cbd5e1", values: keys.map((k) => d.backtest[k].naive_mae_persons) }] });
	};
	draw();
	root.querySelector("#rf").onclick = refresh;
	root.querySelector("#ex").onclick = () => window.open(`/api/method/attendance_ai.forecast.api.export_csv?scope=${encodeURIComponent(d.scope)}`);
	root.querySelector("#sc").onchange = (e) => ((scope = e.target.value), load());
	if (window.ResizeObserver) { let t; new ResizeObserver(() => { clearTimeout(t); t = setTimeout(draw, 120); }).observe(root); }
}

function kpi(l, v, sub, acc, extra) {
	return `<div class="ax-kpi" style="--acc:${acc}"><span class="ax-kpi-l">${l}</span><span class="ax-kpi-v">${v}</span><div class="ax-kpi-f"><span class="ax-kpi-s">${sub}</span>${extra || ""}</div></div>`;
}

function refresh() {
	frappe.call({ method: "attendance_ai.forecast.api.refresh_forecast", callback: (r) => frappe.show_alert({ message: r.message.message, indicator: r.message.queued ? "blue" : "orange" }) });
}
load();
