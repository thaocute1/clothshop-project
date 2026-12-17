/* Dashboard Bán hàng (/sales-dashboard) */
frappe.ready(function () {
	const $root = $("#sales-dashboard-root");
	if (!$root.length) return;

	const esc = (v) => frappe.utils.escape_html(v == null ? "" : String(v));
	const num = (v) => new Intl.NumberFormat("vi-VN").format(Math.round(Number(v) || 0));
	const money = (v) => `${num(v)} đ`;

	const st = {
		preset: "last_30",
		fromDate: "",
		toDate: "",
		store: "",
		staff: "",
		channel: "all",
		statusFilter: "all",
		search: "",
		page: 1,
		pageSize: 12,
		subtab: "orders",
		data: null,
	};

	function renderError(err) {
		const msg = (err && err.message) || "Không thể tải Dashboard Bán hàng.";
		$root.html(`
			<div class="cs-card p-6 border-l-4 border-l-[#C24141] flex flex-wrap items-center justify-between gap-3">
				<div><div class="font-extrabold text-[#C24141]">Lỗi tải dữ liệu bán hàng</div><div class="text-sm text-[#5A657C]">${esc(msg)}</div></div>
				<button type="button" id="sd-retry-btn" class="cs-btn cs-btn-sm cs-btn-primary">Thử lại</button>
			</div>
		`);
	}

	async function loadDashboard() {
		if (!st.data) {
			$root.html('<div class="cs-card p-8 text-center text-[#5A657C] font-semibold">Đang tải Dashboard Bán hàng...</div>');
		}
		try {
			const r = await frappe.call({
				method: "omni_retail.role_dashboards.get_sales_dashboard",
				args: {
					preset: st.preset,
					from_date: st.preset === "custom" ? st.fromDate : undefined,
					to_date: st.preset === "custom" ? st.toDate : undefined,
					store: st.store || undefined,
					staff: st.staff || undefined,
					channel: st.channel,
					status_filter: st.statusFilter,
					search: st.search,
					page: st.page,
					page_size: st.pageSize,
				},
			});
			st.data = r.message || {};
			render();
		} catch (e) {
			renderError(e);
		}
	}

	function render() {
		const d = st.data || {};
		const k = d.kpis || {};
		const period = d.period || {};
		const opts = d.filter_options || { stores: [], staff_list: [] };
		const trend = d.trend || { labels: [], pos: [], web: [], revenue: [] };
		const top = d.top_products || [];
		const orders = d.orders || { items: [], total: 0, page: 1, total_pages: 1 };
		const staffPerf = d.staff_performance || [];
		const customers = d.customers || [];
		const promos = d.promotions || { pricing_rules: [], coupons: [] };
		const pendingPay = d.pending_payments || [];

		const maxRev = Math.max(1, ...(trend.revenue || []));
		const chartHtml = (trend.labels || []).length
			? `<div class="flex items-end gap-1.5 h-44 pt-3 overflow-x-auto pb-1">
				${trend.labels.map((iso, i) => {
					const tot = Number(trend.revenue[i] || 0);
					const pos = Number(trend.pos[i] || 0);
					const hPct = Math.max(tot > 0 ? 8 : 2, Math.round((tot / maxRev) * 100));
					const posPct = tot > 0 ? Math.round((pos / tot) * 100) : 50;
					const parts = String(iso).split("-");
					const lbl = parts.length === 3 ? `${parts[2]}/${parts[1]}` : iso;
					return `<div class="flex-1 min-w-[24px] flex flex-col items-center gap-1" title="${esc(iso)}: ${money(tot)}">
						<div class="w-full max-w-[28px] h-32 flex flex-col justify-end bg-[#F2ECE3] rounded-t overflow-hidden">
							<div style="height:${hPct}%" class="w-full flex flex-col justify-end">
								<div class="w-full bg-[#C86446]" style="height:${100 - posPct}%"></div>
								<div class="w-full bg-[#1B2A4A]" style="height:${posPct}%"></div>
							</div>
						</div>
						<div class="text-[11px] font-semibold text-[#5A657C] cs-num">${esc(lbl)}</div>
					</div>`;
				}).join("")}
			</div>`
			: '<div class="py-8 text-center text-[#5A657C]">Chưa có giao dịch bán hàng trong kỳ.</div>';

		let tabHtml = "";
		if (st.subtab === "orders") {
			tabHtml = `
				<div class="overflow-x-auto">
					<table class="w-full text-sm">
						<thead><tr class="border-b border-[#E5DDD2] text-left text-[#5A657C]"><th class="py-2">Mã đơn</th><th class="py-2">Ngày</th><th class="py-2">Kênh</th><th class="py-2">Khách hàng</th><th class="py-2">Nhân viên</th><th class="py-2">Chi nhánh</th><th class="py-2">Trạng thái</th><th class="py-2 text-right">Tổng tiền</th></tr></thead>
						<tbody>
							${!orders.items.length ? '<tr><td colspan="8" class="py-6 text-center text-[#5A657C]">Không tìm thấy đơn hàng nào.</td></tr>'
								: orders.items.map((o) => `<tr class="border-b border-[#E5DDD2]">
									<td class="py-2 font-bold text-[#1B2A4A]">${esc(o.name)}</td>
									<td class="py-2 text-[#5A657C]">${esc(o.date)}</td>
									<td class="py-2"><span class="px-2 py-0.5 rounded-full text-xs font-bold ${o.channel === "Online" ? "bg-[#FBF0EC] text-[#C86446]" : "bg-[#EEF4FA] text-[#1B2A4A]"}">${esc(o.channel)}</span></td>
									<td class="py-2 font-semibold">${esc(o.customer_name)}</td>
									<td class="py-2 text-[#5A657C]">${esc(o.staff_name)}</td>
									<td class="py-2 text-[#5A657C]">${esc(o.store_name)}</td>
									<td class="py-2 font-semibold">${esc(o.status)}</td>
									<td class="py-2 text-right font-extrabold cs-num">${money(o.grand_total)}</td>
								</tr>`).join("")}
						</tbody>
					</table>
				</div>
				<div class="flex items-center justify-between pt-2 text-sm">
					<span class="text-[#5A657C]">Trang <b>${orders.page}</b> / <b>${orders.total_pages}</b> (Tổng ${orders.total} đơn)</span>
					<div class="flex gap-2">
						<button type="button" class="sd-page cs-btn cs-btn-sm cs-btn-outline" data-p="${orders.page - 1}" ${orders.page <= 1 ? "disabled" : ""}>← Trước</button>
						<button type="button" class="sd-page cs-btn cs-btn-sm cs-btn-outline" data-p="${orders.page + 1}" ${orders.page >= orders.total_pages ? "disabled" : ""}>Sau →</button>
					</div>
				</div>`;
		} else if (st.subtab === "staff") {
			tabHtml = `
				<table class="w-full text-sm">
					<thead><tr class="border-b border-[#E5DDD2] text-left text-[#5A657C]"><th class="py-2">Nhân viên</th><th class="py-2 text-right">Đơn POS</th><th class="py-2 text-right">Đơn Online</th><th class="py-2 text-right">Tổng đơn</th><th class="py-2 text-right">Giá trị TB</th><th class="py-2 text-right">Doanh thu</th></tr></thead>
					<tbody>
						${!staffPerf.length ? '<tr><td colspan="6" class="py-6 text-center text-[#5A657C]">Chưa có dữ liệu bán hàng theo nhân viên.</td></tr>'
							: staffPerf.map((u) => `<tr class="border-b border-[#E5DDD2]">
								<td class="py-2 font-bold">${esc(u.full_name)}</td>
								<td class="py-2 text-right cs-num">${u.pos_orders}</td>
								<td class="py-2 text-right cs-num">${u.online_orders}</td>
								<td class="py-2 text-right font-bold cs-num">${u.total_orders}</td>
								<td class="py-2 text-right cs-num">${money(u.aov)}</td>
								<td class="py-2 text-right font-extrabold text-[#2E7D5B] cs-num">${money(u.revenue)}</td>
							</tr>`).join("")}
					</tbody>
				</table>`;
		} else if (st.subtab === "customers") {
			tabHtml = `
				<table class="w-full text-sm">
					<thead><tr class="border-b border-[#E5DDD2] text-left text-[#5A657C]"><th class="py-2">Khách hàng</th><th class="py-2">SĐT</th><th class="py-2">Hạng</th><th class="py-2 text-right">Điểm</th><th class="py-2 text-right">Số đơn</th><th class="py-2 text-right">Tổng chi</th><th class="py-2 text-right">Lịch sử</th></tr></thead>
					<tbody>
						${!customers.length ? '<tr><td colspan="7" class="py-6 text-center text-[#5A657C]">Không có khách hàng phù hợp.</td></tr>'
							: customers.map((c) => `<tr class="border-b border-[#E5DDD2]">
								<td class="py-2 font-bold">${esc(c.customer_name)}</td>
								<td class="py-2 text-[#5A657C]">${esc(c.mobile_no || "—")}</td>
								<td class="py-2"><span class="px-2 py-0.5 rounded-full text-xs font-bold bg-[#FDF6E9] text-[#9A6418]">${esc(c.loyalty_tier)}</span></td>
								<td class="py-2 text-right font-bold cs-num">${num(c.loyalty_points)}</td>
								<td class="py-2 text-right cs-num">${c.orders_count}</td>
								<td class="py-2 text-right font-extrabold text-[#2E7D5B] cs-num">${money(c.total_spent)}</td>
								<td class="py-2 text-right"><button type="button" class="sd-cust-hist cs-btn cs-btn-sm cs-btn-outline" data-cust="${esc(c.name)}">Xem lịch sử</button></td>
							</tr>`).join("")}
					</tbody>
				</table>`;
		} else if (st.subtab === "promos") {
			tabHtml = `
				<div class="grid grid-cols-1 lg:grid-cols-2 gap-4">
					<div><h4 class="font-extrabold mb-2">Khuyến mãi đang chạy (${(promos.pricing_rules || []).length})</h4>
						<div class="space-y-2">${(promos.pricing_rules || []).map((r) => `
							<div class="p-3 rounded-xl border border-[#E5DDD2] bg-[#FAF7F2]">
								<div class="font-bold">${esc(r.title || r.name)}</div>
								<div class="text-xs text-[#5A657C]">${r.discount_percentage ? `Giảm ${r.discount_percentage}%` : `Giảm ${money(r.discount_amount)}`} · Tối thiểu ${money(r.min_amt)}</div>
							</div>`).join("")}</div>
					</div>
					<div><h4 class="font-extrabold mb-2">Mã giảm giá (${(promos.coupons || []).length})</h4>
						<div class="space-y-2">${(promos.coupons || []).map((c) => `
							<div class="p-3 rounded-xl border border-[#E5DDD2] bg-[#FAF7F2]">
								<div class="font-extrabold text-[#1B2A4A]">${esc(c.coupon_code)} · ${esc(c.coupon_name)}</div>
								<div class="text-xs text-[#5A657C]">Đã dùng ${c.used}/${c.maximum_use} · Hết hạn ${esc(c.valid_upto || "Không giới hạn")}</div>
							</div>`).join("")}</div>
					</div>
				</div>`;
		} else {
			tabHtml = `
				<table class="w-full text-sm">
					<thead><tr class="border-b border-[#E5DDD2] text-left text-[#5A657C]"><th class="py-2">Đơn hàng</th><th class="py-2">Ngày</th><th class="py-2">Khách hàng</th><th class="py-2">Chi nhánh</th><th class="py-2">Thanh toán</th><th class="py-2">Ghi chú</th><th class="py-2 text-right">Giá trị</th></tr></thead>
					<tbody>
						${!pendingPay.length ? '<tr><td colspan="7" class="py-6 text-center text-[#2E7D5B] font-bold">Không có đơn chờ duyệt hoặc chờ thanh toán.</td></tr>'
							: pendingPay.map((p) => `<tr class="border-b border-[#E5DDD2]">
								<td class="py-2 font-bold text-[#C86446]">${esc(p.name)}</td>
								<td class="py-2 text-[#5A657C]">${esc(p.date)}</td>
								<td class="py-2 font-semibold">${esc(p.customer_name)}</td>
								<td class="py-2">${esc(p.store_name)}</td>
								<td class="py-2">${esc(p.payment_method)}</td>
								<td class="py-2"><span class="px-2 py-0.5 rounded-full text-xs font-bold bg-[#FDF6E9] text-[#9A6418]">${esc(p.note)}</span></td>
								<td class="py-2 text-right font-extrabold cs-num">${money(p.amount)}</td>
							</tr>`).join("")}
					</tbody>
				</table>`;
		}

		$root.html(`
			<!-- BỘ LỌC BÁN HÀNG -->
			<section class="md-filter-bar">
				<div class="flex flex-wrap items-center gap-2">
					${["today:Hôm nay", "last_7:7 ngày", "month:Tháng này", "last_30:30 ngày"].map((p) => {
						const [code, lbl] = p.split(":");
						return `<button type="button" data-sd-preset="${code}" class="sd-preset cs-btn cs-btn-sm ${st.preset === code ? "cs-btn-primary" : "cs-btn-outline"}">${lbl}</button>`;
					}).join("")}
					<input id="sd-from" type="date" value="${esc(st.fromDate || period.from_date || "")}" class="md-input">
					<span class="text-[#5A657C]">→</span>
					<input id="sd-to" type="date" value="${esc(st.toDate || period.to_date || "")}" class="md-input">
					<button type="button" id="sd-custom-go" class="cs-btn cs-btn-sm cs-btn-outline">Áp dụng</button>
				</div>
				<div class="flex flex-wrap items-center gap-2">
					<input id="sd-search" type="text" value="${esc(st.search)}" placeholder="Tìm mã đơn / khách hàng..." class="md-input w-52">
					<select id="sd-store-sel" class="md-select" ${opts.stores.length <= 1 ? "disabled" : ""}>
						${opts.stores.length > 1 ? '<option value="">Tất cả chi nhánh</option>' : ""}
						${opts.stores.map((s) => `<option value="${esc(s.value)}" ${st.store === s.value ? "selected" : ""}>${esc(s.label)}</option>`).join("")}
					</select>
					<select id="sd-staff-sel" class="md-select">
						<option value="">Tất cả nhân viên</option>
						${(opts.staff_list || []).map((u) => `<option value="${esc(u.user)}" ${st.staff === u.user ? "selected" : ""}>${esc(u.full_name)}</option>`).join("")}
					</select>
					<select id="sd-channel-sel" class="md-select">
						<option value="all" ${st.channel === "all" ? "selected" : ""}>Tất cả kênh (POS + Online)</option>
						<option value="pos" ${st.channel === "pos" ? "selected" : ""}>Tại quầy (POS)</option>
						<option value="online" ${st.channel === "online" ? "selected" : ""}>Online</option>
					</select>
					<select id="sd-status-sel" class="md-select">
						<option value="all" ${st.statusFilter === "all" ? "selected" : ""}>Mọi trạng thái</option>
						<option value="new" ${st.statusFilter === "new" ? "selected" : ""}>Đơn mới</option>
						<option value="processing" ${st.statusFilter === "processing" ? "selected" : ""}>Đang xử lý</option>
						<option value="completed" ${st.statusFilter === "completed" ? "selected" : ""}>Hoàn thành</option>
						<option value="cancelled" ${st.statusFilter === "cancelled" ? "selected" : ""}>Hủy / Trả hàng</option>
					</select>
					<button type="button" id="sd-filter-go" class="cs-btn cs-btn-sm cs-btn-primary">Lọc</button>
				</div>
			</section>

			<!-- KPI BÁN HÀNG -->
			<section class="grid grid-cols-2 lg:grid-cols-6 gap-3">
				<div class="md-kpi-card border-l-4 border-l-[#1B2A4A] col-span-2 lg:col-span-2">
					<div class="md-kpi-label">Doanh thu &amp; Tổng đơn</div>
					<div class="md-kpi-value">${money(k.net_revenue)}</div>
					<div class="md-kpi-meta"><b>${num(k.total_orders)}</b> đơn · POS ${money(k.pos_revenue)} · Online ${money(k.online_revenue)}</div>
				</div>
				<div class="md-kpi-card"><div class="md-kpi-label">Đơn mới</div><div class="md-kpi-value text-[#3B6B9B]">${num(k.status_new)}</div></div>
				<div class="md-kpi-card"><div class="md-kpi-label">Đang xử lý</div><div class="md-kpi-value text-[#C86446]">${num(k.status_processing)}</div></div>
				<div class="md-kpi-card"><div class="md-kpi-label">Hoàn thành</div><div class="md-kpi-value text-[#2E7D5B]">${num(k.status_completed)}</div></div>
				<div class="md-kpi-card"><div class="md-kpi-label">Hủy / Trả</div><div class="md-kpi-value text-[#C24141]">${num(k.status_cancelled)}</div></div>
			</section>

			<!-- BIỂU ĐỒ & TOP SẢN PHẨM BÁN CHẠY -->
			<section class="grid grid-cols-1 lg:grid-cols-12 gap-5">
				<div class="lg:col-span-6 cs-card p-5 space-y-2">
					<div class="flex justify-between items-center"><h3 class="text-lg font-extrabold m-0">Biểu đồ doanh số theo ngày</h3><div class="flex gap-3 text-xs font-bold"><span class="flex items-center gap-1"><span class="w-3 h-3 rounded bg-[#1B2A4A]"></span>POS</span><span class="flex items-center gap-1"><span class="w-3 h-3 rounded bg-[#C86446]"></span>Online</span></div></div>
					${chartHtml}
				</div>
				<div class="lg:col-span-6 cs-card p-5 space-y-2">
					<h3 class="text-lg font-extrabold m-0">Sản phẩm bán chạy (${top.length})</h3>
					<div class="overflow-x-auto max-h-56">
						<table class="w-full text-sm">
							<thead><tr class="border-b border-[#E5DDD2] text-left text-[#5A657C]"><th class="py-2">#</th><th class="py-2">Sản phẩm</th><th class="py-2 text-right">SL</th><th class="py-2 text-right">Doanh thu</th></tr></thead>
							<tbody>
								${!top.length ? '<tr><td colspan="4" class="py-6 text-center text-[#5A657C]">Chưa có dữ liệu bán chạy.</td></tr>'
									: top.map((p, i) => `<tr class="border-b border-[#E5DDD2]">
										<td class="py-2 font-extrabold text-[#1B2A4A]">${i + 1}</td>
										<td class="py-2 font-bold">${esc(p.item_name)} <span class="text-xs font-normal text-[#5A657C]">(${esc(p.item_code)})</span></td>
										<td class="py-2 text-right font-bold cs-num">${num(p.sold_qty)}</td>
										<td class="py-2 text-right font-extrabold cs-num">${money(p.revenue)}</td>
									</tr>`).join("")}
							</tbody>
						</table>
					</div>
				</div>
			</section>

			<!-- CÁC TAB NGHIỆP VỤ BÁN HÀNG -->
			<section class="cs-card p-5 space-y-4">
				<div class="flex flex-wrap gap-2">
					<button type="button" data-sd-tab="orders" class="sd-tab cs-btn cs-btn-sm ${st.subtab === "orders" ? "cs-btn-primary" : "cs-btn-outline"}">Đơn hàng (${orders.total})</button>
					<button type="button" data-sd-tab="staff" class="sd-tab cs-btn cs-btn-sm ${st.subtab === "staff" ? "cs-btn-primary" : "cs-btn-outline"}">Theo nhân viên (${staffPerf.length})</button>
					<button type="button" data-sd-tab="customers" class="sd-tab cs-btn cs-btn-sm ${st.subtab === "customers" ? "cs-btn-primary" : "cs-btn-outline"}">Khách hàng (${customers.length})</button>
					<button type="button" data-sd-tab="promos" class="sd-tab cs-btn cs-btn-sm ${st.subtab === "promos" ? "cs-btn-primary" : "cs-btn-outline"}">Khuyến mãi (${(promos.pricing_rules || []).length + (promos.coupons || []).length})</button>
					<button type="button" data-sd-tab="payments" class="sd-tab cs-btn cs-btn-sm ${st.subtab === "payments" ? "cs-btn-primary" : "cs-btn-outline"}">Chờ duyệt / Chờ thanh toán (${k.pending_payment_count || 0})</button>
				</div>
				${tabHtml}
			</section>
		`);
	}

	$root.on("click", "#sd-retry-btn", loadDashboard);
	$("#sd-refresh-btn").on("click", loadDashboard);
	$root.on("click", ".sd-preset", function () { st.preset = $(this).data("sd-preset"); st.page = 1; loadDashboard(); });
	$root.on("click", "#sd-custom-go", function () {
		st.fromDate = $("#sd-from").val();
		st.toDate = $("#sd-to").val();
		if (!st.fromDate || !st.toDate) return;
		st.preset = "custom"; st.page = 1; loadDashboard();
	});
	$root.on("click", "#sd-filter-go", function () {
		st.search = $("#sd-search").val() || "";
		st.store = $("#sd-store-sel").val() || "";
		st.staff = $("#sd-staff-sel").val() || "";
		st.channel = $("#sd-channel-sel").val() || "all";
		st.statusFilter = $("#sd-status-sel").val() || "all";
		st.page = 1;
		loadDashboard();
	});
	$root.on("click", ".sd-tab", function () { st.subtab = $(this).data("sd-tab"); render(); });
	$root.on("click", ".sd-page", function () {
		const p = Number($(this).data("p") || 1);
		if (p >= 1) { st.page = p; loadDashboard(); }
	});
	$root.on("click", ".sd-cust-hist", function () {
		const cust = $(this).data("cust");
		frappe.call({ method: "omni_retail.role_dashboards.get_customer_purchase_history", args: { customer: cust } })
			.then((r) => {
				const d = r.message || {};
				const rows = d.history || [];
				const html = !rows.length ? "<p>Khách hàng chưa có giao dịch trong phạm vi chi nhánh.</p>"
					: `<table class="table table-bordered"><thead><tr><th>Chứng từ</th><th>Kênh</th><th>Ngày</th><th>Trạng thái</th><th class="text-right">Số tiền</th></tr></thead><tbody>` +
						rows.map((h) => `<tr><td><b>${esc(h.name)}</b></td><td>${esc(h.channel)}</td><td>${esc(h.date)}</td><td>${esc(h.status)}</td><td class="text-right">${money(h.grand_total)}</td></tr>`).join("") +
						"</tbody></table>";
				frappe.msgprint({ title: `Lịch sử mua hàng: ${esc(d.customer_name || cust)}`, message: html, wide: true });
			});
	});

	loadDashboard();
});
