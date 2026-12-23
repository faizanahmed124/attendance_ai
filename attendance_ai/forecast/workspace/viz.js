// Small SVG/HTML chart toolkit shared by the Attendance AI dashboard blocks (no dependencies).
const AX = (() => {
	const fmt = (n, d = 0) => (n == null || isNaN(n) ? "–" : Number(n).toLocaleString(undefined, { maximumFractionDigits: d }));
	const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
	const PAL = { green: "#12b76a", amber: "#f79009", red: "#f04438", blue: "#4f7cff", violet: "#8b5cf6", teal: "#0ea5a4", slate: "#64748b" };
	let uid = 0;

	function niceTicks(min, max, n = 4) {
		if (min === max) { max = min + 1; }
		const span = max - min, step0 = span / n, mag = Math.pow(10, Math.floor(Math.log10(step0)));
		const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= step0) || 10 * mag;
		const lo = Math.floor(min / step) * step, hi = Math.ceil(max / step) * step, ticks = [];
		for (let v = lo; v <= hi + step / 2; v += step) ticks.push(+v.toFixed(6));
		return { lo, hi, ticks };
	}

	function tooltip(host) {
		let t = host.querySelector(".ax-tip");
		if (!t) { t = document.createElement("div"); t.className = "ax-tip"; host.appendChild(t); }
		return {
			show(html, x, y) {
				t.innerHTML = html; t.style.display = "block";
				const w = t.offsetWidth, hostW = host.clientWidth;
				t.style.left = Math.max(4, Math.min(hostW - w - 4, x - w / 2)) + "px"; t.style.top = Math.max(0, y - t.offsetHeight - 10) + "px";
			},
			hide() { t.style.display = "none"; },
		};
	}

	/** Line/area chart with hover crosshair. o: {labels, series:[{name,color,values,area,dash}], band:{lo,hi,color}, split, height, yFmt, yMin} */
	function line(host, o) {
		host.innerHTML = ""; host.classList.add("ax-chart");
		const W = Math.max(320, host.clientWidth || 640), H = o.height || 240, m = { t: 12, r: 14, b: 26, l: 44 };
		const n = o.labels.length, id = "g" + ++uid;
		if (!n) { host.innerHTML = '<div class="ax-empty">No data yet</div>'; return; }
		const all = [].concat(...o.series.map((s) => s.values.filter((v) => v != null)), o.band ? o.band.lo.concat(o.band.hi) : []);
		const { lo, hi, ticks } = niceTicks(o.yMin != null ? o.yMin : Math.min(...all) - (Math.max(...all) - Math.min(...all)) * 0.15, Math.max(...all) + (Math.max(...all) - Math.min(...all)) * 0.1 || 1, 4);
		const X = (i) => m.l + (n === 1 ? (W - m.l - m.r) / 2 : (i * (W - m.l - m.r)) / (n - 1));
		const Y = (v) => m.t + (1 - (v - lo) / (hi - lo)) * (H - m.t - m.b);
		const yf = o.yFmt || ((v) => fmt(v));
		let s = `<svg viewBox="0 0 ${W} ${H}" width="100%" height="${H}" role="img"><defs>`;
		o.series.forEach((sr, i) => (s += `<linearGradient id="${id}a${i}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${sr.color}" stop-opacity=".28"/><stop offset="1" stop-color="${sr.color}" stop-opacity="0"/></linearGradient>`));
		s += "</defs>";
		ticks.forEach((t) => (s += `<line class="ax-grid" x1="${m.l}" x2="${W - m.r}" y1="${Y(t)}" y2="${Y(t)}"/><text class="ax-tick" x="${m.l - 8}" y="${Y(t) + 4}" text-anchor="end">${esc(yf(t))}</text>`));
		const every = Math.ceil(n / Math.max(2, Math.floor((W - m.l - m.r) / 64)));
		o.labels.forEach((l, i) => { if (i % every === 0 || (i === n - 1 && (n - 1) % every >= every * 0.6)) s += `<text class="ax-tick" x="${X(i)}" y="${H - 6}" text-anchor="${i === 0 ? "start" : i === n - 1 ? "end" : "middle"}">${esc(l)}</text>`; });
		if (o.split != null && o.split > 0 && o.split < n) {
			s += `<rect x="${X(o.split)}" y="${m.t}" width="${W - m.r - X(o.split)}" height="${H - m.t - m.b}" class="ax-future"/><text class="ax-tick" x="${X(o.split) + 6}" y="${m.t + 11}">forecast</text>`;
		}
		if (o.band) {
			let run = [];
			const flush = () => { if (run.length > 1) s += `<path d="M${run.map((i) => `${X(i)},${Y(o.band.hi[i])}`).join(" L")} L${run.slice().reverse().map((i) => `${X(i)},${Y(o.band.lo[i])}`).join(" L")}Z" fill="${o.band.color}" opacity=".16"/>`; run = []; };
			o.labels.forEach((_, i) => (o.band.lo[i] == null ? flush() : run.push(i)));
			flush();
		}
		o.series.forEach((sr, i) => {
			const segs = []; let cur = [];
			sr.values.forEach((v, j) => { if (v == null) { if (cur.length) segs.push(cur); cur = []; } else cur.push([X(j), Y(v)]); });
			if (cur.length) segs.push(cur);
			segs.forEach((pts) => {
				const d = pts.length === 1 ? "" : "M" + pts.map((p, k) => (k ? "L" : "") + p[0].toFixed(1) + "," + p[1].toFixed(1)).join(" ");
				if (sr.area && pts.length > 1) s += `<path d="${d} L${pts[pts.length - 1][0]},${Y(lo)} L${pts[0][0]},${Y(lo)}Z" fill="url(#${id}a${i})"/>`;
				if (pts.length > 1) s += `<path d="${d}" fill="none" stroke="${sr.color}" stroke-width="2.4" stroke-linejoin="round" stroke-linecap="round" ${sr.dash ? 'stroke-dasharray="7 6"' : ""}/>`;
				else s += `<circle cx="${pts[0][0]}" cy="${pts[0][1]}" r="4" fill="${sr.color}"/>`;
			});
		});
		s += `<line class="ax-cross" id="${id}x" y1="${m.t}" y2="${H - m.b}" style="display:none"/>`;
		o.series.forEach((sr, i) => (s += `<circle id="${id}d${i}" r="4.5" fill="var(--card-bg,#fff)" stroke="${sr.color}" stroke-width="2.2" style="display:none"/>`));
		s += `<rect id="${id}r" x="${m.l}" y="${m.t}" width="${W - m.l - m.r}" height="${H - m.t - m.b}" fill="transparent"/></svg>`;
		host.insertAdjacentHTML("afterbegin", s);
		const tip = tooltip(host), svg = host.querySelector("svg"), cross = host.querySelector("#" + id + "x");
		host.querySelector("#" + id + "r").addEventListener("mousemove", (e) => {
			const r = svg.getBoundingClientRect(), px = ((e.clientX - r.left) / r.width) * W;
			const i = Math.max(0, Math.min(n - 1, Math.round(((px - m.l) / (W - m.l - m.r)) * (n - 1))));
			cross.setAttribute("x1", X(i)); cross.setAttribute("x2", X(i)); cross.style.display = "";
			let rows = "";
			o.series.forEach((sr, k) => {
				const dot = host.querySelector("#" + id + "d" + k), v = sr.values[i];
				if (v == null) { dot.style.display = "none"; return; }
				dot.setAttribute("cx", X(i)); dot.setAttribute("cy", Y(v)); dot.style.display = "";
				rows += `<div class="ax-tip-row"><i style="background:${sr.color}"></i>${esc(sr.name)}<b>${esc((o.tipFmt || yf)(v))}</b></div>`;
			});
			if (o.band && o.band.lo[i] != null) rows += `<div class="ax-tip-row ax-mut">90% range<b>${fmt(o.band.lo[i])}–${fmt(o.band.hi[i])}</b></div>`;
			tip.show(`<div class="ax-tip-h">${esc(o.labels[i])}</div>${rows}`, (X(i) / W) * r.width, 8);
		});
		host.querySelector("#" + id + "r").addEventListener("mouseleave", () => { tip.hide(); cross.style.display = "none"; o.series.forEach((_, k) => (host.querySelector("#" + id + "d" + k).style.display = "none")); });
		legend(host, o.series.map((s2) => ({ label: s2.name, color: s2.color })).concat(o.band ? [{ label: "90% range", color: o.band.color }] : []));
	}

	/** Bar chart (grouped or stacked, supports negative values). o: {labels, series:[{name,color,values}], stacked, height, colorFn(i,v,s), yFmt} */
	function bars(host, o) {
		host.innerHTML = ""; host.classList.add("ax-chart");
		const W = Math.max(320, host.clientWidth || 640), H = o.height || 240, m = { t: 12, r: 10, b: 38, l: 44 };
		const n = o.labels.length;
		if (!n) { host.innerHTML = '<div class="ax-empty">No data yet</div>'; return; }
		const sums = o.labels.map((_, i) => (o.stacked ? o.series.reduce((a, s) => a + (s.values[i] || 0), 0) : null));
		const vals = o.stacked ? sums : [].concat(...o.series.map((s) => s.values.map((v) => v || 0)));
		const { lo, hi, ticks } = niceTicks(Math.min(0, ...vals), Math.max(0, ...vals) * 1.05 || 1, 4);
		const Y = (v) => m.t + (1 - (v - lo) / (hi - lo)) * (H - m.t - m.b);
		const slot = (W - m.l - m.r) / n, k = o.stacked ? 1 : o.series.length;
		const bw = Math.min(46, (slot * 0.62) / k), yf = o.yFmt || ((v) => fmt(v));
		let s = `<svg viewBox="0 0 ${W} ${H}" width="100%" height="${H}">`;
		ticks.forEach((t) => (s += `<line class="ax-grid" x1="${m.l}" x2="${W - m.r}" y1="${Y(t)}" y2="${Y(t)}"/><text class="ax-tick" x="${m.l - 8}" y="${Y(t) + 4}" text-anchor="end">${esc(yf(t))}</text>`));
		if (lo < 0) s += `<line x1="${m.l}" x2="${W - m.r}" y1="${Y(0)}" y2="${Y(0)}" class="ax-zero"/>`;
		const every = Math.ceil(n / Math.max(2, Math.floor((W - m.l - m.r) / 54)));
		o.labels.forEach((l, i) => {
			const cx = m.l + slot * (i + 0.5);
			if (i % every === 0 || n < 9) { const txt = String(l); s += `<text class="ax-tick" x="${cx}" y="${H - 18}" text-anchor="middle">${esc(txt.length > 13 ? txt.slice(0, 12) + "…" : txt)}</text>`; }
			let acc = 0;
			o.series.forEach((sr, j) => {
				const v = sr.values[i] || 0, color = o.colorFn ? o.colorFn(i, v, sr) : sr.color;
				const x = o.stacked ? cx - bw / 2 : cx - (k * bw) / 2 + j * bw + (j ? 2 : 0) * 0, y0 = o.stacked ? Y(acc) : Y(0), y1 = o.stacked ? Y(acc + v) : Y(v);
				const top = Math.min(y0, y1), h = Math.abs(y0 - y1);
				if (h > 0) s += `<rect class="ax-bar" x="${x}" y="${top}" width="${Math.max(2, bw - (o.stacked ? 0 : 3))}" height="${h}" rx="${Math.min(5, bw / 3)}" fill="${color}" style="animation-delay:${i * 18}ms"/>`;
				if (o.stacked) acc += v;
			});
			s += `<rect class="ax-hit" data-i="${i}" x="${cx - slot / 2}" y="${m.t}" width="${slot}" height="${H - m.t - m.b}" fill="transparent"/>`;
		});
		host.insertAdjacentHTML("afterbegin", s + "</svg>");
		const tip = tooltip(host), svg = host.querySelector("svg");
		host.querySelectorAll(".ax-hit").forEach((r) => {
			r.addEventListener("mousemove", () => {
				const i = +r.dataset.i, bb = svg.getBoundingClientRect();
				const rows = o.series.map((sr) => `<div class="ax-tip-row"><i style="background:${sr.color}"></i>${esc(sr.name)}<b>${esc((o.tipFmt || yf)(sr.values[i] || 0))}</b></div>`).join("");
				tip.show(`<div class="ax-tip-h">${esc(o.labels[i])}</div>${rows}`, ((m.l + slot * (i + 0.5)) / W) * bb.width, 8);
			});
			r.addEventListener("mouseleave", () => tip.hide());
		});
		if (o.series.length > 1 || o.legend) legend(host, o.series.map((s2) => ({ label: s2.name, color: s2.color })));
	}

	function legend(host, items) {
		let l = host.querySelector(".ax-legend");
		if (l) l.remove();
		if (!items.length) return;
		host.insertAdjacentHTML("beforeend", `<div class="ax-legend">${items.map((i) => `<span><i style="background:${i.color}"></i>${esc(i.label)}</span>`).join("")}</div>`);
	}

	/** Ranked horizontal bars (HTML). items: [{label, value, color?, sub?}] */
	function ranked(host, items, o = {}) {
		host.classList.add("ax-ranked");
		if (!items.length) { host.innerHTML = '<div class="ax-empty">Nothing to show</div>'; return; }
		const max = Math.max(...items.map((i) => i.value)), total = items.reduce((a, i) => a + i.value, 0);
		host.innerHTML = items.map((it, i) => `<div class="ax-rank" ${it.onclick ? 'role="button"' : ""} data-i="${i}">
			<div class="ax-rank-top"><span class="ax-rank-l" title="${esc(it.label)}">${esc(it.label)}</span><span class="ax-rank-v">${fmt(it.value)}<em>${total ? Math.round((it.value / total) * 100) + "%" : ""}</em></div>
			<div class="ax-track"><div class="ax-fill" style="width:${Math.max(3, (it.value / max) * 100)}%;background:${it.color || o.color || PAL.blue};animation-delay:${i * 40}ms"></div></div></div>`).join("");
		host.querySelectorAll(".ax-rank[role=button]").forEach((el) => (el.onclick = () => items[+el.dataset.i].onclick()));
	}

	/** Donut with centre label. items: [{label, value, color}] */
	function donut(host, items, centre = {}) {
		host.classList.add("ax-donut");
		const total = items.reduce((a, i) => a + i.value, 0);
		if (!total) { host.innerHTML = '<div class="ax-empty">Nothing to show</div>'; return; }
		const R = 52, C = 2 * Math.PI * R; let off = 0, arcs = "";
		items.forEach((it) => {
			const len = (it.value / total) * C;
			arcs += `<circle r="${R}" cx="70" cy="70" fill="none" stroke="${it.color}" stroke-width="16" stroke-dasharray="${Math.max(0, len - 2.5)} ${C}" stroke-dashoffset="${-off}" transform="rotate(-90 70 70)" stroke-linecap="butt"/>`;
			off += len;
		});
		host.innerHTML = `<svg viewBox="0 0 140 140" width="140" height="140"><circle r="${R}" cx="70" cy="70" fill="none" class="ax-donut-bg" stroke-width="16"/>${arcs}
			<text x="70" y="68" text-anchor="middle" class="ax-donut-n">${esc(centre.value ?? fmt(total))}</text><text x="70" y="86" text-anchor="middle" class="ax-donut-s">${esc(centre.label || "total")}</text></svg>
			<div class="ax-dl">${items.map((i) => `<div><i style="background:${i.color}"></i>${esc(i.label)}<b>${fmt(i.value)}</b><em>${Math.round((i.value / total) * 100)}%</em></div>`).join("")}</div>`;
	}

	function spark(values, color = PAL.blue, w = 96, h = 30) {
		const v = values.filter((x) => x != null);
		if (v.length < 2) return `<svg width="${w}" height="${h}"></svg>`;
		const lo = Math.min(...v), hi = Math.max(...v), X = (i) => (i * (w - 4)) / (v.length - 1) + 2, Y = (x) => h - 4 - ((x - lo) / (hi - lo || 1)) * (h - 8);
		const d = "M" + v.map((x, i) => `${X(i).toFixed(1)},${Y(x).toFixed(1)}`).join(" L"), id = "s" + ++uid;
		return `<svg width="${w}" height="${h}" class="ax-spark"><defs><linearGradient id="${id}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${color}" stop-opacity=".3"/><stop offset="1" stop-color="${color}" stop-opacity="0"/></linearGradient></defs>
			<path d="${d} L${X(v.length - 1)},${h} L${X(0)},${h}Z" fill="url(#${id})"/><path d="${d}" fill="none" stroke="${color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
			<circle cx="${X(v.length - 1)}" cy="${Y(v[v.length - 1])}" r="2.8" fill="${color}"/></svg>`;
	}

	const chip = (text, kind) => `<span class="ax-chip ax-chip-${kind}">${esc(text)}</span>`;
	const sev = (s) => chip(s, { High: "red", Medium: "amber", Low: "slate" }[s] || "slate");
	return { fmt, esc, PAL, line, bars, ranked, donut, spark, chip, sev, legend };
})();
