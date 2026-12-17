/* MODAURA Design System Interactive SVG Charts (Zero External Dependencies, Tooltip & Responsive) */
(function (global) {
	const esc = (v) =>
		String(v == null ? "" : v)
			.replace(/&/g, "&amp;")
			.replace(/</g, "&lt;")
			.replace(/>/g, "&gt;")
			.replace(/"/g, "&quot;");

	const fmtNum = (v) => new Intl.NumberFormat("vi-VN").format(Math.round(Number(v) || 0));
	const fmtVal = (v, unit) => `${fmtNum(v)}${unit ? " " + unit : ""}`;

	function shortAxisVal(v) {
		const n = Number(v) || 0;
		const a = Math.abs(n);
		if (a >= 1e9) return `${(n / 1e9).toFixed(1)}B`;
		if (a >= 1e6) return `${(n / 1e6).toFixed(1)}M`;
		if (a >= 1e3) return `${Math.round(n / 1e3)}K`;
		return String(Math.round(n));
	}

	function shortLabel(s) {
		const str = String(s || "");
		if (/^\d{4}-\d{2}-\d{2}$/.test(str)) {
			const p = str.split("-");
			return `${p[2]}/${p[1]}`;
		}
		return str.length > 14 ? str.slice(0, 13) + "…" : str;
	}

	function ensureTooltip() {
		let el = document.getElementById("modaura-chart-tooltip");
		if (!el) {
			el = document.createElement("div");
			el.id = "modaura-chart-tooltip";
			el.style.cssText =
				"position:fixed;z-index:9999;pointer-events:none;display:none;background:#1B2A4A;color:#FFFFFF;" +
				"padding:8px 12px;border-radius:10px;font-size:12px;line-height:1.45;box-shadow:0 8px 24px rgba(27,42,74,.28);max-width:280px;";
			document.body.appendChild(el);
		}
		return el;
	}

	function bindTooltips(rootEl) {
		const tip = ensureTooltip();
		rootEl.querySelectorAll("[data-chart-tip]").forEach((node) => {
			node.addEventListener("mouseenter", (e) => {
				tip.innerHTML = node.getAttribute("data-chart-tip") || "";
				tip.style.display = "block";
				moveTip(e);
			});
			node.addEventListener("mousemove", moveTip);
			node.addEventListener("mouseleave", () => {
				tip.style.display = "none";
			});
		});
		function moveTip(e) {
			const x = Math.min(window.innerWidth - tip.offsetWidth - 12, e.clientX + 14);
			const y = Math.min(window.innerHeight - tip.offsetHeight - 12, e.clientY + 14);
			tip.style.left = `${Math.max(8, x)}px`;
			tip.style.top = `${Math.max(8, y)}px`;
		}
	}

	function renderEmpty(el, msg) {
		el.innerHTML = `<div class="md-empty-state text-sm">${esc(
			msg || "Chưa có dữ liệu phát sinh trong bộ lọc hiện tại."
		)}</div>`;
	}

	function renderLegend(series) {
		return `<div class="flex flex-wrap items-center gap-3 text-xs font-bold text-[#5A657C] mb-2">
			${series
				.map(
					(s) =>
						`<span class="inline-flex items-center gap-1.5"><span class="w-3 h-3 rounded-sm inline-block" style="background:${esc(
							s.color
						)}"></span>${esc(s.name)}</span>`
				)
				.join("")}
		</div>`;
	}

	function renderStackedBarChart(target, cfg) {
		const el = typeof target === "string" ? document.getElementById(target) : target;
		if (!el) return;
		const labels = cfg.labels || [];
		const series = cfg.series || [];
		const unit = cfg.unit || "đ";
		if (!labels.length || !series.length) return renderEmpty(el, cfg.emptyText);

		const totals = labels.map((_, i) =>
			series.reduce((sum, s) => sum + Math.max(0, Number((s.values || [])[i] || 0)), 0)
		);
		const hasData = totals.some((v) => v > 0);
		if (!hasData) return renderEmpty(el, cfg.emptyText);

		const maxVal = Math.max(1, ...totals);
		const W = 680;
		const H = cfg.height || 220;
		const pad = { l: 54, r: 14, t: 12, b: 28 };
		const plotW = W - pad.l - pad.r;
		const plotH = H - pad.t - pad.b;
		const slotW = plotW / Math.max(1, labels.length);
		const barW = Math.max(6, Math.min(34, slotW * 0.62));
		const stepLabel = Math.max(1, Math.ceil(labels.length / 10));

		let grid = "";
		for (let g = 0; g <= 4; g++) {
			const y = pad.t + plotH - (plotH * g) / 4;
			const v = (maxVal * g) / 4;
			grid += `<line x1="${pad.l}" y1="${y}" x2="${W - pad.r}" y2="${y}" stroke="#E5DDD2" stroke-dasharray="3 3"/>`;
			grid += `<text x="${pad.l - 6}" y="${y + 4}" text-anchor="end" fill="#8A94A6" font-size="10">${esc(shortAxisVal(v))}</text>`;
		}

		let bars = "";
		labels.forEach((lbl, i) => {
			const x = pad.l + i * slotW + (slotW - barW) / 2;
			let curY = pad.t + plotH;
			const tipLines = [`<div style="font-weight:700;margin-bottom:4px">${esc(lbl)}</div>`];
			series.forEach((s) => {
				const val = Math.max(0, Number((s.values || [])[i] || 0));
				const bh = (val / maxVal) * plotH;
				if (bh > 0) {
					curY -= bh;
					bars += `<rect x="${x.toFixed(1)}" y="${curY.toFixed(1)}" width="${barW.toFixed(1)}" height="${bh.toFixed(1)}" fill="${esc(s.color)}" rx="2"/>`;
				}
				tipLines.push(
					`<div><span style="display:inline-block;width:8px;height:8px;border-radius:2px;background:${esc(
						s.color
					)};margin-right:6px"></span>${esc(s.name)}: <b>${esc(fmtVal(val, unit))}</b></div>`
				);
			});
			tipLines.push(`<div style="border-top:1px solid rgba(255,255,255,.2);margin-top:4px;padding-top:3px">Tổng: <b>${esc(fmtVal(totals[i], unit))}</b></div>`);
			bars += `<rect x="${(pad.l + i * slotW).toFixed(1)}" y="${pad.t}" width="${slotW.toFixed(1)}" height="${plotH}" fill="transparent" style="cursor:pointer" data-chart-tip="${esc(tipLines.join(""))}"/>`;
			if (i % stepLabel === 0 || i === labels.length - 1) {
				bars += `<text x="${(pad.l + i * slotW + slotW / 2).toFixed(1)}" y="${H - 8}" text-anchor="middle" fill="#5A657C" font-size="10">${esc(shortLabel(lbl))}</text>`;
			}
		});

		el.innerHTML = `${renderLegend(series)}<svg viewBox="0 0 ${W} ${H}" class="w-full h-auto overflow-visible">${grid}${bars}</svg>`;
		bindTooltips(el);
	}

	function renderComboBarLineChart(target, cfg) {
		const el = typeof target === "string" ? document.getElementById(target) : target;
		if (!el) return;
		const labels = cfg.labels || [];
		const barValues = (cfg.barValues || []).map((v) => Math.max(0, Number(v || 0)));
		const lineValues = (cfg.lineValues || []).map((v) => Math.max(0, Number(v || 0)));
		const barName = cfg.barName || "Doanh thu";
		const lineName = cfg.lineName || "Lợi nhuận gộp";
		const barColor = cfg.barColor || "#1B2A4A";
		const lineColor = cfg.lineColor || "#C86446";
		const unit = cfg.unit || "đ";
		if (!labels.length || (!barValues.some((v) => v > 0) && !lineValues.some((v) => v > 0))) {
			return renderEmpty(el, cfg.emptyText);
		}

		const maxVal = Math.max(1, ...barValues, ...lineValues);
		const W = 680;
		const H = cfg.height || 230;
		const pad = { l: 56, r: 16, t: 14, b: 30 };
		const plotW = W - pad.l - pad.r;
		const plotH = H - pad.t - pad.b;
		const slotW = plotW / Math.max(1, labels.length);
		const barW = Math.max(6, Math.min(30, slotW * 0.56));
		const stepLabel = Math.max(1, Math.ceil(labels.length / 10));

		let grid = "";
		for (let g = 0; g <= 4; g++) {
			const y = pad.t + plotH - (plotH * g) / 4;
			const v = (maxVal * g) / 4;
			grid += `<line x1="${pad.l}" y1="${y}" x2="${W - pad.r}" y2="${y}" stroke="#E5DDD2" stroke-dasharray="3 3"/>`;
			grid += `<text x="${pad.l - 6}" y="${y + 4}" text-anchor="end" fill="#8A94A6" font-size="10">${esc(shortAxisVal(v))}</text>`;
		}

		let bars = "";
		const pts = [];
		let dots = "";
		let hitAreas = "";
		labels.forEach((lbl, i) => {
			const cx = pad.l + i * slotW + slotW / 2;
			const bv = barValues[i] || 0;
			const lv = lineValues[i] || 0;
			const bh = (bv / maxVal) * plotH;
			const bx = cx - barW / 2;
			const by = pad.t + plotH - bh;
			if (bh > 0) {
				bars += `<rect x="${bx.toFixed(1)}" y="${by.toFixed(1)}" width="${barW.toFixed(1)}" height="${bh.toFixed(1)}" fill="${esc(barColor)}" opacity="0.88" rx="3"/>`;
			}
			const ly = pad.t + plotH - (lv / maxVal) * plotH;
			pts.push(`${cx.toFixed(1)},${ly.toFixed(1)}`);
			dots += `<circle cx="${cx.toFixed(1)}" cy="${ly.toFixed(1)}" r="3.5" fill="#FFFFFF" stroke="${esc(lineColor)}" stroke-width="2.2"/>`;

			const tip = `<div style="font-weight:700;margin-bottom:4px">${esc(lbl)}</div>` +
				`<div><span style="display:inline-block;width:8px;height:8px;border-radius:2px;background:${esc(barColor)};margin-right:6px"></span>${esc(barName)}: <b>${esc(fmtVal(bv, unit))}</b></div>` +
				`<div><span style="display:inline-block;width:8px;height:8px;border-radius:99px;background:${esc(lineColor)};margin-right:6px"></span>${esc(lineName)}: <b>${esc(fmtVal(lv, unit))}</b></div>`;
			hitAreas += `<rect x="${(pad.l + i * slotW).toFixed(1)}" y="${pad.t}" width="${slotW.toFixed(1)}" height="${plotH}" fill="transparent" style="cursor:pointer" data-chart-tip="${esc(tip)}"/>`;
			if (i % stepLabel === 0 || i === labels.length - 1) {
				bars += `<text x="${cx.toFixed(1)}" y="${H - 8}" text-anchor="middle" fill="#5A657C" font-size="10">${esc(shortLabel(lbl))}</text>`;
			}
		});

		const polyline = pts.length > 1
			? `<polyline fill="none" stroke="${esc(lineColor)}" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" points="${pts.join(" ")}"/>`
			: "";

		const legend = `<div class="flex flex-wrap items-center gap-4 text-xs font-bold text-[#5A657C] mb-2">
			<span class="inline-flex items-center gap-1.5"><span class="w-3 h-3 rounded-sm inline-block" style="background:${esc(barColor)}"></span>${esc(barName)}</span>
			<span class="inline-flex items-center gap-1.5"><span class="w-3 h-0.5 inline-block" style="background:${esc(lineColor)}"></span>${esc(lineName)}</span>
		</div>`;

		el.innerHTML = `${legend}<svg viewBox="0 0 ${W} ${H}" class="w-full h-auto overflow-visible">${grid}${bars}${polyline}${dots}${hitAreas}</svg>`;
		bindTooltips(el);
	}

	function renderGroupedBarChart(target, cfg) {
		const el = typeof target === "string" ? document.getElementById(target) : target;
		if (!el) return;
		const labels = cfg.labels || [];
		const series = cfg.series || [];
		const unit = cfg.unit || "đ";
		if (!labels.length || !series.length) return renderEmpty(el, cfg.emptyText);

		const allVals = series.flatMap((s) => (s.values || []).map((v) => Math.max(0, Number(v || 0))));
		if (!allVals.some((v) => v > 0)) return renderEmpty(el, cfg.emptyText);

		const maxVal = Math.max(1, ...allVals);
		const W = 680;
		const H = cfg.height || 225;
		const pad = { l: 56, r: 14, t: 14, b: 36 };
		const plotW = W - pad.l - pad.r;
		const plotH = H - pad.t - pad.b;
		const slotW = plotW / Math.max(1, labels.length);
		const groupW = Math.min(slotW * 0.78, series.length * 26);
		const subW = Math.max(5, groupW / Math.max(1, series.length) - 2);

		let grid = "";
		for (let g = 0; g <= 4; g++) {
			const y = pad.t + plotH - (plotH * g) / 4;
			const v = (maxVal * g) / 4;
			grid += `<line x1="${pad.l}" y1="${y}" x2="${W - pad.r}" y2="${y}" stroke="#E5DDD2" stroke-dasharray="3 3"/>`;
			grid += `<text x="${pad.l - 6}" y="${y + 4}" text-anchor="end" fill="#8A94A6" font-size="10">${esc(shortAxisVal(v))}</text>`;
		}

		let bars = "";
		labels.forEach((lbl, i) => {
			const startX = pad.l + i * slotW + (slotW - groupW) / 2;
			const tipLines = [`<div style="font-weight:700;margin-bottom:4px">${esc(lbl)}</div>`];
			series.forEach((s, si) => {
				const raw = Number((s.values || [])[i] || 0);
				const val = Math.max(0, raw);
				const bh = (val / maxVal) * plotH;
				const x = startX + si * (subW + 2);
				const y = pad.t + plotH - bh;
				if (bh > 0) {
					bars += `<rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${subW.toFixed(1)}" height="${bh.toFixed(1)}" fill="${esc(s.color)}" rx="3"/>`;
				}
				tipLines.push(
					`<div><span style="display:inline-block;width:8px;height:8px;border-radius:2px;background:${esc(
						s.color
					)};margin-right:6px"></span>${esc(s.name)}: <b>${esc(fmtVal(raw, unit))}</b></div>`
				);
			});
			bars += `<rect x="${(pad.l + i * slotW).toFixed(1)}" y="${pad.t}" width="${slotW.toFixed(1)}" height="${plotH}" fill="transparent" style="cursor:pointer" data-chart-tip="${esc(tipLines.join(""))}"/>`;
			const stepLabel = labels.length > 10 ? Math.ceil(labels.length / 8) : 1;
			if (i % stepLabel === 0 || i === labels.length - 1) {
				bars += `<text x="${(pad.l + i * slotW + slotW / 2).toFixed(1)}" y="${H - 12}" text-anchor="middle" fill="#5A657C" font-size="10.5">${esc(shortLabel(lbl))}</text>`;
			}
		});

		el.innerHTML = `${renderLegend(series)}<svg viewBox="0 0 ${W} ${H}" class="w-full h-auto overflow-visible">${grid}${bars}</svg>`;
		bindTooltips(el);
	}

	function renderHorizontalBarChart(target, cfg) {
		const el = typeof target === "string" ? document.getElementById(target) : target;
		if (!el) return;
		const rows = cfg.rows || [];
		const unit = cfg.unit || "đ";
		if (!rows.length || !rows.some((r) => Number(r.value || 0) > 0)) {
			return renderEmpty(el, cfg.emptyText);
		}
		const maxVal = Math.max(1, ...rows.map((r) => Math.max(0, Number(r.value || 0))));
		const color = cfg.color || "#1B2A4A";

		el.innerHTML = `<div class="space-y-2.5">${rows
			.map((r) => {
				const v = Math.max(0, Number(r.value || 0));
				const pct = Math.max(3, Math.round((v / maxVal) * 100));
				const tip = `<div style="font-weight:700">${esc(r.label)}</div>${r.sub ? `<div style="color:#E5DDD2;font-size:11px">${esc(r.sub)}</div>` : ""}<div>Giá trị: <b>${esc(fmtVal(v, unit))}</b></div>`;
				return `<div class="group cursor-pointer" data-chart-tip="${esc(tip)}">
					<div class="flex items-center justify-between text-xs mb-1 gap-2">
						<span class="font-bold text-[#1B2A4A] truncate">${esc(r.label)}</span>
						<span class="font-extrabold text-[#1B2A4A] md-num shrink-0">${esc(fmtVal(v, unit))}</span>
					</div>
					${r.sub ? `<div class="text-[11px] text-[#5A657C] mb-1 truncate">${esc(r.sub)}</div>` : ""}
					<div class="w-full h-2.5 bg-[#F2ECE3] rounded-full overflow-hidden">
						<div class="h-full rounded-full transition-all" style="width:${pct}%;background:${esc(r.color || color)}"></div>
					</div>
				</div>`;
			})
			.join("")}</div>`;
		bindTooltips(el);
	}

	function renderDonutChart(target, cfg) {
		const el = typeof target === "string" ? document.getElementById(target) : target;
		if (!el) return;
		const segs = (cfg.segments || []).filter((s) => Number(s.value || 0) > 0);
		const unit = cfg.unit || "đ";
		const total = segs.reduce((sum, s) => sum + Number(s.value || 0), 0);
		if (!segs.length || total <= 0) return renderEmpty(el, cfg.emptyText);

		const R = 54;
		const C = 2 * Math.PI * R;
		let offset = 0;
		const circles = segs
			.map((s) => {
				const v = Number(s.value || 0);
				const frac = v / total;
				const len = frac * C;
				const pct = (frac * 100).toFixed(1);
				const tip = `<b>${esc(s.label)}</b><br>${esc(fmtVal(v, unit))} (${pct}%)`;
				const circle = `<circle cx="75" cy="75" r="${R}" fill="transparent" stroke="${esc(
					s.color
				)}" stroke-width="22" stroke-dasharray="${len.toFixed(2)} ${(C - len).toFixed(2)}" stroke-dashoffset="${(-offset).toFixed(2)}" transform="rotate(-90 75 75)" style="cursor:pointer" data-chart-tip="${esc(tip)}"/>`;
				offset += len;
				return circle;
			})
			.join("");

		const legend = segs
			.map((s) => {
				const v = Number(s.value || 0);
				const pct = ((v / total) * 100).toFixed(1);
				return `<div class="flex items-center justify-between gap-3 text-sm">
					<span class="inline-flex items-center gap-2 font-semibold text-[#1B2A4A]"><span class="w-3 h-3 rounded-sm" style="background:${esc(
						s.color
					)}"></span>${esc(s.label)}</span>
					<span class="font-bold md-num text-[#1B2A4A]">${esc(fmtVal(v, unit))} <span class="text-xs text-[#5A657C]">(${pct}%)</span></span>
				</div>`;
			})
			.join("");

		el.innerHTML = `<div class="flex flex-col sm:flex-row items-center gap-5">
			<svg viewBox="0 0 150 150" class="w-36 h-36 shrink-0">${circles}
				<text x="75" y="72" text-anchor="middle" fill="#5A657C" font-size="10" font-weight="700">${esc(cfg.centerLabel || "Tổng")}</text>
				<text x="75" y="88" text-anchor="middle" fill="#1B2A4A" font-size="12" font-weight="800">${esc(shortAxisVal(total))}</text>
			</svg>
			<div class="flex-1 w-full space-y-2.5">${legend}</div>
		</div>`;
		bindTooltips(el);
	}

	global.ModauraCharts = {
		renderStackedBarChart,
		renderComboBarLineChart,
		renderGroupedBarChart,
		renderHorizontalBarChart,
		renderDonutChart,
	};
})(window);
