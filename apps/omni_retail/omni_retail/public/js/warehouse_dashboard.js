/* Dashboard Quản lý kho (/warehouse-hub #overview) */
frappe.ready(function () {
	const $panel = $("#panel-overview");
	if (!$panel.length) return;

	const esc = (v) => frappe.utils.escape_html(v == null ? "" : String(v));
	const num = (v) => new Intl.NumberFormat("vi-VN").format(Math.round(Number(v) || 0));
	const money = (v) => `${num(v)} đ`;

	const st = {
		preset: "last_30",
		fromDate: "",
		toDate: "",
		warehouse: "",
		itemCode: "",
		search: "",
		alertFilter: "all",
		page: 1,
		pageSize: 12,
		data: null,
	};

	function renderShellLoading() {
		if (!st.data) {
			$panel.html('<div class="cs-card p-8 text-center text-[#5A657C] font-semibold">Đang tải dữ liệu Dashboard Kho...</div>');
		}
	}

	function renderError(err) {
		const msg = (err && err.message) || "Không tải được dữ liệu kho. Vui lòng thử lại.";
		$panel.html(`
			<div class="cs-card p-6 border-l-4 border-l-[#C24141] flex flex-wrap items-center justify-between gap-3">
				<div><div class="font-extrabold text-[#C24141]">Lỗi tải Dashboard Kho</div><div class="text-sm text-[#5A657C]">${esc(msg)}</div></div>
				<button type="button" id="whd-retry-btn" class="cs-btn cs-btn-sm cs-btn-primary">Thử lại</button>
			</div>
		`);
	}

	async function loadDashboard() {
		renderShellLoading();
		try {
			const r = await frappe.call({
				method: "omni_retail.role_dashboards.get_warehouse_dashboard",
				args: {
					preset: st.preset,
					from_date: st.preset === "custom" ? st.fromDate : undefined,
					to_date: st.preset === "custom" ? st.toDate : undefined,
					warehouse: st.warehouse || undefined,
					item_code: st.itemCode || undefined,
					search: st.search,
					alert_filter: st.alertFilter,
					page: st.page,
					page_size: st.pageSize,
				},
			});
			st.data = r.message || {};
			renderDashboard();
		} catch (e) {
			renderError(e);
		}
	}

	function renderDashboard() {
		const d = st.data || {};
		const k = d.kpis || {};
		const period = d.period || {};
		const whs = d.warehouses || [];
		const itemsFilter = d.items_filter || [];
		const byWh = d.by_warehouse || [];
		const trend = d.in_out_trend || { labels: [], qty_in: [], qty_out: [], ending_qty: [] };
		const alerts = d.alerts_table || { items: [], total: 0, page: 1, total_pages: 1 };
		const pos = d.purchase_orders || [];
		const trfs = d.transfer_requests || [];
		const audits = d.audit_variances || [];

		const maxIO = Math.max(1, ...(trend.qty_in || []), ...(trend.qty_out || []));
		const chartHtml = (trend.labels || []).length
			? `<div class="flex items-end gap-1.5 h-48 pt-3 overflow-x-auto pb-1">
				${trend.labels.map((iso, i) => {
					const qin = Number(trend.qty_in[i] || 0);
					const qout = Number(trend.qty_out[i] || 0);
					const endQ = Number(trend.ending_qty[i] || 0);
					const hIn = Math.max(qin > 0 ? 8 : 2, Math.round((qin / maxIO) * 100));
					const hOut = Math.max(qout > 0 ? 8 : 2, Math.round((qout / maxIO) * 100));
					const parts = String(iso).split("-");
					const lbl = parts.length === 3 ? `${parts[2]}/${parts[1]}` : iso;
					return `<div class="flex-1 min-w-[28px] flex flex-col items-center gap-1" title="${esc(iso)}: Nhập +${qin} | Xuất -${qout} | Tồn cuối ${endQ}">
						<div class="w-full h-36 flex items-end justify-center gap-0.5 bg-[#FAF7F2] rounded-t px-0.5">
							<div class="w-2.5 bg-[#2E7D5B] rounded-t" style="height:${hIn}%"></div>
							<div class="w-2.5 bg-[#C86446] rounded-t" style="height:${hOut}%"></div>
						</div>
						<div class="text-[11px] font-semibold text-[#5A657C] cs-num">${esc(lbl)}</div>
					</div>`;
				}).join("")}
			</div>`
			: '<div class="py-8 text-center text-[#5A657C]">Chưa có phát sinh nhập xuất trong kỳ.</div>';

		$panel.html(`
			<!-- BỘ LỌC KHO -->
			<div class="md-filter-bar">
				<div class="flex flex-wrap items-center gap-2">
					<span class="text-sm font-bold text-[#5A657C]">Thời gian:</span>
					${["today:Hôm nay", "last_7:7 ngày", "month:Tháng này", "last_30:30 ngày"].map((p) => {
						const [code, lbl] = p.split(":");
						return `<button type="button" data-whd-preset="${code}" class="whd-preset cs-btn cs-btn-sm ${st.preset === code ? "cs-btn-primary" : "cs-btn-outline"}">${lbl}</button>`;
					}).join("")}
					<div class="flex flex-wrap items-center gap-1.5">
						<input id="whd-from" type="date" value="${esc(st.fromDate || period.from_date || "")}" class="md-input">
						<span class="text-[#5A657C]">→</span>
						<input id="whd-to" type="date" value="${esc(st.toDate || period.to_date || "")}" class="md-input">
						<button type="button" id="whd-custom-go" class="cs-btn cs-btn-sm cs-btn-outline">Áp dụng</button>
					</div>
				</div>
				<div class="flex flex-wrap items-center gap-2">
					<select id="whd-wh-sel" class="md-select font-semibold">
						<option value="">Tất cả kho &amp; chi nhánh</option>
						${whs.map((w) => `<option value="${esc(w.value)}" ${st.warehouse === w.value ? "selected" : ""}>${esc(w.label)}</option>`).join("")}
					</select>
					<select id="whd-item-sel" class="md-select max-w-[220px]">
						<option value="">Tất cả sản phẩm</option>
						${itemsFilter.map((it) => `<option value="${esc(it.name)}" ${st.itemCode === it.name ? "selected" : ""}>${esc(it.item_name)} (${esc(it.name)})</option>`).join("")}
					</select>
				</div>
			</div>

			<!-- 3 THẺ KPI KHO -->
			<div class="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-4">
				<div class="md-kpi-card border-l-4 border-l-[#1B2A4A]">
					<div class="md-kpi-label">Tổng tồn kho &amp; Giá trị</div>
					<div class="md-kpi-value">${num(k.total_qty)} SP</div>
					<div class="md-kpi-meta">Giá trị vốn: <b class="text-[#1B2A4A]">${money(k.total_value)}</b></div>
				</div>
				<div class="md-kpi-card border-l-4 border-l-[#2E7D5B]">
					<div class="md-kpi-label">Phiếu nhập / xuất / chuyển (kỳ)</div>
					<div class="md-kpi-value text-[#2E7D5B]">${k.receipt_count || 0} nhập · ${k.issue_count || 0} xuất</div>
					<div class="md-kpi-meta">Phiếu điều chuyển kho: <b>${k.transfer_count || 0}</b> phiếu</div>
				</div>
				<div class="md-kpi-card border-l-4 border-l-[#C86446]">
					<div class="md-kpi-label">Cảnh báo &amp; Việc cần xử lý</div>
					<div class="md-kpi-value text-[#C86446]">${(k.low_stock_count || 0) + (k.out_of_stock_count || 0)} sắp/hết hàng</div>
					<div class="md-kpi-meta flex flex-wrap gap-x-2 gap-y-1">
						<span>Tồn lâu (&ge;30d): <b>${k.slow_moving_count || 0}</b></span>
						<span>·</span>
						<button type="button" class="whd-jump font-bold text-[#1B2A4A] underline" data-step="step-1">Cần nhập: ${k.reorder_needed_count || 0}</button>
						<span>·</span>
						<button type="button" class="whd-jump font-bold text-[#1B2A4A] underline" data-step="step-3">YC chi nhánh: ${k.pending_mr_count || 0}</button>
						<span>·</span>
						<button type="button" class="whd-jump font-bold text-[#C86446] underline" data-step="step-4">Hàng hoàn: ${k.pending_returns_count || 0}</button>
					</div>
				</div>
			</div>

			<!-- BIỂU ĐỒ NHẬP-XUẤT-TỒN & TỒN THEO KHO -->
			<div class="grid grid-cols-1 lg:grid-cols-12 gap-5">
				<div class="lg:col-span-7 cs-card p-5 space-y-2">
					<div class="flex flex-wrap items-center justify-between gap-2">
						<div><h3 class="text-lg font-extrabold m-0">Biểu đồ Nhập – Xuất – Tồn</h3><p class="text-xs text-[#5A657C] m-0">Sản lượng nhập kho và xuất bán/chuyển mỗi ngày</p></div>
						<div class="flex gap-3 text-xs font-bold"><span class="flex items-center gap-1"><span class="w-3 h-3 rounded bg-[#2E7D5B]"></span>Nhập kho</span><span class="flex items-center gap-1"><span class="w-3 h-3 rounded bg-[#C86446]"></span>Xuất kho</span></div>
					</div>
					${chartHtml}
				</div>
				<div class="lg:col-span-5 cs-card p-5 space-y-3">
					<h3 class="text-lg font-extrabold m-0">Tồn kho theo từng kho &amp; chi nhánh</h3>
					<div class="overflow-x-auto">
						<table class="w-full text-sm">
							<thead><tr class="border-b border-[#E5DDD2] text-left text-[#5A657C]"><th class="py-2">Kho / Chi nhánh</th><th class="py-2 text-right">Tổng SL</th><th class="py-2 text-right">Giá trị</th><th class="py-2 text-right">Cảnh báo</th></tr></thead>
							<tbody>
								${byWh.map((w) => `<tr class="border-b border-[#E5DDD2]">
									<td class="py-2 font-bold">${esc(w.label)}<div class="text-xs font-normal text-[#5A657C]">${w.sku_count} SKU</div></td>
									<td class="py-2 text-right font-extrabold cs-num">${num(w.total_qty)}</td>
									<td class="py-2 text-right cs-num">${money(w.stock_value)}</td>
									<td class="py-2 text-right text-xs font-bold ${w.out_count + w.low_count > 0 ? "text-[#C24141]" : "text-[#2E7D5B]"}">${w.out_count} hết / ${w.low_count} thấp</td>
								</tr>`).join("")}
							</tbody>
						</table>
					</div>
				</div>
			</div>

			<!-- BẢNG CẢNH BÁO TỒN KHO (TÌM KIẾM, LỌC, PHÂN TRANG) -->
			<div class="cs-card p-5 space-y-3">
				<div class="flex flex-wrap items-center justify-between gap-3">
					<h3 class="text-lg font-extrabold m-0">Hàng sắp hết, tồn lâu &amp; cần bổ sung (${alerts.total})</h3>
					<div class="flex flex-wrap items-center gap-2">
						<input id="whd-search" type="text" value="${esc(st.search)}" placeholder="Tìm SKU / tên / kho..." class="min-h-[40px] px-3 text-sm border border-[#D4C8B8] rounded-xl w-52">
						<select id="whd-alert-sel" class="min-h-[40px] px-3 text-sm border border-[#D4C8B8] rounded-xl bg-white">
							<option value="all" ${st.alertFilter === "all" ? "selected" : ""}>Tất cả cảnh báo</option>
							<option value="out" ${st.alertFilter === "out" ? "selected" : ""}>Hết hàng</option>
							<option value="low" ${st.alertFilter === "low" ? "selected" : ""}>Sắp hết</option>
							<option value="slow" ${st.alertFilter === "slow" ? "selected" : ""}>Tồn lâu (&ge;30 ngày)</option>
							<option value="reorder" ${st.alertFilter === "reorder" ? "selected" : ""}>Cần bổ sung</option>
						</select>
						<button type="button" id="whd-search-go" class="cs-btn cs-btn-sm cs-btn-primary">Lọc</button>
					</div>
				</div>
				<div class="md-table-wrap">
					<table class="md-table">
						<thead><tr><th>Sản phẩm</th><th>Kho</th><th class="text-right">Tồn</th><th class="text-right">Ngày chưa xuất</th><th>Cảnh báo</th><th class="text-right">Thao tác</th></tr></thead>
						<tbody>
							${!alerts.items.length ? '<tr><td colspan="6" class="py-6 text-center text-[#2E7D5B] font-bold">Không có cảnh báo nào phù hợp bộ lọc.</td></tr>'
								: alerts.items.map((r) => `<tr>
									<td class="font-bold">${esc(r.item_name)}<div class="text-xs font-normal text-[#5A657C]">${esc(r.item_code)}</div></td>
									<td>${esc(r.store_name)}</td>
									<td class="text-right font-extrabold md-num">${num(r.actual_qty)}</td>
									<td class="text-right md-num">${r.idle_days} ngày</td>
									<td>${r.alerts.map((a) => `<span class="md-badge mr-1 ${a.tone === "danger" ? "md-badge-danger" : (a.tone === "warning" ? "md-badge-warning" : "md-badge-info")}">${esc(a.label)}</span>`).join("")}</td>
									<td class="text-right whitespace-nowrap">
										<div class="inline-flex gap-1.5">
											<button type="button" class="whd-jump-item cs-btn cs-btn-sm cs-btn-outline" data-step="step-1" data-code="${esc(r.item_code)}">Nhập</button>
											<button type="button" class="whd-jump-audit cs-btn cs-btn-sm cs-btn-outline" data-wh="${esc(r.warehouse)}" data-code="${esc(r.item_code)}">Kiểm kê</button>
										</div>
									</td>
								</tr>`).join("")}
						</tbody>
					</table>
				</div>
				<div class="flex items-center justify-between pt-2 text-sm">
					<span class="text-[#5A657C]">Trang <b>${alerts.page}</b> / <b>${alerts.total_pages}</b></span>
					<div class="flex gap-2">
						<button type="button" class="whd-page cs-btn cs-btn-sm cs-btn-outline" data-p="${alerts.page - 1}" ${alerts.page <= 1 ? "disabled" : ""}>← Trước</button>
						<button type="button" class="whd-page cs-btn cs-btn-sm cs-btn-outline" data-p="${alerts.page + 1}" ${alerts.page >= alerts.total_pages ? "disabled" : ""}>Sau →</button>
					</div>
				</div>
			</div>

			<!-- ĐƠN NHẬP HÀNG, YÊU CẦU ĐIỀU CHUYỂN & CHÊNH LỆCH KIỂM KÊ -->
			<div class="grid grid-cols-1 lg:grid-cols-3 gap-5">
				<div class="cs-card p-5 space-y-2">
					<div class="flex items-center justify-between gap-2">
						<h3 class="text-base font-extrabold m-0">Đơn nhập hàng (PO) (${pos.length})</h3>
						<button type="button" class="whd-jump text-xs font-bold text-[#1B2A4A] underline" data-step="step-2">Nhập kho →</button>
					</div>
					<div class="space-y-2 max-h-64 overflow-y-auto text-sm">
						${!pos.length ? '<div class="text-[#5A657C]">Chưa có đơn đặt hàng NCC.</div>' : pos.map((p) => `
							<div class="p-3 rounded-xl border border-[#E5DDD2] bg-[#FAF7F2]">
								<div class="flex justify-between font-bold"><span>${esc(p.supplier_name)}</span><span class="text-xs px-2 py-0.5 rounded-full bg-[#EEF4FA] text-[#1B2A4A]">${esc(p.status)}</span></div>
								<div class="text-xs text-[#5A657C] mt-0.5">${esc(p.name)} · Đã nhận ${p.per_received}% · ${money(p.grand_total)}</div>
							</div>`).join("")}
					</div>
				</div>
				<div class="cs-card p-5 space-y-2">
					<div class="flex items-center justify-between gap-2">
						<h3 class="text-base font-extrabold m-0">Yêu cầu điều chuyển kho (${trfs.length})</h3>
						<button type="button" class="whd-jump text-xs font-bold text-[#1B2A4A] underline" data-step="step-3">Xử lý →</button>
					</div>
					<div class="space-y-2 max-h-64 overflow-y-auto text-sm">
						${!trfs.length ? '<div class="text-[#5A657C]">Chưa có yêu cầu điều chuyển.</div>' : trfs.map((t) => `
							<div class="p-3 rounded-xl border border-[#E5DDD2] bg-[#FAF7F2]">
								<div class="flex justify-between font-bold"><span>${esc(t.source_type)}</span><span class="text-xs px-2 py-0.5 rounded-full bg-[#EBF5F0] text-[#2E7D5B]">${esc(t.status)}</span></div>
								<div class="text-xs text-[#5A657C] mt-0.5">${esc(t.from_wh)} → ${esc(t.to_wh)} · ${num(t.total_qty)} SP (${esc(t.posting_date)})</div>
							</div>`).join("")}
					</div>
				</div>
				<div class="cs-card p-5 space-y-2">
					<div class="flex items-center justify-between gap-2">
						<h3 class="text-base font-extrabold m-0">Cảnh báo chênh lệch kiểm kê (${audits.length})</h3>
						<button type="button" class="whd-jump text-xs font-bold text-[#1B2A4A] underline" data-step="step-4">Kiểm kê →</button>
					</div>
					<div class="space-y-2 max-h-64 overflow-y-auto text-sm">
						${!audits.length ? '<div class="text-[#2E7D5B] font-semibold">Không có chênh lệch kiểm kê trong kỳ.</div>' : audits.map((a) => `
							<div class="p-3 rounded-xl border border-[#E8CFA0] bg-[#FDF6E9]">
								<div class="flex justify-between font-bold"><span>${esc(a.warehouse)}</span><span class="${a.variance_qty < 0 ? "text-[#C24141]" : "text-[#2E7D5B]"} cs-num">${a.variance_qty >= 0 ? "+" : ""}${a.variance_qty} SP</span></div>
								<div class="text-xs text-[#5A657C] mt-0.5">${esc(a.remarks)} · ${esc(a.posting_date)}</div>
							</div>`).join("")}
					</div>
				</div>
			</div>
		`);
	}

	$panel.on("click", "#whd-retry-btn", loadDashboard);
	$panel.on("click", ".whd-preset", function () {
		st.preset = $(this).data("whd-preset");
		st.page = 1;
		loadDashboard();
	});
	$panel.on("click", "#whd-custom-go", function () {
		st.fromDate = $("#whd-from").val();
		st.toDate = $("#whd-to").val();
		if (!st.fromDate || !st.toDate) return;
		st.preset = "custom";
		st.page = 1;
		loadDashboard();
	});
	$panel.on("change", "#whd-wh-sel", function () {
		st.warehouse = $(this).val() || "";
		st.page = 1;
		loadDashboard();
	});
	$panel.on("change", "#whd-item-sel", function () {
		st.itemCode = $(this).val() || "";
		st.page = 1;
		loadDashboard();
	});
	$panel.on("click", "#whd-search-go", function () {
		st.search = $("#whd-search").val() || "";
		st.alertFilter = $("#whd-alert-sel").val() || "all";
		st.page = 1;
		loadDashboard();
	});
	$panel.on("click", ".whd-page", function () {
		const p = Number($(this).data("p") || 1);
		if (p >= 1) {
			st.page = p;
			loadDashboard();
		}
	});
	$panel.on("click", ".whd-jump", function () {
		const step = $(this).data("step");
		if (step && window.whSwitchStep) window.whSwitchStep(step);
	});
	$panel.on("click", ".whd-jump-item", function () {
		const step = $(this).data("step");
		const code = $(this).data("code") || "";
		if (window.whJumpToStep) window.whJumpToStep(step, { search: code });
	});
	$panel.on("click", ".whd-jump-audit", function () {
		const wh = $(this).data("wh") || "";
		const code = $(this).data("code") || "";
		if (window.whJumpToStep) window.whJumpToStep("step-4", { warehouse: wh, search: code });
	});

	window.whReloadDashboard = loadDashboard;
	loadDashboard();
});
