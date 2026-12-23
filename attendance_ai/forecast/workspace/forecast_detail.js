// Attendance Forecast details: daily table, other HR modules, notes. Needs viz.js (AX).
const root = root_element.querySelector("#ax-root");
const { fmt, esc } = AX;
let scope = "ALL";
const BADGE = { ok: "green", low: "amber", insufficient: "red" };

function load() {
	frappe.call({ method: "attendance_ai.forecast.api.get_forecast", args: { scope }, callback: (r) => render(r.message),
		error: () => (root.innerHTML = '<div class="ax-empty">Could not load the forecast.</div>') });
}

function render(d) {
	if (!d || !d.ready) { root.innerHTML = '<div class="ax-empty">No forecast generated yet.</div>'; return; }
	const wx = Object.fromEntries(d.weather.map((w) => [w.date, w])), today = new Date().toISOString().slice(0, 10);
	const dow = (s) => new Date(s + "T00:00:00").toLocaleDateString("en", { weekday: "short", day: "numeric", month: "short" });
	let h = `<div class="ax-section">Daily detail<select class="ax-select ax-select-dark" id="sc">${["ALL"].concat(d.departments).map((x) => `<option value="${esc(x)}" ${x === d.scope ? "selected" : ""}>${esc(x === "ALL" ? "Whole company" : x.replace(/ - ATS$/, ""))}</option>`).join("")}</select></div>
		<div class="ax-panel"><div class="ax-table-wrap"><table class="ax-table"><thead><tr><th>Date</th><th>Weather</th><th>Scheduled</th><th>Off</th><th>Present</th><th>Absent</th><th>Late</th><th>Early exit</th><th>Half day</th><th>On leave</th><th>OT hrs</th></tr></thead><tbody>`;
	d.forecast.forEach((r) => {
		const w = wx[r.date], rain = w && w.rain_mm >= 1, smog = w && w.aqi >= 200 && !w.aqi_estimated;
		h += `<tr class="${r.date === today ? "ax-today" : ""} ${r.scheduled < 0.25 * d.headcount ? "ax-offday" : ""}"><td><b>${dow(r.date)}</b></td>
			<td>${w ? `${Math.round(w.tmin)}–${Math.round(w.tmax)}°` : ""}${rain ? ` <span class="ax-chip ax-chip-blue">🌧 ${w.rain_mm}</span>` : ""}${smog ? ` <span class="ax-chip ax-chip-red">AQI ${Math.round(w.aqi)}</span>` : ""}</td>
			<td>${fmt(r.scheduled)}</td><td class="ax-mut">${fmt(r.holiday)}</td>
			<td><b>${fmt(r.present)}</b> <span class="ax-mut ax-sm">${fmt(r.present_lo)}–${fmt(r.present_hi)}</span></td>
			<td>${fmt(r.absent)}</td><td>${fmt(r.late)}</td><td>${fmt(r.early_exit)}</td><td>${fmt(r.half_day)}</td><td>${fmt(r.on_leave)}</td><td>${fmt(r.ot_hours)}</td></tr>`;
	});
	h += `</tbody></table></div></div><div class="ax-section">Other HR modules</div><div class="ax-panel"><div class="ax-table-wrap"><table class="ax-table"><thead><tr><th>Module</th><th>Confidence</th><th>Forecast</th><th>Notes</th></tr></thead><tbody>`;
	Object.values(d.modules).forEach((m) => {
		const fc = m.rows && m.rows.length ? `next 7 days: <b>${fmt(m.rows.slice(0, 7).reduce((a, r) => a + r.value, 0))}</b>` : "–";
		h += `<tr><td><b>${esc(m.label)}</b></td><td>${AX.chip(m.status, BADGE[m.status])}</td><td>${fc}</td><td class="ax-mut ax-sm ax-wrap">${esc(m.note)}</td></tr>`;
	});
	Object.values(d.monthly).forEach((m) => {
		const fc = m.rows ? m.rows.map((r) => `${r.month}: <b>${fmt(r.value)}</b>`).join("<br>") : "–";
		h += `<tr><td><b>${esc(m.label)}</b></td><td>${AX.chip(m.status, BADGE[m.status])}</td><td>${fc}</td><td class="ax-mut ax-sm ax-wrap">${esc(m.note)}</td></tr>`;
	});
	h += `</tbody></table></div></div><div class="ax-section">Notes</div><div class="ax-panel"><ul class="ax-notes">${d.notes.map((n) => `<li>${esc(n)}</li>`).join("")}</ul>
		<p class="ax-mut ax-sm" style="margin:8px 0 0">Generated ${esc(d.generated_at)} · ${d.training_days} training days · history through ${d.data_end}</p></div>`;
	root.innerHTML = h;
	root.querySelector("#sc").onchange = (e) => ((scope = e.target.value), load());
}
load();
