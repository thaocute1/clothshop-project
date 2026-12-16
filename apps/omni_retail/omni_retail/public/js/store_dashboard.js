/* Dashboard Quản lý điểm bán lẻ (/store-dashboard) */
frappe.ready(function () {
	const $root = $("#store-dashboard-root");
	if (!$root.length) return;

	const esc = (v) => frappe.utils.escape_html(v == null ? "" : String(v));
	const num = (v) => new Intl.NumberFormat("vi-VN").format(Math.round(Number(v) || 0));
	const money = (v) => `${num(v)} đ`;

	const st = {
		preset: "last_30",
		fromDate: "",
		toDate: "",
		store: "",
		search: "",
		channel: "all",
		page: 1,
		pageSize: 12,
		data: null,
	};

	function renderError(err) {
		const msg = (err && err.message) || "Không thể tải Dashboard điểm bán lẻ.";
		$root.html(`
			<div class="cs-card p-6 border-l-4 border-l-[#B91C1C] flex flex-wrap items-center justify-between gap-3">
				<div><div class="font-extrabold text-[#B91C1C]">Không tải được dữ liệu</div><div class="text-sm text-[#475569]">${esc(msg)}</div></div>
				<button type="button" id="st-retry-btn" class="cs-btn cs-btn-sm cs-btn-primary">Thử lại</button>
			</div>
		`);
	}

	async function loadDashboard() {
		if (!st.data) {
			$root.html('<div class="cs-card p-8 text-center text-[#475569] font-semibold">Đang tải Dashboard Điểm bán lẻ...</div>');
		}
		try {
			const r = await frappe.call({
				method: "omni_retail.role_dashboards.get_store_manager_dashboard",
				args: {
					preset: st.preset,
					from_date: st.preset === "custom" ? st.fromDate : undefined,
					to_date: st.preset === "custom" ? st.toDate : undefined,
					store: st.store || undefined,
					search: st.search,
					channel: st.channel,
					page: st.page,
					page_size: st.pageSize,
				},
			});
			st.data = r.message || {};
			if (!st.store && st.data.selected_store) {
				st.store = st.data.selected_store.name;
			}
			render();
		} catch (e) {
			renderError(e);
		}
	}

	function render() {
		const d = st.data || {};
		const k = d.kpis || {};
		const period = d.period || {};
		const stores = d.scope_stores || [];
		const selStore = d.selected_store || {};
		const trend = d.trend || { labels: [], pos: [], web: [], revenue: [] };
		const shifts = d.shifts || [];
		const staff = d.staff_performance || [];
		const orders = d.store_orders || { items: [], total: 0, page: 1, total_pages: 1 };
		const inv = d.store_inventory || { summary: {}, rows: [] };
		const reps = d.replenishment_requests || [];
		const cod = d.delivery_cod || { by_status: [], cod_held: 0, cod_remitted: 0 };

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
						<div class="w-full max-w-[28px] h-32 flex flex-col justify-end bg-slate-100 rounded-t overflow-hidden">
							<div style="height:${hPct}%" class="w-full flex flex-col justify-end">
								<div class="w-full bg-[#D65B45]" style="height:${100 - posPct}%"></div>
								<div class="w-full bg-[#1E3A5F]" style="height:${posPct}%"></div>
							</div>
						</div>
						<div class="text-[11px] font-semibold text-[#475569] cs-num">${esc(lbl)}</div>
					</div>`;
				}).join("")}
			</div>`
			: '<div class="py-8 text-center text-[#475569]">Chưa có doanh thu trong kỳ.</div>';

		const targetBar = k.target_achievement_pct != null
			? `<div class="mt-2">
				<div class="flex justify-between text-xs font-bold mb-1"><span>Đạt ${k.target_achievement_pct}% mục tiêu kỳ (${money(k.period_target)})</span><span>Mục tiêu tháng: ${money(k.monthly_target)}</span></div>
				<div class="w-full h-2.5 bg-slate-200 rounded-full overflow-hidden"><div class="h-full bg-[#15803D]" style="width:${Math.min(100, k.target_achievement_pct)}%"></div></div>
			</div>`
			: '<div class="text-xs text-[#475569] mt-2">Chưa thiết lập mục tiêu doanh thu tháng.</div>';

		$root.html(`
			<!-- BỘ LỌC THỜI GIAN & CHI NHÁNH TRONG PHẠM VI -->
			<section class="cs-card p-4 flex flex-wrap items-center justify-between gap-3">
				<div class="flex flex-wrap items-center gap-2">
					<span class="text-sm font-bold text-[#475569]">Kỳ báo cáo:</span>
					${["today:Hôm nay", "last_7:7 ngày", "month:Tháng này", "last_30:30 ngày"].map((p) => {
						const [code, lbl] = p.split(":");
						return `<button type="button" data-st-preset="${code}" class="st-preset cs-btn cs-btn-sm ${st.preset === code ? "cs-btn-primary" : "cs-btn-outline"}">${lbl}</button>`;
					}).join("")}
					<div class="flex flex-wrap items-center gap-1.5">
						<input id="st-from" type="date" value="${esc(st.fromDate || period.from_date || "")}" class="min-h-[40px] px-2 text-sm border border-slate-300 rounded-xl">
						<span>→</span>
						<input id="st-to" type="date" value="${esc(st.toDate || period.to_date || "")}" class="min-h-[40px] px-2 text-sm border border-slate-300 rounded-xl">
						<button type="button" id="st-custom-go" class="cs-btn cs-btn-sm cs-btn-outline">Áp dụng</button>
					</div>
				</div>
				<div class="flex items-center gap-2">
					<span class="text-sm font-bold text-[#475569]">Chi nhánh:</span>
					<select id="st-store-sel" class="min-h-[42px] px-3 text-sm font-bold border border-slate-300 rounded-xl bg-white" ${stores.length <= 1 ? "disabled" : ""}>
						${stores.map((s) => `<option value="${esc(s.name)}" ${selStore.name === s.name ? "selected" : ""}>${esc(s.store_name)}</option>`).join("")}
					</select>
				</div>
			</section>

			<!-- KPI CHI NHÁNH -->
			<section class="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
				<div class="cs-card p-4 border-l-4 border-l-[#1E3A5F]">
					<div class="text-sm font-bold text-[#475569]">Doanh thu &amp; Lợi nhuận</div>
					<div class="text-2xl font-extrabold text-[#0F172A] cs-num mt-1">${money(k.net_revenue)}</div>
					<div class="text-sm text-[#15803D] font-bold">Lãi gộp: ${money(k.gross_profit)} (${k.profit_margin || 0}%)</div>
				</div>
				<div class="cs-card p-4 border-l-4 border-l-[#2563EB]">
					<div class="text-sm font-bold text-[#475569]">Đơn hàng &amp; AOV</div>
					<div class="text-2xl font-extrabold text-[#0F172A] cs-num mt-1">${num(k.total_orders)} đơn</div>
					<div class="text-sm text-[#475569]">TB/đơn: <b class="text-[#0F172A]">${money(k.aov)}</b> · POS ${money(k.pos_revenue)}</div>
				</div>
				<div class="cs-card p-4 border-l-4 border-l-[#0D9488]">
					<div class="text-sm font-bold text-[#475569]">Tồn kho tại cửa hàng</div>
					<div class="text-2xl font-extrabold text-[#0F172A] cs-num mt-1">${num(k.stock_qty)} SP</div>
					<div class="text-sm text-[#475569]">Giá trị: <b>${money(k.stock_value)}</b> · <span class="text-[#B91C1C] font-bold">${k.low_stock_count || 0} cảnh báo</span></div>
				</div>
				<div class="cs-card p-4 border-l-4 border-l-[#D65B45]">
					<div class="text-sm font-bold text-[#475569]">Mục tiêu &amp; COD chi nhánh</div>
					<div class="text-lg font-extrabold text-[#D65B45] cs-num mt-1">COD giữ: ${money(k.cod_held)}</div>
					<div class="text-xs text-[#15803D] font-bold">COD đã nộp: ${money(k.cod_remitted)}</div>
					${targetBar}
				</div>
			</section>

			<!-- BIỂU ĐỒ NGÀY & DOANH THU CA LÀM VIỆC -->
			<section class="grid grid-cols-1 lg:grid-cols-12 gap-5">
				<div class="lg:col-span-6 cs-card p-5 space-y-2">
					<div class="flex justify-between items-center"><h3 class="text-lg font-extrabold m-0">Doanh thu theo ngày (${esc(selStore.store_name)})</h3><div class="flex gap-3 text-xs font-bold"><span class="flex items-center gap-1"><span class="w-3 h-3 rounded bg-[#1E3A5F]"></span>POS</span><span class="flex items-center gap-1"><span class="w-3 h-3 rounded bg-[#D65B45]"></span>Online</span></div></div>
					${chartHtml}
				</div>
				<div class="lg:col-span-6 cs-card p-5 space-y-2">
					<h3 class="text-lg font-extrabold m-0">Doanh thu theo ca làm việc (${shifts.length})</h3>
					<div class="overflow-x-auto max-h-56">
						<table class="w-full text-sm">
							<thead><tr class="border-b border-slate-200 text-left text-[#475569]"><th class="py-2">Nhân viên mở ca</th><th class="py-2">Bắt đầu</th><th class="py-2">Trạng thái</th><th class="py-2 text-right">Hóa đơn</th><th class="py-2 text-right">Doanh thu ca</th></tr></thead>
							<tbody>
								${!shifts.length ? '<tr><td colspan="5" class="py-6 text-center text-[#475569]">Chưa phát sinh ca POS trong kỳ.</td></tr>'
									: shifts.map((s) => `<tr class="border-b border-slate-100">
										<td class="py-2 font-bold">${esc(s.user_name)}</td>
										<td class="py-2 text-xs text-[#475569]">${esc(s.period_start_date)}</td>
										<td class="py-2"><span class="px-2 py-0.5 rounded-full text-xs font-bold ${s.status === "Đang mở ca" ? "bg-green-100 text-[#15803D]" : "bg-slate-100 text-[#475569]"}">${esc(s.status)}</span></td>
										<td class="py-2 text-right cs-num">${s.invoice_count}</td>
										<td class="py-2 text-right font-extrabold cs-num">${money(s.grand_total)}</td>
									</tr>`).join("")}
							</tbody>
						</table>
					</div>
				</div>
			</section>

			<!-- HIỆU SUẤT NHÂN VIÊN & GIAO HÀNG / BỔ SUNG HÀNG -->
			<section class="grid grid-cols-1 lg:grid-cols-12 gap-5">
				<div class="lg:col-span-6 cs-card p-5 space-y-2">
					<h3 class="text-lg font-extrabold m-0">Hiệu suất nhân viên bán hàng</h3>
					<table class="w-full text-sm">
						<thead><tr class="border-b border-slate-200 text-left text-[#475569]"><th class="py-2">Nhân viên</th><th class="py-2 text-right">POS</th><th class="py-2 text-right">Online</th><th class="py-2 text-right">AOV</th><th class="py-2 text-right">Doanh thu</th></tr></thead>
						<tbody>
							${!staff.length ? '<tr><td colspan="5" class="py-6 text-center text-[#475569]">Chưa có dữ liệu nhân viên trong kỳ.</td></tr>'
								: staff.map((u) => `<tr class="border-b border-slate-100">
									<td class="py-2 font-bold">${esc(u.full_name)}</td>
									<td class="py-2 text-right cs-num">${u.pos_orders}</td>
									<td class="py-2 text-right cs-num">${u.online_orders}</td>
									<td class="py-2 text-right cs-num">${money(u.aov)}</td>
									<td class="py-2 text-right font-extrabold text-[#1E3A5F] cs-num">${money(u.revenue)}</td>
								</tr>`).join("")}
						</tbody>
					</table>
				</div>

				<div class="lg:col-span-6 cs-card p-5 space-y-3">
					<h3 class="text-lg font-extrabold m-0">Yêu cầu bổ sung hàng &amp; Giao hàng COD</h3>
					<div class="flex flex-wrap gap-2">${(cod.by_status || []).map((b) => `<span class="px-2.5 py-1 rounded-full text-xs font-bold bg-slate-100">${esc(b.status)}: <b>${b.cnt}</b></span>`).join("")}</div>
					<div class="space-y-2 max-h-48 overflow-y-auto text-sm">
						${!reps.length ? '<div class="text-[#475569]">Chưa có phiếu yêu cầu bổ sung từ kho tổng.</div>' : reps.map((r) => `
							<div class="p-3 rounded-xl border border-slate-200 bg-slate-50 flex justify-between items-center">
								<div><b>${esc(r.name)}</b> (${esc(r.posting_date)})<div class="text-xs text-[#475569]">${r.item_count} mẫu · ${num(r.total_qty)} SP</div></div>
								<span class="px-2.5 py-0.5 rounded-full text-xs font-bold bg-blue-100 text-[#1E3A5F]">${esc(r.status)}</span>
							</div>`).join("")}
					</div>
				</div>
			</section>

			<!-- ĐƠN HÀNG TẠI CỬA HÀNG & ONLINE PHÂN VỀ CHI NHÁNH -->
			<section class="cs-card p-5 space-y-3">
				<div class="flex flex-wrap items-center justify-between gap-3">
					<h3 class="text-lg font-extrabold m-0">Đơn hàng tại cửa hàng &amp; Online về chi nhánh (${orders.total})</h3>
					<div class="flex flex-wrap items-center gap-2">
						<input id="st-order-search" type="text" value="${esc(st.search)}" placeholder="Tìm mã đơn / tên khách..." class="min-h-[40px] px-3 text-sm border border-slate-300 rounded-xl w-52">
						<select id="st-order-channel" class="min-h-[40px] px-3 text-sm border border-slate-300 rounded-xl bg-white">
							<option value="all" ${st.channel === "all" ? "selected" : ""}>Tất cả kênh</option>
							<option value="pos" ${st.channel === "pos" ? "selected" : ""}>Tại quầy (POS)</option>
							<option value="online" ${st.channel === "online" ? "selected" : ""}>Online phân về chi nhánh</option>
						</select>
						<button type="button" id="st-order-go" class="cs-btn cs-btn-sm cs-btn-primary">Lọc</button>
					</div>
				</div>
				<div class="overflow-x-auto">
					<table class="w-full text-sm">
						<thead><tr class="border-b border-slate-200 text-left text-[#475569]"><th class="py-2">Mã đơn</th><th class="py-2">Ngày</th><th class="py-2">Kênh</th><th class="py-2">Khách hàng</th><th class="py-2">Nhân viên</th><th class="py-2">Trạng thái</th><th class="py-2 text-right">Tổng tiền</th></tr></thead>
						<tbody>
							${!orders.items.length ? '<tr><td colspan="7" class="py-6 text-center text-[#475569]">Không có đơn hàng nào.</td></tr>'
								: orders.items.map((o) => `<tr class="border-b border-slate-100">
									<td class="py-2 font-bold text-[#1E3A5F]">${esc(o.name)}</td>
									<td class="py-2 text-[#475569]">${esc(o.date)}</td>
									<td class="py-2">${esc(o.channel)}</td>
									<td class="py-2 font-semibold">${esc(o.customer_name)}</td>
									<td class="py-2 text-[#475569]">${esc(o.staff_name)}</td>
									<td class="py-2 font-semibold">${esc(o.status)}</td>
									<td class="py-2 text-right font-extrabold cs-num">${money(o.grand_total)}</td>
								</tr>`).join("")}
						</tbody>
					</table>
				</div>
				<div class="flex items-center justify-between pt-2 text-sm">
					<span class="text-[#475569]">Trang <b>${orders.page}</b> / <b>${orders.total_pages}</b></span>
					<div class="flex gap-2">
						<button type="button" class="st-page cs-btn cs-btn-sm cs-btn-outline" data-p="${orders.page - 1}" ${orders.page <= 1 ? "disabled" : ""}>← Trước</button>
						<button type="button" class="st-page cs-btn cs-btn-sm cs-btn-outline" data-p="${orders.page + 1}" ${orders.page >= orders.total_pages ? "disabled" : ""}>Sau →</button>
					</div>
				</div>
			</section>

			<!-- TỒN KHO CHI NHÁNH -->
			<section class="cs-card p-5 space-y-3">
				<h3 class="text-lg font-extrabold m-0">Tồn kho tại ${esc(selStore.store_name)} (${(inv.rows || []).length} SKU)</h3>
				<div class="overflow-x-auto max-h-80">
					<table class="w-full text-sm">
						<thead><tr class="border-b border-slate-200 text-left text-[#475569]"><th class="py-2">Sản phẩm</th><th class="py-2 text-right">Tồn khả dụng</th><th class="py-2 text-right">Giá trị</th><th class="py-2">Tình trạng</th></tr></thead>
						<tbody>
							${(inv.rows || []).slice(0, 80).map((r) => `<tr class="border-b border-slate-100">
								<td class="py-2 font-bold">${esc(r.item_name)} <span class="text-xs font-normal text-[#475569]">(${esc(r.item_code)})</span></td>
								<td class="py-2 text-right font-extrabold cs-num">${num(r.actual_qty)}</td>
								<td class="py-2 text-right cs-num">${money(r.stock_value)}</td>
								<td class="py-2">${r.alerts.map((a) => `<span class="px-2 py-0.5 rounded-full text-xs font-bold ${a.tone === "danger" ? "bg-red-100 text-[#B91C1C]" : "bg-amber-100 text-amber-800"} mr-1">${esc(a.label)}</span>`).join("") || '<span class="text-xs text-[#15803D] font-bold">Đủ hàng</span>'}</td>
							</tr>`).join("")}
						</tbody>
					</table>
				</div>
			</section>
		`);
	}

	$root.on("click", "#st-retry-btn", loadDashboard);
	$("#st-refresh-btn").on("click", loadDashboard);
	$root.on("click", ".st-preset", function () {
		st.preset = $(this).data("st-preset");
		st.page = 1;
		loadDashboard();
	});
	$root.on("click", "#st-custom-go", function () {
		st.fromDate = $("#st-from").val();
		st.toDate = $("#st-to").val();
		if (!st.fromDate || !st.toDate) return;
		st.preset = "custom";
		st.page = 1;
		loadDashboard();
	});
	$root.on("change", "#st-store-sel", function () {
		st.store = $(this).val();
		st.page = 1;
		loadDashboard();
	});
	$root.on("click", "#st-order-go", function () {
		st.search = $("#st-order-search").val() || "";
		st.channel = $("#st-order-channel").val() || "all";
		st.page = 1;
		loadDashboard();
	});
	$root.on("click", ".st-page", function () {
		const p = Number($(this).data("p") || 1);
		if (p >= 1) {
			st.page = p;
			loadDashboard();
		}
	});

	$("#st-target-btn").on("click", function () {
		const sel = (st.data && st.data.selected_store) || {};
		if (!sel.name) return;
		frappe.prompt(
			[{ fieldname: "monthly_target", label: `Mục tiêu doanh thu tháng (${sel.store_name})`, fieldtype: "Currency", default: sel.monthly_target || 0, reqd: 1 }],
			(v) => {
				frappe.call({
					method: "omni_retail.role_dashboards.update_store_target",
					args: { store_name: sel.name, monthly_target: v.monthly_target },
				}).then(() => {
					frappe.show_alert({ message: "Đã cập nhật mục tiêu chi nhánh", indicator: "green" });
					loadDashboard();
				}).catch((e) => frappe.msgprint(e.message || "Lỗi cập nhật"));
			},
			"Thiết lập mục tiêu doanh thu"
		);
	});

	$("#st-replenish-btn").on("click", function () {
		const sel = (st.data && st.data.selected_store) || {};
		const qItems = (st.data && st.data.quick_items) || [];
		if (!sel.name || !qItems.length) return;
		frappe.prompt(
			[
				{ fieldname: "item_code", label: "Sản phẩm cần bổ sung", fieldtype: "Select", options: qItems.map((i) => i.name), reqd: 1 },
				{ fieldname: "qty", label: "Số lượng yêu cầu", fieldtype: "Float", default: 10, reqd: 1 },
				{ fieldname: "note", label: "Ghi chú gửi kho tổng", fieldtype: "Data", default: "Bổ sung hàng bán chạy" },
			],
			(v) => {
				frappe.call({
					method: "omni_retail.role_dashboards.create_store_replenishment_request",
					args: { store_name: sel.name, items: JSON.stringify([{ item_code: v.item_code, qty: v.qty }]), note: v.note },
				}).then((r) => {
					frappe.show_alert({ message: `Đã gửi yêu cầu bổ sung ${(r.message && r.message.name) || ""}`, indicator: "green" });
					loadDashboard();
				}).catch((e) => frappe.msgprint(e.message || "Lỗi tạo yêu cầu"));
			},
			`Yêu cầu bổ sung hàng (${sel.store_name})`
		);
	});

	loadDashboard();
});
