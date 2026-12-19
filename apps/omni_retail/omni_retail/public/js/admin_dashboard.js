/* MODAURA Enterprise Admin Dashboard Controller (/boss) - 12 Modules Real-Data + AI */
frappe.ready(function () {
	const $root = $("#admin-console-root");
	const IS_ADMIN = Number($root.data("is-admin")) === 1;
	const esc = (v) => frappe.utils.escape_html(v == null ? "" : String(v));
	const num = (v) => new Intl.NumberFormat("vi-VN").format(Math.round(Number(v) || 0));
	const money = (v) => `${num(v)} đ`;

	const state = {
		section: "dashboard",
		preset: "last_30",
		fromDate: "",
		toDate: "",
		store: "",
		channel: "all",
		topMetric: "by_revenue",
		salesSubtab: "orders",
		salesSearch: "",
		salesChannel: "all",
		salesPage: 1,
		custSearch: "",
		custPage: 1,
		promoKind: "all",
		promoChannel: "all",
		promoSearch: "",
		productSearch: "",
		productGroup: "",
		productPage: 1,
		invSearch: "",
		invOnlyAlerts: 0,
		invPage: 1,
		supSearch: "",
		supStatus: "all",
		supSubtab: "directory",
		supPage: 1,
		repStore: "",
		repSupplier: "",
		repPriority: "all",
		repSearch: "",
		repEdits: {},
		repSelected: {},
		deliverySubtab: "dispatch",
		dispatchStatusFilter: "all",
		selectedDispatchSo: null,
		expandChangeStoreSo: null,
		reportType: "summary",
		aiOpen: false,
		aiHistory: [],
		aiPromptsLoaded: false,
		cache: {},
	};

	const ALL_SECTIONS = IS_ADMIN
		? ["dashboard", "sales", "products", "inventory", "stock-entry", "suppliers", "replenishment", "delivery", "finance", "branches", "reports", "users", "system"]
		: ["dashboard", "sales", "products", "inventory", "stock-entry", "suppliers", "replenishment", "delivery", "finance", "branches", "reports"];

	function showErr(err, sec) {
		const msg = (err && err.message) || "Không thể tải hoặc cập nhật dữ liệu. Vui lòng thử lại.";
		if (sec && $(`#panel-${sec}`).length) {
			$(`#panel-${sec}`).html(`
				<div class="cs-card p-8 text-center space-y-3 border border-[#E7BEBE] bg-[#FCEEEE]">
					<div class="text-lg font-extrabold text-[#C24141]">Lỗi tải dữ liệu</div>
					<div class="text-sm text-[#5A657C]">${esc(msg)}</div>
					<button type="button" class="adm-retry-btn cs-btn cs-btn-sm cs-btn-primary" data-sec="${esc(sec)}">Thử lại</button>
				</div>
			`);
		} else {
			frappe.msgprint({ title: "Thông báo", indicator: "red", message: esc(msg) });
		}
	}

	function renderLoading(sec) {
		$(`#panel-${sec}`).html(`
			<div class="cs-card p-10 text-center space-y-2">
				<div class="inline-block w-7 h-7 border-4 border-[#E5DDD2] border-t-[#1B2A4A] rounded-full animate-spin"></div>
				<div class="text-sm font-semibold text-[#5A657C]">Đang đồng bộ dữ liệu thực tế...</div>
			</div>
		`);
	}

	function filterArgs(extra = {}) {
		return {
			preset: state.preset,
			from_date: state.preset === "custom" ? state.fromDate : undefined,
			to_date: state.preset === "custom" ? state.toDate : undefined,
			store: state.store || undefined,
			channel: state.channel || "all",
			...extra,
		};
	}

	function growthBadge(pct) {
		if (pct === null || pct === undefined) {
			return `<span class="md-badge md-badge-neutral text-[11px]">Chưa có kỳ trước</span>`;
		}
		const val = Number(pct);
		if (val > 0) return `<span class="md-badge md-badge-success">+${val}%</span>`;
		if (val < 0) return `<span class="md-badge md-badge-danger">${val}%</span>`;
		return `<span class="md-badge md-badge-neutral">0%</span>`;
	}

	function statusBadgeHtml(status) {
		const s = String(status || "").trim();
		if (["Thành công", "Hoàn tất", "Đã đối soát", "Đã tạo PO", "Đang hợp tác"].includes(s)) {
			return `<span class="md-badge md-badge-success">${esc(s)}</span>`;
		}
		if (["Đang giao hàng", "Sẵn sàng giao hàng", "Sẵn sàng nhận tại điểm bán", "Online"].includes(s)) {
			return `<span class="md-badge md-badge-info">${esc(s)}</span>`;
		}
		if (["Chờ xác nhận", "Đang xử lý", "Chờ duyệt", "Nháp"].includes(s)) {
			return `<span class="md-badge md-badge-warning">${esc(s)}</span>`;
		}
		if (["Giao thất bại", "Đã hủy", "Đã trả hàng", "Từ chối", "Ngừng hợp tác"].includes(s)) {
			return `<span class="md-badge md-badge-danger">${esc(s)}</span>`;
		}
		return `<span class="md-badge md-badge-neutral">${esc(s || "—")}</span>`;
	}

	function paginateArr(rows, page, pageSize = 15) {
		const total = rows.length;
		const totalPages = Math.max(1, Math.ceil(total / pageSize));
		const cur = Math.max(1, Math.min(page || 1, totalPages));
		const start = (cur - 1) * pageSize;
		return { items: rows.slice(start, start + pageSize), total, page: cur, totalPages };
	}

	function pagerHtml(key, pg) {
		if (pg.totalPages <= 1) return `<div class="text-xs text-[#5A657C]">Hiển thị ${pg.items.length}/${pg.total} bản ghi</div>`;
		return `<div class="flex items-center justify-between pt-3 border-t border-[#E5DDD2] text-sm">
			<span class="text-[#5A657C]">Trang <b>${pg.page}/${pg.totalPages}</b> · Tổng ${pg.total} bản ghi</span>
			<div class="flex gap-2">
				<button type="button" class="adm-pager cs-btn cs-btn-sm cs-btn-outline" data-pg-key="${esc(key)}" data-pg="${pg.page - 1}" ${pg.page <= 1 ? "disabled" : ""}>Trước</button>
				<button type="button" class="adm-pager cs-btn cs-btn-sm cs-btn-outline" data-pg-key="${esc(key)}" data-pg="${pg.page + 1}" ${pg.page >= pg.totalPages ? "disabled" : ""}>Sau</button>
			</div>
		</div>`;
	}

	function syncStoreDropdown(options) {
		const $sel = $("#adm-store-filter");
		const cur = state.store;
		const html = ['<option value="">Tất cả chi nhánh</option>']
			.concat((options || []).map((o) => `<option value="${esc(o.value)}">${esc(o.label)}</option>`))
			.join("");
		$sel.html(html);
		$sel.val(cur);
	}

	function setActiveSection(sec, pushHash = true) {
		if (!ALL_SECTIONS.includes(sec)) sec = "dashboard";
		state.section = sec;
		$("#adm-report-filters").toggle(sec !== "replenishment" && sec !== "stock-entry");
		$("#adm-export-xlsx-btn, #adm-export-pdf-btn").toggle(sec !== "stock-entry");
		$("#purchase-plans").toggleClass("hidden", sec !== "replenishment");
		$(".adm-panel").addClass("hidden");
		if (sec !== "replenishment") {
			$(`#panel-${sec}`).removeClass("hidden");
		}
		$("[data-portal-nav]").removeClass("is-active");
		$(`[data-portal-nav="${sec}"]`).addClass("is-active");
		if (pushHash && window.location.hash !== `#${sec}`) {
			history.replaceState(null, "", `#${sec}`);
		}
		loadSection(sec);
	}

	async function loadSection(sec) {
		if (sec === "replenishment") {
			$("#purchase-plans").trigger("plans:refresh");
			return;
		}
		renderLoading(sec);
		try {
			if (sec === "dashboard") {
				const [r, salesRes] = await Promise.all([
					frappe.call({ method: "omni_retail.admin_console.get_admin_dashboard", args: filterArgs() }),
					frappe.call({ method: "omni_retail.admin_console.get_sales_module", args: filterArgs({ search: "", channel: state.channel || "all" }) }).catch(() => null),
				]);
				state.cache.dashboard = r.message || {};
				state.cache.dashboardRecentOrders = ((salesRes && salesRes.message && salesRes.message.orders) || []).slice(0, 6);
				renderDashboard(state.cache.dashboard);
			} else if (sec === "sales") {
				const chArg = state.salesChannel !== "all" ? state.salesChannel : state.channel;
				const r = await frappe.call({
					method: "omni_retail.admin_console.get_sales_module",
					args: filterArgs({ search: state.salesSearch, channel: chArg }),
				});
				state.cache.sales = r.message || {};
				renderSales(state.cache.sales);
			} else if (sec === "products") {
				const r = await frappe.call({
					method: "omni_retail.admin_console.get_products_module",
					args: { store: state.store || undefined, item_group: state.productGroup || undefined, search: state.productSearch },
				});
				state.cache.products = r.message || {};
				renderProducts(state.cache.products);
			} else if (sec === "inventory") {
				const r = await frappe.call({
					method: "omni_retail.admin_console.get_inventory_module",
					args: { store: state.store || undefined, search: state.invSearch, only_alerts: state.invOnlyAlerts },
				});
				state.cache.inventory = r.message || {};
				renderInventory(state.cache.inventory);
			} else if (sec === "stock-entry") {
				const r = await frappe.call({ method: "omni_retail.admin_console.get_transfer_plans_module" });
				const d = r.message || {};
				state.cache.transferPlans = d.plans || [];
				state.cache.transfers = d.stock_entries || [];
				renderTransfers();
			} else if (sec === "suppliers") {
				const r = await frappe.call({
					method: "omni_retail.admin_console.get_suppliers_module",
					args: {
						preset: state.preset,
						from_date: state.preset === "custom" ? state.fromDate : undefined,
						to_date: state.preset === "custom" ? state.toDate : undefined,
						search: state.supSearch,
						status_filter: state.supStatus,
					},
				});
				state.cache.suppliers = r.message || {};
				renderSuppliers(state.cache.suppliers);
			} else if (sec === "delivery") {
				const r = await frappe.call({ method: "omni_retail.admin_console.get_delivery_cod_module", args: filterArgs() });
				state.cache.delivery = r.message || {};
				renderDelivery(state.cache.delivery);
			} else if (sec === "finance") {
				const r = await frappe.call({ method: "omni_retail.admin_console.get_finance_module", args: filterArgs() });
				state.cache.finance = r.message || {};
				renderFinance(state.cache.finance);
			} else if (sec === "branches") {
				const r = await frappe.call({ method: "omni_retail.admin_console.get_branches_module", args: filterArgs() });
				state.cache.branches = r.message || {};
				renderBranches(state.cache.branches);
			} else if (sec === "reports") {
				const r = await frappe.call({
					method: "omni_retail.admin_console.get_report_preview",
					args: filterArgs({ report_type: state.reportType }),
				});
				state.cache.reports = r.message || {};
				renderReports(state.cache.reports);
			} else if (sec === "users" && IS_ADMIN) {
				const r = await frappe.call({ method: "omni_retail.admin_console.get_users_module" });
				state.cache.users = r.message || {};
				renderUsers(state.cache.users);
			} else if (sec === "system" && IS_ADMIN) {
				const r = await frappe.call({ method: "omni_retail.admin_console.get_system_module" });
				state.cache.system = r.message || {};
				renderSystem(state.cache.system);
			}
		} catch (e) {
			showErr(e, sec);
		}
	}

	function kpiCard({ title, valueText, prevText, growth, hint, metric, tone = "border-l-[#1B2A4A]", valTone = "text-[#1B2A4A]", iconClass = "is-navy", progressPct = null, progressTone = "" }) {
		return `<button type="button" data-drilldown="${esc(metric)}" class="md-kpi-card border-l-4 ${tone}">
			<div class="md-kpi-head">
				<span class="md-kpi-label">${esc(title)}</span>
				${growth !== undefined ? growthBadge(growth) : `<span class="md-badge md-badge-navy text-[11px]">Chi tiết →</span>`}
			</div>
			<div class="md-kpi-value ${valTone}">${esc(valueText)}</div>
			${progressPct !== null ? `<div class="md-progress"><div class="md-progress-fill ${progressTone}" style="width:${Math.max(4, Math.min(100, Number(progressPct) || 0))}%"></div></div>` : ""}
			${prevText ? `<div class="text-xs text-[#5A657C] md-num">Kỳ trước: <b class="text-[#1B2A4A]">${esc(prevText)}</b></div>` : ""}
			<div class="md-kpi-meta">${esc(hint)}</div>
		</button>`;
	}

	// =========================================================================
	// 1. RENDER DASHBOARD TỔNG QUAN (4 HÀNG EXECUTIVE + 4 NHÓM KPI + 10 BIỂU ĐỒ)
	// =========================================================================
	function renderDashboard(d) {
		const k = d.kpis || {};
		const pk = d.prev_kpis || {};
		const period = d.period || {};
		if (period.from_date) $("#adm-from-date").val(period.from_date);
		if (period.to_date) $("#adm-to-date").val(period.to_date);
		if (d.store_options) syncStoreDropdown(d.store_options);

		const stores = d.store_comparison || [];
		const topList = (d.top_products && d.top_products[state.topMetric]) || [];
		const whList = d.inventory_by_warehouse || [];
		const recentOrders = state.cache.dashboardRecentOrders || [];

		const totalOpOrders = Math.max(1, Number(k.pending_orders_count || 0) + Number(k.shipping_orders_count || 0) + Number(k.completed_orders_count || 0) + Number(k.cancelled_returned_count || 0));
		const funnelRows = [
			{ label: "Chờ xác nhận / Đang xử lý", count: k.pending_orders_count || 0, cls: "is-warning", badge: "md-badge-warning", metric: "pending_orders" },
			{ label: "Đang giao hàng (Shipper)", count: k.shipping_orders_count || 0, cls: "", badge: "md-badge-info", metric: "shipping_orders" },
			{ label: "Giao thành công / POS", count: k.completed_orders_count || 0, cls: "is-success", badge: "md-badge-success", metric: "completed_orders" },
			{ label: "Hoàn trả / Đã hủy", count: k.cancelled_returned_count || 0, cls: "is-danger", badge: "md-badge-danger", metric: "cancelled_returned" },
		];

		const roleBanner = IS_ADMIN
			? `<div class="md-card p-4 bg-[#FAF7F2] flex flex-wrap items-center justify-between gap-3 text-sm">
				<div class="flex flex-wrap items-center gap-4">
					<span class="md-badge md-badge-navy">Chế độ Giám đốc / Admin</span>
					<div><span class="text-[#5A657C]">Doanh thu đặt hàng:</span> <b class="text-[#1B2A4A] md-num">${money(k.ordered_revenue)}</b></div>
					<div><span class="text-[#5A657C]">Doanh thu thuần:</span> <b class="text-[#1B2A4A] md-num">${money(k.net_revenue)}</b></div>
					<div><span class="text-[#5A657C]">Đã thu tiền:</span> <b class="text-[#2E7D5B] md-num">${money(k.collected_revenue)}</b></div>
					<div><span class="text-[#5A657C]">COD chưa đối soát:</span> <b class="text-[#C24141] md-num">${money(k.cod_unreconciled_amount)}</b></div>
				</div>
				<div class="text-xs text-[#5A657C]">
					Kỳ: <b>${esc(period.from_date || "")} → ${esc(period.to_date || "")}</b> · So với: <b>${esc(period.prev_from_date || "")} → ${esc(period.prev_to_date || "")}</b>
				</div>
			</div>`
			: `<div class="md-card p-4 bg-[#FAF7F2] flex flex-wrap items-center justify-between gap-3">
				<div class="flex flex-wrap items-center gap-3">
					<span class="md-badge md-badge-terracotta">Chế độ Quản lý cửa hàng</span>
					<span class="text-sm text-[#5A657C]">Tập trung điều phối đơn GPS, duyệt BORIS và chốt COD/POS trong ngày</span>
				</div>
				<div class="flex flex-wrap items-center gap-2">
					<button type="button" class="cs-btn cs-btn-sm cs-btn-primary" data-jump-sec="delivery">Điều phối đơn GPS (${num(k.pending_dispatch_count)})</button>
					<a href="/pos-hub#boris" class="cs-btn cs-btn-sm cs-btn-accent">Duyệt BORIS tại quầy</a>
					<a href="/store-dashboard" class="cs-btn cs-btn-sm cs-btn-outline">Dashboard Chi nhánh →</a>
				</div>
			</div>`;

		$("#panel-dashboard").html(`
			${roleBanner}

			<!-- HÀNG 1: 4 KPI CARDS TỔNG QUAN MODAURA -->
			<div class="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
				${kpiCard({
					title: "Doanh thu thuần đa kênh",
					valueText: money(k.net_revenue),
					prevText: money(pk.net_revenue),
					growth: k.revenue_growth_pct,
					hint: `POS: ${money(k.pos_revenue)} · Online: ${money(k.web_revenue)}`,
					metric: "net_revenue",
					tone: "border-l-[#1B2A4A]",
					progressPct: k.net_revenue > 0 ? Math.min(100, Math.round((Number(k.collected_revenue || 0) / Number(k.net_revenue || 1)) * 100)) : 0,
				})}
				${kpiCard({
					title: "Lợi nhuận gộp",
					valueText: money(k.gross_profit),
					prevText: money(pk.gross_profit),
					growth: k.gross_profit_growth_pct,
					hint: `Biên lợi nhuận gộp: ${k.gross_margin_pct || 0}% · Lãi ròng: ${money(k.net_profit)}`,
					metric: "gross_profit",
					tone: "border-l-[#2E7D5B]",
					valTone: k.gross_profit >= 0 ? "text-[#2E7D5B]" : "text-[#C24141]",
					progressPct: Math.max(0, Math.min(100, Number(k.gross_margin_pct || 0))),
					progressTone: "is-success",
				})}
				${kpiCard({
					title: "Đơn hàng đa kênh",
					valueText: `${num(k.orders_count)} đơn`,
					prevText: `${num(pk.orders_count)} đơn`,
					growth: k.orders_growth_pct,
					hint: `Giá trị TB (AOV): ${money(k.aov)} · Hoàn tất: ${num(k.completed_orders_count)}`,
					metric: "orders_count",
					tone: "border-l-[#C86446]",
					progressPct: Math.round(((k.completed_orders_count || 0) / totalOpOrders) * 100),
					progressTone: "is-terracotta",
				})}
				${kpiCard({
					title: "COD chưa đối soát & Cảnh báo kho",
					valueText: money(k.cod_unreconciled_amount),
					hint: `${num(k.inventory_alert_total)} SKU cần nhập · ${num(k.pending_dispatch_count)} đơn chờ chia`,
					metric: "cod_unreconciled",
					tone: "border-l-[#C98A2E]",
					valTone: (k.cod_unreconciled_amount || 0) > 0 ? "text-[#C86446]" : "text-[#1B2A4A]",
					progressPct: Math.min(100, ((k.urgent_count || 0) * 15)),
					progressTone: "is-warning",
				})}
			</div>

			<!-- HÀNG 2: VIỆC CẦN DUYỆT / CẢNH BÁO + BIỂU ĐỒ CỘT NAVY & ĐƯỜNG TERRACOTTA -->
			<div class="grid grid-cols-1 lg:grid-cols-12 gap-5">
				<div class="lg:col-span-5 md-card p-5 flex flex-col justify-between gap-4">
					<div>
						<div class="flex items-center justify-between gap-2 mb-3">
							<div>
								<h3 class="text-base font-extrabold text-[#1B2A4A] m-0">Việc cần duyệt &amp; Cảnh báo</h3>
								<p class="text-xs text-[#5A657C] m-0">Ngoại lệ tài chính, đơn hàng và tồn kho</p>
							</div>
							<span class="md-badge ${(k.urgent_count || 0) > 0 ? "md-badge-terracotta" : "md-badge-success"}">${num(k.urgent_count)} việc cần xử lý</span>
						</div>
						<div class="space-y-2.5">
							<button type="button" data-jump-sec="replenishment" class="w-full text-left p-3 rounded-xl border border-[#E5DDD2] bg-[#FAF7F2] hover:border-[#1B2A4A] flex items-center justify-between gap-3 transition-colors">
								<div class="flex items-center gap-3">
									<span class="md-kpi-icon is-navy font-extrabold text-sm">AI</span>
									<div>
										<div class="text-sm font-bold text-[#1B2A4A]">Kế hoạch nhập hàng AI chờ duyệt</div>
										<div class="text-xs text-[#5A657C]">${num(k.pending_po_count)} PO đang chờ nhận tại kho</div>
									</div>
								</div>
								<span class="md-badge ${(k.pending_plans_count || 0) > 0 ? "md-badge-warning" : "md-badge-success"} md-num">${num(k.pending_plans_count)} phiếu</span>
							</button>
							<button type="button" data-jump-sec="delivery" class="w-full text-left p-3 rounded-xl border border-[#E5DDD2] bg-[#FAF7F2] hover:border-[#1B2A4A] flex items-center justify-between gap-3 transition-colors">
								<div class="flex items-center gap-3">
									<span class="md-kpi-icon is-terracotta font-extrabold text-sm">GPS</span>
									<div>
										<div class="text-sm font-bold text-[#1B2A4A]">Đơn Online chờ điều phối chi nhánh</div>
										<div class="text-xs text-[#5A657C]">Đang giao: ${num(k.shipping_orders_count)} đơn</div>
									</div>
								</div>
								<span class="md-badge ${(k.pending_dispatch_count || 0) > 0 ? "md-badge-terracotta" : "md-badge-success"} md-num">${num(k.pending_dispatch_count)} đơn</span>
							</button>
							<button type="button" data-jump-sec="delivery" class="w-full text-left p-3 rounded-xl border border-[#E5DDD2] bg-[#FAF7F2] hover:border-[#1B2A4A] flex items-center justify-between gap-3 transition-colors">
								<div class="flex items-center gap-3">
									<span class="md-kpi-icon is-warning font-extrabold text-sm">COD</span>
									<div>
										<div class="text-sm font-bold text-[#1B2A4A]">Đối soát tiền thu hộ COD cuối ngày</div>
										<div class="text-xs text-[#5A657C]">Tổng chờ chốt: <b class="md-num">${money(k.cod_unreconciled_amount)}</b></div>
									</div>
								</div>
								<span class="md-badge ${(k.draft_cod_count || 0) > 0 ? "md-badge-danger" : "md-badge-neutral"} md-num">${num(k.draft_cod_count)} phiếu</span>
							</button>
							<button type="button" data-jump-sec="inventory" class="w-full text-left p-3 rounded-xl border border-[#E5DDD2] bg-[#FAF7F2] hover:border-[#1B2A4A] flex items-center justify-between gap-3 transition-colors">
								<div class="flex items-center gap-3">
									<span class="md-kpi-icon is-danger font-extrabold text-sm">SKU</span>
									<div>
										<div class="text-sm font-bold text-[#1B2A4A]">Cảnh báo hết hàng &amp; sắp hết hàng</div>
										<div class="text-xs text-[#5A657C]">Hết: ${num(k.out_of_stock_count)} · Sắp hết: ${num(k.low_stock_count)} · Tồn lâu: ${num(k.slow_moving_count)}</div>
									</div>
								</div>
								<span class="md-badge ${(k.inventory_alert_total || 0) > 0 ? "md-badge-danger" : "md-badge-success"} md-num">${num(k.inventory_alert_total)} SKU</span>
							</button>
						</div>
					</div>
				</div>
				<div class="lg:col-span-7 md-card p-5 space-y-2">
					<div class="flex items-center justify-between gap-2">
						<div>
							<h3 class="text-base font-extrabold text-[#1B2A4A] m-0">Doanh thu &amp; Lợi nhuận gộp theo kỳ (đ)</h3>
							<p class="text-xs text-[#5A657C] m-0">Cột Navy: Doanh thu thuần · Đường Terracotta: Lợi nhuận gộp</p>
						</div>
						<button type="button" class="text-xs font-bold text-[#1B2A4A] underline" data-jump-sec="finance">Báo cáo P&amp;L →</button>
					</div>
					<div id="chart-rev-profit"></div>
				</div>
			</div>

			<!-- HÀNG 3: BẢNG ĐƠN HÀNG ĐA KÊNH GẦN ĐÂY + PHỄU TRẠNG THÁI ĐƠN -->
			<div class="grid grid-cols-1 lg:grid-cols-12 gap-5">
				<div class="lg:col-span-8 md-card p-5 space-y-3">
					<div class="flex items-center justify-between gap-2">
						<div>
							<h3 class="text-base font-extrabold text-[#1B2A4A] m-0">Đơn hàng đa kênh gần đây</h3>
							<p class="text-xs text-[#5A657C] m-0">Đồng bộ đơn POS tại quầy &amp; Online Webshop</p>
						</div>
						<button type="button" class="text-xs font-bold text-[#1B2A4A] underline" data-jump-sec="sales">Xem tất cả đơn →</button>
					</div>
					<div class="md-table-wrap">
						<table class="md-table">
							<thead>
								<tr><th>Mã đơn</th><th>Ngày</th><th>Kênh</th><th>Khách hàng</th><th>Chi nhánh</th><th>Trạng thái</th><th class="text-right">Tổng tiền</th></tr>
							</thead>
							<tbody>
								${!recentOrders.length
									? '<tr><td colspan="7" class="text-center py-6 text-[#5A657C]">Chưa có đơn hàng trong bộ lọc hiện tại.</td></tr>'
									: recentOrders.map((o) => `<tr>
										<td class="font-bold text-[#1B2A4A] md-num">${esc(o.name)}</td>
										<td class="text-[#5A657C] md-num">${esc(o.date)}</td>
										<td><span class="md-badge ${o.channel === "Online" ? "md-badge-terracotta" : "md-badge-navy"}">${esc(o.channel)}</span></td>
										<td class="font-semibold">${esc(o.customer_name)}</td>
										<td class="text-[#5A657C]">${esc(o.store_name)}</td>
										<td>${statusBadgeHtml(o.status)}</td>
										<td class="text-right font-extrabold md-num">${money(o.grand_total)}</td>
									</tr>`).join("")}
							</tbody>
						</table>
					</div>
				</div>
				<div class="lg:col-span-4 md-card p-5 space-y-3">
					<div>
						<h3 class="text-base font-extrabold text-[#1B2A4A] m-0">Phễu trạng thái đơn hàng</h3>
						<p class="text-xs text-[#5A657C] m-0">Phân bổ ${num(totalOpOrders)} đơn trong kỳ lọc</p>
					</div>
					<div class="space-y-3 pt-1">
						${funnelRows.map((fr) => {
							const pct = Math.round((Number(fr.count || 0) / totalOpOrders) * 100);
							return `<button type="button" data-drilldown="${esc(fr.metric)}" class="w-full text-left space-y-1.5 hover:opacity-90">
								<div class="flex items-center justify-between text-xs">
									<span class="font-bold text-[#1B2A4A]">${esc(fr.label)}</span>
									<span class="md-badge ${fr.badge} md-num">${num(fr.count)} (${pct}%)</span>
								</div>
								<div class="md-progress"><div class="md-progress-fill ${fr.cls}" style="width:${Math.max(4, pct)}%"></div></div>
							</button>`;
						}).join("")}
					</div>
				</div>
			</div>

			<!-- HÀNG 4: DONUT CƠ CẤU KÊNH + BẢNG HIỆU SUẤT CHI NHÁNH & ĐỐI SOÁT CUỐI NGÀY -->
			<div class="grid grid-cols-1 lg:grid-cols-12 gap-5">
				<div class="lg:col-span-4 md-card p-5 space-y-2">
					<div><h3 class="text-base font-extrabold text-[#1B2A4A] m-0">Cơ cấu kênh POS vs Online (đ)</h3><p class="text-xs text-[#5A657C] m-0">Tỷ trọng đóng góp doanh thu theo kênh</p></div>
					<div id="chart-pos-online"></div>
				</div>
				<div class="lg:col-span-8 md-card p-5 space-y-3">
					<div class="flex flex-wrap items-center justify-between gap-2">
						<div>
							<h3 class="text-base font-extrabold text-[#1B2A4A] m-0">Hiệu suất chi nhánh &amp; Đối soát cuối ngày</h3>
							<p class="text-xs text-[#5A657C] m-0">COD đang giữ: <b class="text-[#C86446] md-num">${money(k.cod_held_amount)}</b> · Chờ duyệt nộp: <b class="text-[#1B2A4A] md-num">${money(k.cod_pending_verification)}</b></p>
						</div>
						<button type="button" class="text-xs font-bold text-[#1B2A4A] underline" data-jump-sec="reports">Xuất báo cáo Excel/PDF →</button>
					</div>
					<div class="md-table-wrap">
						<table class="md-table">
							<thead>
								<tr>
									<th>Chi nhánh</th><th class="text-right">POS (đ)</th><th class="text-right">Online (đ)</th>
									<th class="text-right">Tổng DT (đ)</th><th class="text-right">Lợi nhuận gộp</th>
									<th class="text-right">Biên LN</th><th class="text-right">Đơn hàng</th><th class="text-right">Tăng trưởng</th>
								</tr>
							</thead>
							<tbody>
								${stores.map((s) => `<tr>
									<td class="font-bold text-[#1B2A4A]">${esc(s.store_name)}</td>
									<td class="text-right md-num">${money(s.pos_revenue)}</td>
									<td class="text-right md-num">${money(s.web_revenue)}</td>
									<td class="text-right font-extrabold md-num">${money(s.revenue)}</td>
									<td class="text-right font-bold text-[#2E7D5B] md-num">${money(s.profit)}</td>
									<td class="text-right md-num">${s.margin}%</td>
									<td class="text-right md-num">${num(s.orders)}</td>
									<td class="text-right">${growthBadge(s.growth_pct)}</td>
								</tr>`).join("")}
							</tbody>
						</table>
					</div>
				</div>
			</div>

			<!-- CHI TIẾT 4 NHÓM KPI CHUYÊN SÂU -->
			<div class="space-y-2.5">
				<div class="flex items-center justify-between">
					<h2 class="text-base font-extrabold text-[#1B2A4A] uppercase tracking-wide m-0">Chi tiết Tài chính &amp; Kho vận</h2>
					<span class="text-xs text-[#5A657C]">Nhấn vào từng thẻ KPI để mở bảng chứng từ đối chiếu</span>
				</div>
				<div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3.5">
					${kpiCard({ title: "Giá vốn hàng bán (COGS)", valueText: money(k.cogs), prevText: money(pk.cogs), growth: k.cogs_growth_pct, hint: "Stock Ledger Entry & giá vốn bình quân", metric: "cogs", tone: "border-l-[#8A94A6]" })}
					${kpiCard({ title: "Chi phí vận hành", valueText: money(k.operating_expenses), prevText: money(pk.operating_expenses), growth: k.opex_growth_pct, hint: "Tổng chi phí hạch toán GL", metric: "operating_expenses", tone: "border-l-[#C98A2E]" })}
					${kpiCard({ title: "Lợi nhuận ròng", valueText: money(k.net_profit), prevText: money(pk.net_profit), growth: k.profit_growth_pct, hint: `Biên ròng: ${k.net_margin_pct || 0}%`, metric: "net_profit", tone: "border-l-[#2E7D5B]", valTone: k.net_profit >= 0 ? "text-[#2E7D5B]" : "text-[#C24141]" })}
					${kpiCard({ title: "Tổng số lượng tồn kho", valueText: `${num(k.inventory_qty)} SP`, hint: whList.map((w) => `${w.label}: ${num(w.total_qty)}`).join(" · ") || "Toàn bộ kho", metric: "inventory_qty", tone: "border-l-[#1B2A4A]" })}
					${kpiCard({ title: "Giá trị tồn kho (vốn)", valueText: money(k.inventory_value), hint: `Sắp hết: ${num(k.low_stock_count)} · Hết: ${num(k.out_of_stock_count)}`, metric: "inventory_value", tone: "border-l-[#C86446]" })}
				</div>
			</div>

			<!-- BIỂU ĐỒ CHUYÊN SÂU MỞ RỘNG -->
			<div class="grid grid-cols-1 lg:grid-cols-12 gap-5">
				<div class="lg:col-span-6 md-card p-5 space-y-2">
					<div class="flex items-center justify-between gap-2">
						<div><h3 class="text-base font-extrabold text-[#1B2A4A] m-0">Doanh thu theo thời gian POS / Online (đ)</h3><p class="text-xs text-[#5A657C] m-0">Xếp chồng theo ngày</p></div>
						<button type="button" class="text-xs font-bold text-[#1B2A4A] underline" data-jump-sec="sales">Bảng đơn hàng →</button>
					</div>
					<div id="chart-rev-time"></div>
				</div>
				<div class="lg:col-span-6 md-card p-5 space-y-2">
					<div class="flex items-center justify-between gap-2">
						<div><h3 class="text-base font-extrabold text-[#1B2A4A] m-0">Doanh thu &amp; Lợi nhuận theo chi nhánh (đ)</h3><p class="text-xs text-[#5A657C] m-0">So sánh POS, Online và Lợi nhuận gộp</p></div>
						<button type="button" class="text-xs font-bold text-[#1B2A4A] underline" data-jump-sec="branches">Chi tiết chi nhánh →</button>
					</div>
					<div id="chart-branch-rev"></div>
				</div>

				<div class="lg:col-span-6 md-card p-5 space-y-2">
					<div class="flex items-center justify-between gap-2">
						<div><h3 class="text-base font-extrabold text-[#1B2A4A] m-0">Lợi nhuận &amp; Chi phí (đ)</h3><p class="text-xs text-[#5A657C] m-0">Doanh thu thuần, COGS, Chi phí GL &amp; Lãi ròng</p></div>
						<button type="button" class="text-xs font-bold text-[#1B2A4A] underline" data-jump-sec="finance">Báo cáo P&amp;L →</button>
					</div>
					<div id="chart-profit-cost"></div>
				</div>
				<div class="lg:col-span-6 md-card p-5 space-y-2">
					<div class="flex items-center justify-between gap-2">
						<div><h3 class="text-base font-extrabold text-[#1B2A4A] m-0">Biểu đồ Nhập – Xuất – Tồn kho (SP)</h3><p class="text-xs text-[#5A657C] m-0">Biến động nhập xuất thực tế từ Stock Ledger Entry</p></div>
						<button type="button" class="text-xs font-bold text-[#1B2A4A] underline" data-jump-sec="inventory">Bảng tồn kho →</button>
					</div>
					<div id="chart-inv-inout"></div>
				</div>

				<div class="lg:col-span-6 md-card p-5 space-y-2">
					<div class="flex flex-wrap items-center justify-between gap-2">
						<div><h3 class="text-base font-extrabold text-[#1B2A4A] m-0">Top sản phẩm bán chạy</h3><p class="text-xs text-[#5A657C] m-0">Xếp hạng theo doanh thu, số lượng hoặc lợi nhuận</p></div>
						<div class="flex gap-1.5">
							<button type="button" data-top-metric="by_revenue" class="adm-top-btn cs-btn cs-btn-sm ${state.topMetric === "by_revenue" ? "cs-btn-primary" : "cs-btn-outline"}">Doanh thu</button>
							<button type="button" data-top-metric="by_quantity" class="adm-top-btn cs-btn cs-btn-sm ${state.topMetric === "by_quantity" ? "cs-btn-primary" : "cs-btn-outline"}">Số lượng</button>
							<button type="button" data-top-metric="by_profit" class="adm-top-btn cs-btn cs-btn-sm ${state.topMetric === "by_profit" ? "cs-btn-primary" : "cs-btn-outline"}">Lợi nhuận</button>
						</div>
					</div>
					<div id="chart-top-selling"></div>
				</div>
				<div class="lg:col-span-6 md-card p-5 space-y-2">
					<div class="flex items-center justify-between gap-2">
						<div><h3 class="text-base font-extrabold text-[#1B2A4A] m-0">Top sản phẩm tồn lâu (ngày chưa xuất)</h3><p class="text-xs text-[#5A657C] m-0">SKU tồn >= 30 ngày cần xả hàng / luân chuyển</p></div>
						<button type="button" class="text-xs font-bold text-[#1B2A4A] underline" data-drilldown="slow_moving">Bảng chi tiết →</button>
					</div>
					<div id="chart-slow-moving"></div>
				</div>

				<div class="lg:col-span-6 md-card p-5 space-y-2">
					<div class="flex items-center justify-between gap-2">
						<div><h3 class="text-base font-extrabold text-[#1B2A4A] m-0">Hiệu quả Khuyến mãi &amp; Coupon (đ)</h3><p class="text-xs text-[#5A657C] m-0">Doanh thu phát sinh so với giá trị giảm giá</p></div>
						<button type="button" class="text-xs font-bold text-[#1B2A4A] underline" data-jump-sec="sales">Quản lý mã ưu đãi →</button>
					</div>
					<div id="chart-promo-effect"></div>
				</div>
				<div class="lg:col-span-6 md-card p-5 space-y-2">
					<div class="flex items-center justify-between gap-2">
						<div><h3 class="text-base font-extrabold text-[#1B2A4A] m-0">Hiệu quả Nhà cung cấp &amp; Nhân viên</h3><p class="text-xs text-[#5A657C] m-0">Nhập hàng NCC vs công nợ phải trả</p></div>
						<button type="button" class="text-xs font-bold text-[#1B2A4A] underline" data-jump-sec="suppliers">Quản lý NCC →</button>
					</div>
					<div id="chart-supplier-effect"></div>
				</div>
				<div class="lg:col-span-12 md-card p-5 space-y-2">
					<div><h3 class="text-base font-extrabold text-[#1B2A4A] m-0">Hiệu suất bán hàng theo nhân viên (đ)</h3><p class="text-xs text-[#5A657C] m-0">Tổng hợp doanh thu POS tại quầy &amp; xử lý đơn Online</p></div>
					<div id="chart-staff-perf"></div>
				</div>
			</div>
		`);

		// Render charts using MODAURA palette
		const trend = d.trend || {};
		ModauraCharts.renderComboBarLineChart("chart-rev-profit", {
			labels: trend.labels || [],
			barName: "Doanh thu thuần",
			lineName: "Lợi nhuận gộp",
			barColor: "#1B2A4A",
			lineColor: "#C86446",
			barValues: trend.revenue || [],
			lineValues: trend.profit || [],
			unit: "đ",
		});

		ModauraCharts.renderStackedBarChart("chart-rev-time", {
			labels: trend.labels || [],
			series: [
				{ name: "POS tại quầy", color: "#1B2A4A", values: trend.pos || [] },
				{ name: "Online", color: "#C86446", values: trend.web || [] },
			],
			unit: "đ",
		});

		ModauraCharts.renderDonutChart("chart-pos-online", {
			segments: [
				{ label: "POS tại quầy", value: k.pos_revenue || 0, color: "#1B2A4A" },
				{ label: "Online", value: k.web_revenue || 0, color: "#C86446" },
			],
			unit: "đ",
			centerLabel: "Doanh thu",
		});

		const activeBranches = stores.filter((s) => s.store_id !== "__unassigned__");
		ModauraCharts.renderGroupedBarChart("chart-branch-rev", {
			labels: activeBranches.map((s) => s.store_name.replace(/^ClothShop\s+/i, "")),
			series: [
				{ name: "POS", color: "#1B2A4A", values: activeBranches.map((s) => s.pos_revenue) },
				{ name: "Online", color: "#C86446", values: activeBranches.map((s) => s.web_revenue) },
				{ name: "Lợi nhuận gộp", color: "#2E7D5B", values: activeBranches.map((s) => s.profit) },
			],
			unit: "đ",
		});

		ModauraCharts.renderGroupedBarChart("chart-profit-cost", {
			labels: trend.labels || [],
			series: [
				{ name: "Doanh thu thuần", color: "#1B2A4A", values: trend.revenue || [] },
				{ name: "Giá vốn (COGS)", color: "#8A94A6", values: trend.cogs || [] },
				{ name: "Chi phí GL", color: "#C98A2E", values: trend.operating_expenses || [] },
				{ name: "Lợi nhuận ròng", color: "#2E7D5B", values: trend.net_profit || [] },
			],
			unit: "đ",
		});

		const invT = d.inventory_trend || {};
		ModauraCharts.renderGroupedBarChart("chart-inv-inout", {
			labels: invT.labels || [],
			series: [
				{ name: "Nhập kho (SL)", color: "#2E7D5B", values: invT.qty_in || [] },
				{ name: "Xuất kho (SL)", color: "#C86446", values: invT.qty_out || [] },
			],
			unit: "SP",
			emptyText: "Chưa có biến động nhập/xuất kho trong kỳ đã chọn.",
		});

		const metricKey = state.topMetric === "by_quantity" ? "sold_qty" : (state.topMetric === "by_profit" ? "profit" : "revenue");
		const metricUnit = state.topMetric === "by_quantity" ? "SP" : "đ";
		ModauraCharts.renderHorizontalBarChart("chart-top-selling", {
			rows: topList.slice(0, 8).map((p) => ({
				label: `${p.item_name} (${p.item_code})`,
				sub: `${p.item_group} · SL ${num(p.sold_qty)} · Biên LN ${p.margin}%`,
				value: p[metricKey] || 0,
			})),
			unit: metricUnit,
			color: "#1B2A4A",
		});

		const slow = d.top_slow_moving || [];
		ModauraCharts.renderHorizontalBarChart("chart-slow-moving", {
			rows: slow.slice(0, 8).map((s) => ({
				label: `${s.item_name} (${s.store_name})`,
				sub: `Tồn ${num(s.actual_qty)} SP · Giá trị ${money(s.stock_value)}`,
				value: s.idle_days || 0,
				color: "#C98A2E",
			})),
			unit: "ngày",
			emptyText: "Không có sản phẩm tồn kho >= 30 ngày.",
		});

		const promos = d.promotion_chart || [];
		ModauraCharts.renderGroupedBarChart("chart-promo-effect", {
			labels: promos.map((p) => p.code),
			series: [
				{ name: "Doanh thu phát sinh", color: "#1B2A4A", values: promos.map((p) => p.revenue) },
				{ name: "Giá trị giảm giá", color: "#C86446", values: promos.map((p) => p.discount_amount) },
			],
			unit: "đ",
			emptyText: "Chưa phát sinh đơn áp dụng mã khuyến mãi trong kỳ.",
		});

		const sups = d.supplier_chart || [];
		ModauraCharts.renderGroupedBarChart("chart-supplier-effect", {
			labels: sups.map((s) => s.supplier_name),
			series: [
				{ name: "Giá trị nhập hàng", color: "#2E7D5B", values: sups.map((s) => s.purchase_value) },
				{ name: "Công nợ phải trả", color: "#C24141", values: sups.map((s) => s.payable_amount) },
			],
			unit: "đ",
		});

		const staff = d.staff_performance || [];
		ModauraCharts.renderHorizontalBarChart("chart-staff-perf", {
			rows: staff.slice(0, 8).map((st) => ({
				label: st.full_name,
				sub: `POS: ${st.pos_orders} đơn · Online: ${st.online_orders} đơn · AOV ${money(st.aov)}`,
				value: st.revenue,
				color: "#3B6B9B",
			})),
			unit: "đ",
		});
	}

	// =========================================================================
	// 2. RENDER KINH DOANH (Đơn hàng, Khách hàng thực tế, Khuyến mãi đồng bộ)
	// =========================================================================
	function renderSales(d) {
		const orders = d.orders || [];
		const rawCust = d.customers || [];
		const qCust = state.custSearch.trim().toLowerCase();
		const customers = rawCust.filter(
			(c) => !qCust || (c.customer_name || "").toLowerCase().includes(qCust) || (c.mobile_no || "").toLowerCase().includes(qCust)
		);
		const rules = (d.pricing_rules || []).filter((r) => {
			if (state.promoKind !== "all" && r.promo_kind !== state.promoKind) return false;
			if (state.promoChannel !== "all" && r.apply_channel !== "Tất cả kênh" && r.apply_channel !== state.promoChannel) return false;
			if (state.promoSearch && !r.title.toLowerCase().includes(state.promoSearch.toLowerCase())) return false;
			return true;
		});
		const coupons = (d.coupons || []).filter((c) => {
			if (state.promoKind !== "all" && c.promo_kind !== state.promoKind) return false;
			if (state.promoChannel !== "all" && c.apply_channel !== "Tất cả kênh" && c.apply_channel !== state.promoChannel) return false;
			if (state.promoSearch && !c.coupon_code.toLowerCase().includes(state.promoSearch.toLowerCase()) && !c.coupon_name.toLowerCase().includes(state.promoSearch.toLowerCase())) return false;
			return true;
		});
		const ps = d.promo_summary || {};

		let bodyHtml = "";
		if (state.salesSubtab === "orders") {
			const pg = paginateArr(orders, state.salesPage, 15);
			bodyHtml = `
				<div class="flex flex-wrap items-center justify-between gap-3 mb-3">
					<div class="flex flex-wrap items-center gap-2">
						<input id="sales-search-inp" type="text" value="${esc(state.salesSearch)}" placeholder="Tìm mã đơn hoặc tên khách..."
							class="min-h-[42px] px-3 text-sm border border-[#D4C8B8] rounded-xl w-64">
						<select id="sales-channel-sel" class="min-h-[42px] px-3 text-sm border border-[#D4C8B8] rounded-xl bg-white">
							<option value="all" ${state.salesChannel === "all" ? "selected" : ""}>Tất cả kênh</option>
							<option value="online" ${state.salesChannel === "online" ? "selected" : ""}>Đơn Online</option>
							<option value="pos" ${state.salesChannel === "pos" ? "selected" : ""}>Bán tại quầy (POS)</option>
						</select>
						<button type="button" id="sales-filter-go" class="cs-btn cs-btn-sm cs-btn-primary">Lọc</button>
					</div>
					<a href="/pos-hub" class="cs-btn cs-btn-sm cs-btn-accent">Mở quầy bán hàng POS →</a>
				</div>
				<div class="overflow-x-auto">
					<table class="w-full text-sm">
						<thead>
							<tr class="border-b border-[#E5DDD2] text-left text-[#5A657C]">
								<th class="py-2">Mã chứng từ</th><th class="py-2">Ngày</th><th class="py-2">Kênh</th>
								<th class="py-2">Khách hàng</th><th class="py-2">Chi nhánh</th><th class="py-2">Trạng thái</th><th class="py-2 text-right">Tổng tiền</th>
							</tr>
						</thead>
						<tbody>
							${!pg.items.length
								? '<tr><td colspan="7" class="py-6 text-center text-[#5A657C]">Không tìm thấy đơn hàng phù hợp.</td></tr>'
								: pg.items.map((o) => `<tr class="border-b border-[#E5DDD2]">
									<td class="py-2.5 font-bold text-[#1B2A4A]">${esc(o.name)}</td>
									<td class="py-2.5 text-[#5A657C]">${esc(o.date)}</td>
									<td class="py-2.5"><span class="px-2 py-0.5 rounded-full text-xs font-bold ${o.channel === "Online" ? "bg-[#FBF0EC] text-[#C86446]" : "bg-[#EEF4FA] text-[#1B2A4A]"}">${esc(o.channel)}</span></td>
									<td class="py-2.5 font-semibold">${esc(o.customer_name)}</td>
									<td class="py-2.5 text-[#5A657C]">${esc(o.store_name)}</td>
									<td class="py-2.5 font-semibold">${esc(o.status)}</td>
									<td class="py-2.5 text-right font-extrabold cs-num">${money(o.grand_total)}</td>
								</tr>`).join("")}
						</tbody>
					</table>
				</div>
				${pagerHtml("salesPage", pg)}`;
		} else if (state.salesSubtab === "customers") {
			const pg = paginateArr(customers, state.custPage, 15);
			bodyHtml = `
				<div class="flex flex-wrap items-center justify-between gap-2 mb-3">
					<input id="cust-search-inp" type="text" value="${esc(state.custSearch)}" placeholder="Tìm tên khách hoặc SĐT..." class="min-h-[42px] px-3 text-sm border border-[#D4C8B8] rounded-xl w-64">
					<span class="text-xs text-[#2E7D5B] font-bold bg-[#EBF5F0] px-3 py-1.5 rounded-full">Đã loại bỏ tài khoản nhân viên, shipper, kho &amp; quản trị nội bộ</span>
				</div>
				<div class="overflow-x-auto">
					<table class="w-full text-sm">
						<thead>
							<tr class="border-b border-[#E5DDD2] text-left text-[#5A657C]">
								<th class="py-2">Khách hàng</th><th class="py-2">SĐT</th><th class="py-2">Email</th><th class="py-2">Hạng</th>
								<th class="py-2 text-right">Điểm</th><th class="py-2 text-right">Số đơn</th><th class="py-2 text-right">Tổng chi tiêu</th><th class="py-2 text-right">Lịch sử</th>
							</tr>
						</thead>
						<tbody>
							${!pg.items.length ? '<tr><td colspan="8" class="py-6 text-center text-[#5A657C]">Không tìm thấy khách hàng.</td></tr>' :
							pg.items.map((c) => `<tr class="border-b border-[#E5DDD2]">
								<td class="py-2.5 font-bold">${esc(c.customer_name)}</td>
								<td class="py-2.5 text-[#5A657C]">${esc(c.mobile_no || "—")}</td>
								<td class="py-2.5 text-xs text-[#5A657C]">${esc(c.email_id || "—")}</td>
								<td class="py-2.5"><span class="px-2.5 py-0.5 rounded-full text-xs font-bold bg-[#FDF6E9] text-[#9A6418]">${esc(c.loyalty_tier)}</span></td>
								<td class="py-2.5 text-right font-bold cs-num">${num(c.loyalty_points)}</td>
								<td class="py-2.5 text-right cs-num">${num(c.orders_count)}</td>
								<td class="py-2.5 text-right font-extrabold text-[#2E7D5B] cs-num">${money(c.total_spent)}</td>
								<td class="py-2.5 text-right"><button type="button" class="adm-cust-history cs-btn cs-btn-sm cs-btn-outline" data-cust="${esc(c.name)}">Xem</button></td>
							</tr>`).join("")}
						</tbody>
					</table>
				</div>
				${pagerHtml("custPage", pg)}`;
		} else {
			bodyHtml = `
				<div class="grid grid-cols-2 lg:grid-cols-4 gap-3 mb-4">
					<div class="p-3.5 rounded-xl bg-[#FAF7F2] border border-[#E5DDD2]"><div class="text-xs font-bold text-[#5A657C]">Mã / Chương trình hoạt động</div><div class="text-xl font-extrabold text-[#1B2A4A] cs-num mt-0.5">${num(ps.active_coupons_count)} mã · ${num(ps.active_rules_count)} CT</div></div>
					<div class="p-3.5 rounded-xl bg-[#FAF7F2] border border-[#E5DDD2]"><div class="text-xs font-bold text-[#5A657C]">Tổng lượt sử dụng</div><div class="text-xl font-extrabold cs-num mt-0.5">${num(ps.total_uses)} lượt</div></div>
					<div class="p-3.5 rounded-xl bg-[#FAF7F2] border border-[#E5DDD2]"><div class="text-xs font-bold text-[#5A657C]">Tổng giá trị đã giảm</div><div class="text-xl font-extrabold text-[#C86446] cs-num mt-0.5">${money(ps.total_discount_value)}</div></div>
					<div class="p-3.5 rounded-xl bg-[#FAF7F2] border border-[#E5DDD2]"><div class="text-xs font-bold text-[#5A657C]">Doanh thu từ khuyến mãi</div><div class="text-xl font-extrabold text-[#2E7D5B] cs-num mt-0.5">${money(ps.attributed_revenue)}</div></div>
				</div>

				<div class="flex flex-wrap items-center justify-between gap-2 mb-4">
					<div class="flex flex-wrap items-center gap-2">
						<input id="promo-search-inp" type="text" value="${esc(state.promoSearch)}" placeholder="Tìm tên hoặc mã ưu đãi..." class="min-h-[40px] px-3 text-sm border border-[#D4C8B8] rounded-xl w-52">
						<select id="promo-kind-sel" class="min-h-[40px] px-3 text-sm border border-[#D4C8B8] rounded-xl bg-white">
							<option value="all" ${state.promoKind === "all" ? "selected" : ""}>Tất cả loại (Promotion/Coupon/Voucher)</option>
							<option value="Promotion" ${state.promoKind === "Promotion" ? "selected" : ""}>Promotion (Tự động)</option>
							<option value="Coupon" ${state.promoKind === "Coupon" ? "selected" : ""}>Coupon (Mã giảm giá)</option>
							<option value="Voucher" ${state.promoKind === "Voucher" ? "selected" : ""}>Voucher (Phiếu ưu đãi)</option>
						</select>
						<select id="promo-chan-sel" class="min-h-[40px] px-3 text-sm border border-[#D4C8B8] rounded-xl bg-white">
							<option value="all" ${state.promoChannel === "all" ? "selected" : ""}>Tất cả kênh</option>
							<option value="POS" ${state.promoChannel === "POS" ? "selected" : ""}>Chỉ POS</option>
							<option value="Online" ${state.promoChannel === "Online" ? "selected" : ""}>Chỉ Online</option>
						</select>
					</div>
					<button type="button" id="adm-new-promo-btn" class="cs-btn cs-btn-sm cs-btn-primary">+ Tạo Khuyến mãi / Mã ưu đãi</button>
				</div>

				<div class="grid grid-cols-1 lg:grid-cols-12 gap-5">
					<div class="lg:col-span-5 space-y-2.5">
						<h3 class="text-base font-extrabold m-0">Chương trình khuyến mãi (${rules.length})</h3>
						<div class="space-y-2 max-h-[460px] overflow-y-auto pr-1">
							${rules.map((r) => `<div class="p-3.5 rounded-xl border border-[#E5DDD2] flex items-center justify-between gap-3">
								<div class="min-w-0">
									<div class="font-bold text-[#1B2A4A] truncate">${esc(r.title)}</div>
									<div class="text-xs text-[#5A657C] mt-0.5">
										<span class="px-1.5 py-0.5 rounded bg-[#F2ECE3] font-bold">${esc(r.promo_kind)}</span>
										· <span class="font-semibold">${esc(r.apply_channel)}</span>
										· ${r.discount_percentage ? `Giảm ${r.discount_percentage}%` : `Giảm ${money(r.discount_amount)}`}
										· Min ${money(r.min_amt)}
									</div>
								</div>
								<button type="button" class="adm-toggle-rule cs-btn cs-btn-sm ${r.disable ? "cs-btn-outline text-[#2E7D5B]" : "cs-btn-outline text-[#C24141]"}" data-name="${esc(r.name)}" data-next="${r.disable ? 0 : 1}">
									${r.disable ? "Bật" : "Tắt"}
								</button>
							</div>`).join("")}
						</div>
					</div>
					<div class="lg:col-span-7 space-y-2.5">
						<h3 class="text-base font-extrabold m-0">Mã Coupon &amp; Voucher đồng bộ POS ↔ Website (${coupons.length})</h3>
						<div class="overflow-x-auto">
							<table class="w-full text-sm">
								<thead>
									<tr class="border-b border-[#E5DDD2] text-left text-[#5A657C]">
										<th class="py-2">Mã / Loại</th><th class="py-2">Kênh</th><th class="py-2 text-right">Lượt dùng</th>
										<th class="py-2 text-right">Đã giảm (đ)</th><th class="py-2 text-right">DT phát sinh</th><th class="py-2">Trạng thái</th><th class="py-2 text-right">Sửa</th>
									</tr>
								</thead>
								<tbody>
									${coupons.map((c) => `<tr class="border-b border-[#E5DDD2]">
										<td class="py-2.5"><div class="font-extrabold text-[#1B2A4A]">${esc(c.coupon_code)}</div><div class="text-xs text-[#5A657C]">${esc(c.promo_kind)} · ${esc(c.coupon_name)}</div></td>
										<td class="py-2.5 text-xs font-semibold">${esc(c.apply_channel)}</td>
										<td class="py-2.5 text-right cs-num">${c.used}/${c.maximum_use}<div class="text-[11px] text-[#5A657C]">POS ${c.pos_uses} · Web ${c.online_uses}</div></td>
										<td class="py-2.5 text-right font-bold text-[#C86446] cs-num">${money(c.total_discount_value)}</td>
										<td class="py-2.5 text-right font-bold text-[#2E7D5B] cs-num">${money(c.attributed_revenue)}</td>
										<td class="py-2.5"><span class="px-2 py-0.5 rounded-full text-xs font-bold ${c.is_active ? "bg-[#EBF5F0] text-[#2E7D5B]" : "bg-[#FCEEEE] text-[#C24141]"}">${esc(c.status_label)}</span></td>
										<td class="py-2.5 text-right"><button type="button" class="adm-edit-coupon cs-btn cs-btn-sm cs-btn-outline" data-code="${esc(c.coupon_code)}">Sửa</button></td>
									</tr>`).join("")}
								</tbody>
							</table>
						</div>
					</div>
				</div>`;
		}

		$("#panel-sales").html(`
			<div class="cs-card p-5 space-y-4">
				<div class="flex flex-wrap items-center justify-between gap-3">
					<div>
						<h2 class="text-xl font-extrabold m-0">Quản lý Kinh doanh</h2>
						<p class="text-sm text-[#5A657C] m-0">Đơn hàng đa kênh, khách hàng thực tế, và hệ thống khuyến mãi đồng bộ POS ↔ Website</p>
					</div>
					<div class="flex flex-wrap gap-2">
						<button type="button" data-sales-tab="orders" class="adm-sales-tab cs-btn cs-btn-sm ${state.salesSubtab === "orders" ? "cs-btn-primary" : "cs-btn-outline"}">Đơn hàng &amp; POS (${orders.length})</button>
						<button type="button" data-sales-tab="customers" class="adm-sales-tab cs-btn cs-btn-sm ${state.salesSubtab === "customers" ? "cs-btn-primary" : "cs-btn-outline"}">Khách hàng (${rawCust.length})</button>
						<button type="button" data-sales-tab="promos" class="adm-sales-tab cs-btn cs-btn-sm ${state.salesSubtab === "promos" ? "cs-btn-primary" : "cs-btn-outline"}">Khuyến mãi &amp; Coupon (${(d.coupons || []).length})</button>
					</div>
				</div>
				${bodyHtml}
			</div>
		`);
	}

	// =========================================================================
	// 3. RENDER SẢN PHẨM
	// =========================================================================
	function renderProducts(d) {
		const s = d.summary || {};
		const items = d.items || [];
		const groups = d.item_groups || [];
		const pg = paginateArr(items, state.productPage, 20);
		$("#panel-products").html(`
			<div class="grid grid-cols-1 sm:grid-cols-3 gap-4">
				<div class="cs-card p-4"><div class="text-sm font-bold text-[#5A657C]">Mẫu sản phẩm</div><div class="text-2xl font-extrabold cs-num mt-1">${num(s.total_templates)}</div></div>
				<div class="cs-card p-4"><div class="text-sm font-bold text-[#5A657C]">Tổng biến thể (SKU)</div><div class="text-2xl font-extrabold text-[#1B2A4A] cs-num mt-1">${num(s.total_skus)}</div></div>
				<div class="cs-card p-4"><div class="text-sm font-bold text-[#5A657C]">Biên lợi nhuận TB</div><div class="text-2xl font-extrabold text-[#2E7D5B] cs-num mt-1">${s.avg_margin || 0}%</div></div>
			</div>
			<div class="cs-card p-5 space-y-4">
				<div class="flex flex-wrap items-center justify-between gap-3">
					<h2 class="text-xl font-extrabold m-0">Danh mục SKU, Giá vốn &amp; Giá bán</h2>
					<div class="flex flex-wrap gap-2">
						<input id="prod-search-inp" type="text" value="${esc(state.productSearch)}" placeholder="Tìm mã SKU / tên SP..."
							class="min-h-[42px] px-3 text-sm border border-[#D4C8B8] rounded-xl w-56">
						<select id="prod-group-sel" class="min-h-[42px] px-3 text-sm border border-[#D4C8B8] rounded-xl bg-white">
							<option value="">Tất cả nhóm hàng</option>
							${groups.map((g) => `<option value="${esc(g)}" ${state.productGroup === g ? "selected" : ""}>${esc(g)}</option>`).join("")}
						</select>
						<button type="button" id="prod-filter-go" class="cs-btn cs-btn-sm cs-btn-primary">Tìm</button>
					</div>
				</div>
				<div class="overflow-x-auto">
					<table class="w-full text-sm">
						<thead>
							<tr class="border-b border-[#E5DDD2] text-left text-[#5A657C]">
								<th class="py-2">Sản phẩm</th><th class="py-2">Nhóm</th><th class="py-2">Màu / Size</th>
								<th class="py-2 text-right">Tồn kho</th><th class="py-2 text-right">Giá vốn</th>
								<th class="py-2 text-right">Giá bán</th><th class="py-2 text-right">Biên LN</th><th class="py-2 text-right">Thao tác</th>
							</tr>
						</thead>
						<tbody>
							${!pg.items.length ? '<tr><td colspan="8" class="py-6 text-center text-[#5A657C]">Không tìm thấy sản phẩm.</td></tr>' :
							pg.items.map((it) => `<tr class="border-b border-[#E5DDD2]">
								<td class="py-2.5 flex items-center gap-2.5">
									<img src="${esc(it.image)}" alt="" class="w-10 h-10 rounded-lg object-cover border border-[#E5DDD2] shrink-0">
									<div><div class="font-bold text-[#1B2A4A]">${esc(it.item_name)}</div><div class="text-xs text-[#5A657C]">${esc(it.item_code)}</div></div>
								</td>
								<td class="py-2.5 text-[#5A657C]">${esc(it.item_group)}</td>
								<td class="py-2.5">${esc([it.color, it.size].filter(Boolean).join(" / ") || "—")}</td>
								<td class="py-2.5 text-right font-bold cs-num">${num(it.stock_qty)}</td>
								<td class="py-2.5 text-right text-[#5A657C] cs-num">${money(it.cost_rate)}</td>
								<td class="py-2.5 text-right font-extrabold text-[#1B2A4A] cs-num">${money(it.selling_price)}</td>
								<td class="py-2.5 text-right font-bold ${it.margin_pct >= 30 ? "text-[#2E7D5B]" : "text-[#C86446]"} cs-num">${it.margin_pct}%</td>
								<td class="py-2.5 text-right">
									<button type="button" class="adm-edit-price cs-btn cs-btn-sm cs-btn-outline" data-code="${esc(it.item_code)}" data-name="${esc(it.item_name)}" data-price="${it.selling_price}">Sửa giá</button>
								</td>
							</tr>`).join("")}
						</tbody>
					</table>
				</div>
				${pagerHtml("productPage", pg)}
			</div>
		`);
	}

	// =========================================================================
	// 4. RENDER YÊU CẦU CHUYỂN HÀNG (TRANSFER PLAN + LỊCH SỬ STOCK ENTRY)
	// =========================================================================
	function renderTransfers() {
		const tab = state.transferTab || "plans";
		const plans = state.cache.transferPlans || [];
		const entries = state.cache.transfers || [];
		const planLabels = ["Chờ duyệt (Nháp)", "Đã chuyển kho", "Đã hủy"];
		const entryLabels = ["Nháp", "Đã ghi sổ", "Đã hủy"];
		const tones = ["warning", "success", "danger"];
		const query = (state.transferSearch || "").trim().toLowerCase();
		const status = state.transferStatus || "";

		const tabBar = `
			<div class="flex flex-wrap items-center justify-between gap-3">
				<div>
					<h2 class="text-xl font-extrabold m-0">Yêu cầu chuyển hàng</h2>
					<p class="md-kpi-meta mt-1">Lập đề xuất điều chuyển từ Kho trung tâm về các chi nhánh, chỉnh sửa số lượng, duyệt &amp; ghi sổ chuyển kho</p>
				</div>
				<div class="flex flex-wrap gap-2">
					<button type="button" id="trf-create-btn" class="md-btn md-btn-primary">+ Tạo đề xuất chuyển hàng</button>
				</div>
			</div>
			<div class="flex flex-wrap gap-2">
				<button type="button" class="trf-subtab md-btn md-btn-sm ${tab === "plans" ? "md-btn-primary" : "md-btn-secondary"}" data-trf-tab="plans">Kế hoạch chuyển hàng (${plans.length})</button>
				<button type="button" class="trf-subtab md-btn md-btn-sm ${tab === "entries" ? "md-btn-primary" : "md-btn-secondary"}" data-trf-tab="entries">Lịch sử phiếu kho (${entries.length})</button>
			</div>`;

		if (tab === "plans") {
			const matches = plans.filter((p) => {
				if (status && String(p.status) !== status) return false;
				return !query || p.name.toLowerCase().includes(query)
					|| (p.stock_entry || "").toLowerCase().includes(query)
					|| (p.source_purchase_plan || "").toLowerCase().includes(query)
					|| p.lines.some((l) => [l.code, l.item_name, l.to_label, l.batch_no].join(" ").toLowerCase().includes(query));
			});
			const pg = paginateArr(matches, state.transferPage, 10);
			const stats = [
				["Tổng kế hoạch", plans.length],
				["Chờ duyệt", plans.filter((p) => p.status === 0).length],
				["Đã chuyển kho", plans.filter((p) => p.status === 1).length],
				["Đã hủy", plans.filter((p) => p.status === 2).length],
			];
			const openPlan = state.selectedTransferPlan ? plans.find((p) => p.name === state.selectedTransferPlan) : null;

			$("#panel-stock-entry").html(`
				${tabBar}
				<div class="grid grid-cols-2 lg:grid-cols-4 gap-4">
					${stats.map(([label, count]) => `<div class="md-kpi-card">
						<span class="md-kpi-label">${label}</span><strong class="md-kpi-value">${num(count)}</strong>
					</div>`).join("")}
				</div>
				<div class="md-card p-4 sm:p-5 space-y-4">
					<form id="transfer-filters" class="flex flex-wrap gap-3">
						<input class="md-input flex-1 min-w-0 w-full" type="search" name="search" aria-label="Tìm kế hoạch chuyển hàng" placeholder="Mã phiếu TRF, SKU, sản phẩm, chi nhánh nhận hoặc mã phiếu kho">
						<select class="md-select" name="status" aria-label="Trạng thái kế hoạch">
							<option value="">Tất cả trạng thái</option>
							${planLabels.map((label, i) => `<option value="${i}">${label}</option>`).join("")}
						</select>
						<button class="md-btn md-btn-primary" type="submit">Tìm kiếm</button>
						<button class="md-btn md-btn-secondary" type="reset">Xóa lọc</button>
					</form>
					<div class="md-table-wrap">
						<table class="md-table">
							<thead>
								<tr>
									<th>Mã kế hoạch</th>
									<th>Ngày lập</th>
									<th>Kho xuất</th>
									<th>Chi nhánh nhận</th>
									<th class="text-right">SL chuyển</th>
									<th>Phiếu kho</th>
									<th>Trạng thái</th>
								</tr>
							</thead>
							<tbody>
								${pg.items.map((p) => `<tr class="${state.selectedTransferPlan === p.name ? "bg-[#FAF7F2]" : ""}">
									<td><button type="button" class="trf-plan-open font-bold underline underline-offset-4 whitespace-nowrap text-[#1B2A4A]" data-plan="${esc(p.name)}">${esc(p.name)}</button></td>
									<td class="whitespace-nowrap">${esc(p.date)}</td>
									<td>${esc(p.central_label)}</td>
									<td>${esc((p.target_labels || []).join(", ") || "—")}</td>
									<td class="text-right font-bold tabular-nums">${num(p.total_qty)} SP <span class="md-kpi-meta">(${p.sku_count} SKU)</span></td>
									<td class="whitespace-nowrap text-xs">${p.stock_entry ? `<span class="font-bold text-[#1B2A4A]">${esc(p.stock_entry)}</span>` : "—"}</td>
									<td><span class="md-badge md-badge-${tones[p.status]}">${planLabels[p.status]}</span></td>
								</tr>`).join("") || '<tr><td colspan="7" class="text-center py-6 text-[#5A657C]">Không có kế hoạch chuyển hàng phù hợp.</td></tr>'}
							</tbody>
						</table>
					</div>
					${pagerHtml("transferPage", pg)}

					${openPlan ? (() => {
						const editable = openPlan.status === 0;
						return `<div class="md-card-subtle p-4 space-y-4">
							<div class="flex flex-wrap justify-between items-start gap-3 pb-3 border-b border-[#E5DDD2]">
								<div class="space-y-1">
									<div class="flex flex-wrap items-center gap-2">
										<strong class="text-base text-[#1B2A4A]">${esc(openPlan.name)}</strong>
										<span class="md-badge md-badge-${tones[openPlan.status]}">${planLabels[openPlan.status]}</span>
										<span class="text-xs text-[#5A657C]">${openPlan.lines.length} dòng điều chuyển</span>
									</div>
									<div class="text-xs text-[#5A657C] flex flex-wrap gap-x-4 gap-y-1">
										<span>Ngày: <b>${esc(openPlan.date)}</b></span>
										<span>Kho xuất: <b>${esc(openPlan.central_label)}</b></span>
										${openPlan.coverage_days ? `<span>Phủ tồn: <b>${openPlan.coverage_days} ngày</b></span>` : ""}
										${openPlan.source_purchase_plan ? `<span>Kế hoạch mua: <b>${esc(openPlan.source_purchase_plan)}</b></span>` : ""}
										${openPlan.stock_entry ? `<span>Phiếu kho: <b>${esc(openPlan.stock_entry)}</b></span>` : ""}
										<span>Tổng SL chuyển: <b id="trf-detail-total" class="text-[#1B2A4A]">${num(openPlan.total_qty)} SP</b></span>
									</div>
								</div>
								<div class="flex flex-wrap gap-2">
									${editable ? `
										<button type="button" id="trf-save-qty" class="md-btn md-btn-sm md-btn-secondary" data-plan="${esc(openPlan.name)}">Lưu số lượng</button>
										<button type="button" id="trf-submit" class="md-btn md-btn-sm md-btn-success" data-plan="${esc(openPlan.name)}">Duyệt &amp; chuyển kho</button>
										<button type="button" id="trf-cancel" class="md-btn md-btn-sm md-btn-danger-outline" data-plan="${esc(openPlan.name)}" data-docstatus="0">Xóa nháp</button>
									` : ""}
									${openPlan.status === 1 ? `
										<button type="button" id="trf-cancel" class="md-btn md-btn-sm md-btn-danger-outline" data-plan="${esc(openPlan.name)}" data-docstatus="1">Hủy phiếu chuyển</button>
									` : ""}
									<button type="button" id="trf-detail-close" class="md-btn md-btn-sm md-btn-secondary">Đóng chi tiết</button>
								</div>
							</div>
							<div class="md-table-wrap max-h-[420px]">
								<table class="md-table">
									<thead>
										<tr>
											<th>Sản phẩm</th>
											<th>Chi nhánh nhận</th>
											<th class="text-right">Tồn CN</th>
											<th class="text-right">Mục tiêu</th>
											<th class="text-right">Đề xuất</th>
											<th class="text-right">SL chuyển</th>
										</tr>
									</thead>
									<tbody>
										${openPlan.lines.map((l) => `<tr>
											<td>
												<div class="font-bold text-[#1B2A4A]">${esc(l.item_name)}</div>
												<div class="md-kpi-meta">${esc(l.code)}${l.batch_no ? ` · Lô: ${esc(l.batch_no)}` : ""}${l.reason ? ` · ${esc(l.reason)}` : ""}</div>
											</td>
											<td>
												<div class="font-semibold">${esc(l.to_label)}</div>
												${l.distance_km != null ? `<div class="md-kpi-meta">~${l.distance_km} km</div>` : ""}
											</td>
											<td class="text-right tabular-nums">${num(l.current_qty)}</td>
											<td class="text-right tabular-nums">${num(l.target_qty)}</td>
											<td class="text-right tabular-nums">${num(l.suggested_qty)}</td>
											<td class="text-right tabular-nums">
												${editable
													? `<input type="number" min="0" step="1" class="trf-qty-inp md-input w-20 text-right tabular-nums" data-row="${esc(l.name)}" value="${Number(l.transfer_qty || 0)}" aria-label="SL chuyển ${esc(l.code)}">`
													: `<b>${num(l.transfer_qty)}</b>`}
											</td>
										</tr>`).join("")}
									</tbody>
								</table>
							</div>
						</div>`;
					})() : ""}
				</div>`);
		} else {
			const matches = entries.filter((r) => {
				if (status && String(r.status) !== status) return false;
				return !query || r.name.toLowerCase().includes(query) || r.lines.some((l) =>
					[l.code, l.name, l.source, l.target].join(" ").toLowerCase().includes(query));
			});
			const pg = paginateArr(matches, state.transferPage, 10);
			const warehouses = (r, key) => [...new Set(r.lines.map((l) => l[key]).filter(Boolean))].join(", ") || "—";
			const stats = [["Tổng phiếu kho", entries.length], ...entryLabels.map((label, i) => [label, entries.filter((r) => r.status === i).length])];
			$("#panel-stock-entry").html(`
				${tabBar}
				<div class="grid grid-cols-2 lg:grid-cols-4 gap-4">
					${stats.map(([label, count]) => `<div class="md-kpi-card">
						<span class="md-kpi-label">${label}</span><strong class="md-kpi-value">${num(count)}</strong>
					</div>`).join("")}
				</div>
				<div class="md-card p-4 sm:p-5 space-y-4">
					<form id="transfer-filters" class="flex flex-wrap gap-3">
						<input class="md-input flex-1 min-w-0 w-full" type="search" name="search" aria-label="Tìm phiếu chuyển kho" placeholder="Mã phiếu kho, SKU, sản phẩm hoặc kho">
						<select class="md-select" name="status" aria-label="Trạng thái phiếu">
							<option value="">Tất cả trạng thái</option>
							${entryLabels.map((label, i) => `<option value="${i}">${label}</option>`).join("")}
						</select>
						<button class="md-btn md-btn-primary" type="submit">Tìm kiếm</button>
						<button class="md-btn md-btn-secondary" type="reset">Xóa lọc</button>
					</form>
					<div class="md-table-wrap">
						<table class="md-table">
							<thead><tr><th>Mã phiếu kho</th><th>Ngày ghi sổ</th><th>Kho đi</th><th>Kho đến</th><th>Số SKU</th><th>Trạng thái</th></tr></thead>
							<tbody>${pg.items.map((r, i) => `<tr>
								<td><button type="button" class="transfer-toggle font-bold underline underline-offset-4 whitespace-nowrap" aria-expanded="false" aria-controls="transfer-lines-${i}">${esc(r.name)}</button></td>
								<td class="whitespace-nowrap">${esc(r.date)}</td>
								<td>${esc(warehouses(r, "source"))}</td><td>${esc(warehouses(r, "target"))}</td>
								<td>${new Set(r.lines.map((l) => l.code)).size}</td>
								<td><span class="md-badge md-badge-${tones[r.status]}">${entryLabels[r.status]}</span></td>
							</tr>
							<tr id="transfer-lines-${i}" hidden><td colspan="6">
								<div class="mb-2 font-bold text-[#1B2A4A]">Chi tiết ${esc(r.name)}</div>
								<div class="md-table-wrap max-h-96"><table class="md-table">
									<thead><tr><th>SKU</th><th>Sản phẩm</th><th>Kho đi</th><th>Kho đến</th><th class="text-right">Số lượng</th></tr></thead>
									<tbody>${r.lines.map((l) => `<tr><td>${esc(l.code)}</td><td>${esc(l.name)}</td>
										<td>${esc(l.source)}</td><td>${esc(l.target)}</td>
										<td class="text-right whitespace-nowrap font-bold">${Number(l.qty).toLocaleString("vi-VN")} ${esc(l.uom)}</td></tr>`).join("")}</tbody>
								</table></div>
							</td></tr>`).join("") || '<tr><td colspan="6" class="text-center">Không có phiếu chuyển kho phù hợp.</td></tr>'}</tbody>
						</table>
					</div>
					${pagerHtml("transferPage", pg)}
				</div>`);
		}
		$("#transfer-filters [name=search]").val(state.transferSearch || "");
		$("#transfer-filters [name=status]").val(status);
	}

	function collectTransferEdits() {
		const edits = {};
		$("#panel-stock-entry .trf-qty-inp").each(function () {
			edits[this.dataset.row] = Math.max(0, Number(this.value || 0));
		});
		return edits;
	}

	$root.on("click", ".trf-subtab", function () {
		state.transferTab = $(this).data("trf-tab") || "plans";
		state.transferPage = 1;
		state.transferStatus = "";
		renderTransfers();
	});
	$root.on("submit reset", "#transfer-filters", function (e) {
		e.preventDefault();
		state.transferSearch = e.type === "reset" ? "" : this.elements.search.value.trim();
		state.transferStatus = e.type === "reset" ? "" : this.elements.status.value;
		state.transferPage = 1;
		renderTransfers();
	});
	$root.on("click", ".transfer-toggle", function () {
		const lines = document.getElementById(this.getAttribute("aria-controls"));
		lines.hidden = !lines.hidden;
		this.setAttribute("aria-expanded", String(!lines.hidden));
	});
	$root.on("click", ".trf-plan-open", function () {
		state.selectedTransferPlan = $(this).data("plan");
		renderTransfers();
	});
	$root.on("click", "#trf-detail-close", function () {
		state.selectedTransferPlan = "";
		renderTransfers();
	});
	$root.on("input", ".trf-qty-inp", function () {
		let total = 0;
		$("#panel-stock-entry .trf-qty-inp").each(function () {
			total += Math.max(0, Number(this.value || 0));
		});
		$("#trf-detail-total").text(`${num(total)} SP`);
	});
	$root.on("click", "#trf-create-btn", function () {
		frappe.confirm("Tạo đề xuất chuyển hàng mới từ Kho trung tâm về các chi nhánh theo tồn kho và tốc độ bán?", () => {
			frappe.call({
				method: "omni_retail.omni_retail.doctype.transfer_plan.transfer_plan.create_transfer_plan",
				freeze: true,
				freeze_message: "Đang tính toán đề xuất phân bổ kho…",
			}).then((r) => {
				const planName = r.message || "";
				state.transferTab = "plans";
				state.selectedTransferPlan = planName;
				frappe.show_alert({ message: `Đã tạo đề xuất chuyển hàng ${planName}`, indicator: "green" });
				loadSection("stock-entry");
			}).catch(showErr);
		});
	});
	$root.on("click", "#trf-save-qty", function () {
		const planName = $(this).data("plan");
		frappe.call({
			method: "omni_retail.omni_retail.doctype.transfer_plan.transfer_plan.save_transfer_plan_items",
			args: { plan_name: planName, items_json: JSON.stringify(collectTransferEdits()) },
			freeze: true,
			freeze_message: "Đang lưu số lượng chuyển…",
		}).then(() => {
			frappe.show_alert({ message: "Đã lưu số lượng chuyển hàng", indicator: "green" });
			loadSection("stock-entry");
		}).catch(showErr);
	});
	$root.on("click", "#trf-submit", function () {
		const planName = $(this).data("plan");
		const edits = collectTransferEdits();
		frappe.confirm(`Duyệt và ghi sổ chuyển kho cho ${planName}? Hệ thống sẽ tự tạo phiếu chuyển kho (Stock Entry).`, () => {
			frappe.call({
				method: "omni_retail.omni_retail.doctype.transfer_plan.transfer_plan.submit_transfer_plan",
				args: { plan_name: planName, items_json: JSON.stringify(edits) },
				freeze: true,
				freeze_message: "Đang ghi sổ chuyển kho…",
			}).then((r) => {
				const se = (r.message && r.message.stock_entry) || "";
				frappe.show_alert({ message: `Đã chuyển kho thành công${se ? ` (${se})` : ""}`, indicator: "green" });
				loadSection("stock-entry");
			}).catch(showErr);
		});
	});
	$root.on("click", "#trf-cancel", function () {
		const planName = $(this).data("plan");
		const isDraft = Number($(this).data("docstatus")) === 0;
		frappe.confirm(
			isDraft ? `Xóa phiếu nháp ${planName}?` : `Hủy phiếu chuyển hàng ${planName} và hoàn tác phiếu kho liên kết?`,
			() => {
				frappe.call({
					method: "omni_retail.omni_retail.doctype.transfer_plan.transfer_plan.cancel_transfer_plan",
					args: { plan_name: planName },
					freeze: true,
				}).then(() => {
					if (isDraft) state.selectedTransferPlan = "";
					frappe.show_alert({ message: isDraft ? "Đã xóa phiếu nháp" : "Đã hủy phiếu chuyển hàng", indicator: "orange" });
					loadSection("stock-entry");
				}).catch(showErr);
			}
		);
	});

	function renderInventory(d) {
		const s = d.summary || {};
		const rows = d.rows || [];
		const pg = paginateArr(rows, state.invPage, 25);
		const entries = d.stock_entries || [];
		const plans = d.pending_plans || [];
		$("#panel-inventory").html(`
			<div class="grid grid-cols-2 lg:grid-cols-5 gap-4">
				<div class="cs-card p-4"><div class="text-sm font-bold text-[#5A657C]">Tổng số lượng tồn</div><div class="text-2xl font-extrabold cs-num mt-1">${num(s.total_qty)} SP</div></div>
				<div class="cs-card p-4"><div class="text-sm font-bold text-[#5A657C]">Giá trị tồn kho</div><div class="text-2xl font-extrabold text-[#1B2A4A] cs-num mt-1">${money(s.total_value)}</div></div>
				<div class="cs-card p-4"><div class="text-sm font-bold text-[#5A657C]">Sắp hết hàng</div><div class="text-2xl font-extrabold text-[#9A6418] cs-num mt-1">${num(s.low_stock)}</div></div>
				<div class="cs-card p-4"><div class="text-sm font-bold text-[#5A657C]">Hết hàng</div><div class="text-2xl font-extrabold text-[#C24141] cs-num mt-1">${num(s.out_of_stock)}</div></div>
				<div class="cs-card p-4"><div class="text-sm font-bold text-[#5A657C]">Tồn lâu (&gt;=30 ngày)</div><div class="text-2xl font-extrabold text-[#5A657C] cs-num mt-1">${num(s.slow_moving)}</div></div>
			</div>

			<div class="cs-card p-5 space-y-4">
				<div class="flex flex-wrap items-center justify-between gap-3">
					<h2 class="text-xl font-extrabold m-0">Tồn kho theo chi nhánh &amp; Kiểm kê</h2>
					<div class="flex flex-wrap items-center gap-2">
						<input id="inv-search-inp" type="text" value="${esc(state.invSearch)}" placeholder="Tìm SKU / kho..." class="min-h-[42px] px-3 text-sm border border-[#D4C8B8] rounded-xl w-52">
						<label class="flex items-center gap-1.5 text-sm font-semibold px-2"><input id="inv-alerts-chk" type="checkbox" ${state.invOnlyAlerts ? "checked" : ""}> Chỉ hiện cảnh báo</label>
						<button type="button" id="inv-filter-go" class="cs-btn cs-btn-sm cs-btn-primary">Lọc</button>
						<a href="/warehouse-hub" class="cs-btn cs-btn-sm cs-btn-outline">Mở cổng Kho vận →</a>
					</div>
				</div>
				<div class="overflow-x-auto">
					<table class="w-full text-sm">
						<thead>
							<tr class="border-b border-[#E5DDD2] text-left text-[#5A657C]">
								<th class="py-2">Sản phẩm</th><th class="py-2">Kho / Chi nhánh</th><th class="py-2 text-right">Tồn</th>
								<th class="py-2 text-right">Giá trị</th><th class="py-2">Cảnh báo</th><th class="py-2 text-right">Kiểm kê</th>
							</tr>
						</thead>
						<tbody>
							${!pg.items.length ? '<tr><td colspan="6" class="py-6 text-center text-[#5A657C]">Không có bản ghi tồn kho phù hợp.</td></tr>' :
							pg.items.map((r) => `<tr class="border-b border-[#E5DDD2]">
								<td class="py-2.5 font-bold">${esc(r.item_name)}<div class="text-xs font-normal text-[#5A657C]">${esc(r.item_code)}</div></td>
								<td class="py-2.5">${esc(r.store_name)}</td>
								<td class="py-2.5 text-right font-extrabold cs-num">${num(r.actual_qty)}</td>
								<td class="py-2.5 text-right cs-num">${money(r.stock_value)}</td>
								<td class="py-2.5">${r.alerts.map((a) => `<span class="px-2 py-0.5 rounded-full text-xs font-bold ${a.tone === "danger" ? "bg-[#FCEEEE] text-[#C24141]" : "bg-[#FDF6E9] text-[#9A6418]"} mr-1">${esc(a.label)}</span>`).join("") || '<span class="text-xs text-[#2E7D5B] font-bold">Ổn định</span>'}</td>
								<td class="py-2.5 text-right"><button type="button" class="adm-stock-audit cs-btn cs-btn-sm cs-btn-outline" data-code="${esc(r.item_code)}" data-wh="${esc(r.warehouse)}" data-qty="${r.actual_qty}">Kiểm kê</button></td>
							</tr>`).join("")}
						</tbody>
					</table>
				</div>
				${pagerHtml("invPage", pg)}
			</div>

			<div class="grid grid-cols-1 lg:grid-cols-2 gap-5">
				<div class="cs-card p-5 space-y-3">
					<h3 class="text-lg font-extrabold m-0">Kế hoạch nhập hàng chờ duyệt (${plans.length})</h3>
					${!plans.length ? '<div class="text-sm text-[#5A657C]">Không có phiếu nào chờ duyệt.</div>' : plans.map((p) => `
						<div class="p-3.5 rounded-xl border border-[#E5DDD2] flex items-center justify-between gap-3">
							<div><div class="font-bold">${esc(p.title || p.name)}</div><div class="text-xs text-[#5A657C]">${esc(p.run_date)} · ${money(p.total_amount)}</div></div>
							<div class="flex gap-2">
								<button type="button" class="adm-approve-plan cs-btn cs-btn-sm cs-btn-success" data-plan="${esc(p.name)}">Duyệt</button>
								<button type="button" class="adm-reject-plan cs-btn cs-btn-sm cs-btn-outline text-[#C24141]" data-plan="${esc(p.name)}">Từ chối</button>
							</div>
						</div>`).join("")}
				</div>
				<div class="cs-card p-5 space-y-3">
					<h3 class="text-lg font-extrabold m-0">Phiếu nhập / xuất / chuyển kho gần đây</h3>
					<div class="space-y-2 max-h-72 overflow-y-auto">
						${entries.map((e) => `<div class="p-3 rounded-xl border border-[#E5DDD2] bg-[#FAF7F2] flex items-center justify-between gap-2 text-sm">
							<div><b>${esc(e.type)}</b> · ${esc(e.posting_date)}<div class="text-xs text-[#5A657C]">${esc(e.remarks || e.name)}</div></div>
							<span class="text-xs font-bold text-[#1B2A4A]">${esc(e.name)}</span>
						</div>`).join("")}
					</div>
				</div>
			</div>
		`);
	}

	// =========================================================================
	// 5. RENDER NHÀ CUNG CẤP (SUPPLIER MANAGEMENT)
	// =========================================================================
	function renderSuppliers(d) {
		const s = d.summary || {};
		const list = d.suppliers || [];
		const reps = d.reports || {};
		const pg = paginateArr(list, state.supPage, 15);

		let subHtml = "";
		if (state.supSubtab === "directory") {
			subHtml = `
				<div class="overflow-x-auto">
					<table class="w-full text-sm">
						<thead>
							<tr class="border-b border-[#E5DDD2] text-left text-[#5A657C]">
								<th class="py-2">Mã &amp; Tên doanh nghiệp</th><th class="py-2">Liên hệ</th><th class="py-2">Nhóm hàng</th>
								<th class="py-2 text-right">Đơn / Nhập</th><th class="py-2 text-right">Tổng mua hàng</th>
								<th class="py-2 text-right">Công nợ phải trả</th><th class="py-2">Đánh giá</th><th class="py-2">Trạng thái</th><th class="py-2 text-right">Thao tác</th>
							</tr>
						</thead>
						<tbody>
							${!pg.items.length ? '<tr><td colspan="9" class="py-6 text-center text-[#5A657C]">Chưa có nhà cung cấp phù hợp.</td></tr>' :
							pg.items.map((r) => `<tr class="border-b border-[#E5DDD2]">
								<td class="py-2.5"><div class="font-bold text-[#1B2A4A]">${esc(r.supplier_name)}</div><div class="text-xs text-[#5A657C]">${esc(r.name)} · ${esc(r.supplier_group)}</div></td>
								<td class="py-2.5 text-xs text-[#5A657C]"><div><b>${esc(r.contact_person)}</b></div><div>${esc(r.phone || "—")} · ${esc(r.email || "—")}</div></td>
								<td class="py-2.5 text-xs">${esc(r.product_categories)}</td>
								<td class="py-2.5 text-right cs-num">${r.po_count} PO · ${r.pr_count} PN</td>
								<td class="py-2.5 text-right font-bold text-[#1B2A4A] cs-num">${money(r.total_purchase_value)}</td>
								<td class="py-2.5 text-right font-bold ${r.payable_amount > 0 ? "text-[#C24141]" : "text-[#2E7D5B]"} cs-num">${money(r.payable_amount)}</td>
								<td class="py-2.5 text-xs font-bold">${r.rating != null ? `${r.rating}/5 ★` : "—"}</td>
								<td class="py-2.5"><span class="px-2 py-0.5 rounded-full text-xs font-bold ${r.cooperation_status === "Đang hợp tác" ? "bg-[#EBF5F0] text-[#2E7D5B]" : "bg-[#E5DDD2] text-[#5A657C]"}">${esc(r.cooperation_status)}</span></td>
								<td class="py-2.5 text-right space-x-1 whitespace-nowrap">
									<button type="button" class="adm-sup-tx cs-btn cs-btn-sm cs-btn-outline" data-sup="${esc(r.name)}">Lịch sử</button>
									<button type="button" class="adm-sup-edit cs-btn cs-btn-sm cs-btn-outline" data-sup="${esc(r.name)}">Sửa</button>
								</td>
							</tr>`).join("")}
						</tbody>
					</table>
				</div>
				${pagerHtml("supPage", pg)}`;
		} else if (state.supSubtab === "reports") {
			const topVal = reps.top_by_value || [];
			const payables = reps.payables_by_supplier || [];
			const receipts = reps.receipt_history || [];
			const pos = reps.po_tracking || [];
			subHtml = `
				<div class="grid grid-cols-1 lg:grid-cols-2 gap-5">
					<div class="space-y-2">
						<h3 class="text-base font-extrabold m-0">Nhà cung cấp giá trị giao dịch &amp; số đơn cao nhất</h3>
						<table class="w-full text-sm">
							<thead><tr class="border-b border-[#E5DDD2] text-left text-[#5A657C]"><th class="py-2">Nhà cung cấp</th><th class="py-2 text-right">Tổng đơn</th><th class="py-2 text-right">Giá trị mua</th></tr></thead>
							<tbody>${topVal.map((r) => `<tr class="border-b border-[#E5DDD2]"><td class="py-2 font-bold">${esc(r.supplier_name)}</td><td class="py-2 text-right cs-num">${r.orders_total}</td><td class="py-2 text-right font-bold text-[#1B2A4A] cs-num">${money(r.total_purchase_value)}</td></tr>`).join("")}</tbody>
						</table>
					</div>
					<div class="space-y-2">
						<h3 class="text-base font-extrabold m-0">Công nợ phải trả theo Nhà cung cấp</h3>
						<table class="w-full text-sm">
							<thead><tr class="border-b border-[#E5DDD2] text-left text-[#5A657C]"><th class="py-2">Nhà cung cấp</th><th class="py-2 text-right">Quá hạn</th><th class="py-2 text-right">Tổng phải trả</th></tr></thead>
							<tbody>${!payables.length ? '<tr><td colspan="3" class="py-4 text-center text-[#2E7D5B] font-bold">Không còn công nợ phải trả NCC.</td></tr>' :
								payables.map((r) => `<tr class="border-b border-[#E5DDD2]"><td class="py-2 font-bold">${esc(r.supplier_name)}</td><td class="py-2 text-right text-[#C24141] cs-num">${money(r.overdue_payable)}</td><td class="py-2 text-right font-extrabold text-[#C24141] cs-num">${money(r.payable_amount)}</td></tr>`).join("")}</tbody>
						</table>
					</div>
					<div class="space-y-2">
						<h3 class="text-base font-extrabold m-0">Tình trạng Đơn đặt hàng (PO)</h3>
						<div class="max-h-64 overflow-y-auto">
							<table class="w-full text-sm">
								<thead><tr class="border-b border-[#E5DDD2] text-left text-[#5A657C]"><th class="py-2">Mã PO</th><th class="py-2">NCC</th><th class="py-2 text-right">Đã nhận</th><th class="py-2 text-right">Giá trị</th></tr></thead>
								<tbody>${pos.map((p) => `<tr class="border-b border-[#E5DDD2]"><td class="py-2 font-bold">${esc(p.name)}</td><td class="py-2">${esc(p.supplier_name)}</td><td class="py-2 text-right cs-num">${p.per_received}% (${esc(p.status)})</td><td class="py-2 text-right font-bold cs-num">${money(p.grand_total)}</td></tr>`).join("")}</tbody>
							</table>
						</div>
					</div>
					<div class="space-y-2">
						<h3 class="text-base font-extrabold m-0">Lịch sử Nhập hàng (Purchase Receipt)</h3>
						<div class="max-h-64 overflow-y-auto">
							<table class="w-full text-sm">
								<thead><tr class="border-b border-[#E5DDD2] text-left text-[#5A657C]"><th class="py-2">Mã phiếu</th><th class="py-2">NCC</th><th class="py-2">Ngày</th><th class="py-2 text-right">Giá trị</th></tr></thead>
								<tbody>${receipts.map((pr) => `<tr class="border-b border-[#E5DDD2]"><td class="py-2 font-bold">${esc(pr.name)}</td><td class="py-2">${esc(pr.supplier_name)}</td><td class="py-2 text-xs">${esc(pr.posting_date)}</td><td class="py-2 text-right font-bold cs-num">${money(pr.grand_total)}</td></tr>`).join("")}</tbody>
							</table>
						</div>
					</div>
				</div>`;
		}

		$("#panel-suppliers").html(`
			<div class="grid grid-cols-2 lg:grid-cols-5 gap-4">
				<div class="cs-card p-4"><div class="text-sm font-bold text-[#5A657C]">Tổng nhà cung cấp</div><div class="text-2xl font-extrabold cs-num mt-1">${num(s.total_suppliers)}</div></div>
				<div class="cs-card p-4"><div class="text-sm font-bold text-[#5A657C]">Đang hợp tác</div><div class="text-2xl font-extrabold text-[#2E7D5B] cs-num mt-1">${num(s.active_suppliers)}</div></div>
				<div class="cs-card p-4"><div class="text-sm font-bold text-[#5A657C]">Tổng giá trị mua hàng</div><div class="text-2xl font-extrabold text-[#1B2A4A] cs-num mt-1">${money(s.total_purchase_value)}</div></div>
				<div class="cs-card p-4"><div class="text-sm font-bold text-[#5A657C]">Công nợ phải trả NCC</div><div class="text-2xl font-extrabold text-[#C24141] cs-num mt-1">${money(s.total_payable)}</div></div>
				<div class="cs-card p-4"><div class="text-sm font-bold text-[#5A657C]">PO đang chờ nhận</div><div class="text-2xl font-extrabold text-[#C86446] cs-num mt-1">${num(s.open_po_count)}</div></div>
			</div>

			<div class="cs-card p-5 space-y-4">
				<div class="flex flex-wrap items-center justify-between gap-3">
					<div>
						<h2 class="text-xl font-extrabold m-0">Quản lý Nhà cung cấp &amp; Công nợ</h2>
						<p class="text-sm text-[#5A657C] m-0">Liên kết trực tiếp Đơn đặt hàng (PO), Phiếu nhập kho (PR) và Hóa đơn phải trả (PI)</p>
					</div>
					<div class="flex flex-wrap items-center gap-2">
						<input id="sup-search-inp" type="text" value="${esc(state.supSearch)}" placeholder="Tìm mã / tên / SĐT NCC..." class="min-h-[40px] px-3 text-sm border border-[#D4C8B8] rounded-xl w-52">
						<select id="sup-status-sel" class="min-h-[40px] px-3 text-sm border border-[#D4C8B8] rounded-xl bg-white">
							<option value="all" ${state.supStatus === "all" ? "selected" : ""}>Tất cả trạng thái</option>
							<option value="Đang hợp tác" ${state.supStatus === "Đang hợp tác" ? "selected" : ""}>Đang hợp tác</option>
							<option value="Tạm ngưng" ${state.supStatus === "Tạm ngưng" ? "selected" : ""}>Tạm ngưng</option>
							<option value="Ngừng hợp tác" ${state.supStatus === "Ngừng hợp tác" ? "selected" : ""}>Ngừng hợp tác</option>
						</select>
						<button type="button" id="sup-filter-go" class="cs-btn cs-btn-sm cs-btn-outline">Lọc</button>
						<button type="button" data-sup-tab="directory" class="adm-sup-tab cs-btn cs-btn-sm ${state.supSubtab === "directory" ? "cs-btn-primary" : "cs-btn-outline"}">Danh sách NCC</button>
						<button type="button" data-sup-tab="reports" class="adm-sup-tab cs-btn cs-btn-sm ${state.supSubtab === "reports" ? "cs-btn-primary" : "cs-btn-outline"}">5 Báo cáo NCC</button>
						<button type="button" id="adm-new-sup-btn" class="cs-btn cs-btn-sm cs-btn-success">+ Thêm NCC</button>
					</div>
				</div>
				${subHtml}
			</div>
		`);
	}

	// =========================================================================
	// 6. RENDER AI ĐỀ XUẤT NHẬP HÀNG (AI REPLENISHMENT)
	// =========================================================================
	function renderReplenishment(d) {
		const s = d.summary || {};
		const recs = d.recommendations || [];
		const fltOpts = d.filters || {};
		const prioBadge = (p) => ({
			"Khẩn cấp": "md-badge-danger", "Cao": "md-badge-terracotta", "Trung bình": "md-badge-info",
		}[p] || "md-badge-neutral");
		const confBadge = (c) => c === "Cao" ? "text-[#2E7D5B]" : c === "Thấp" ? "text-[#9A6418]" : "text-[#1B2A4A]";
		const metrics = [
			["SKU đã phân tích", num(s.total_skus_analyzed), "navy"],
			["SKU cần nhập", num(s.recommended_count), "navy"],
			["Ưu tiên cao hoặc khẩn cấp", num(s.urgent_count), "danger"],
			["Số lượng đề xuất", num(s.total_suggested_qty), "success"],
			["Chi phí dự kiến", money(s.estimated_cost), "terracotta"],
		];

		$("#panel-replenishment").html(`
			<div class="flex flex-wrap items-center justify-between gap-3">
				<div>
					<h2 class="text-xl font-extrabold">Đề xuất nhập hàng AI theo SKU</h2>
					<p class="md-kpi-meta mt-1">Tra cứu nhanh từng SKU &amp; tạo nhanh PO nháp · Cập nhật ${esc(d.as_of)} · Dự báo cho ${num(d.cover_days || 30)} ngày và thời gian giao hàng</p>
				</div>
				<button type="button" id="rep-create-po-btn" class="md-btn md-btn-primary">Tạo đơn nháp</button>
			</div>
			<div class="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-5 gap-4">
				${metrics.map(([label, value, tone]) => `<div class="md-kpi-card min-w-0 last:col-span-2 md:last:col-span-1">
					<span class="md-kpi-label">${label}</span>
					<strong class="md-kpi-value break-words" style="color:var(--md-${tone})">${esc(value)}</strong>
				</div>`).join("")}
			</div>
			<div class="md-card p-4 sm:p-5 space-y-4 min-w-0">
				<form id="rep-filters" class="flex flex-wrap items-end gap-3">
					<label class="flex flex-col gap-1 flex-auto min-w-0 text-sm font-semibold">Sản phẩm
						<input id="rep-search-inp" type="search" value="${esc(state.repSearch)}" placeholder="Mã SKU, tên hoặc nhà cung cấp" class="md-input min-w-0">
					</label>
					<label class="flex flex-col gap-1 flex-auto min-w-0 text-sm font-semibold">Kho / chi nhánh
						<select id="rep-store-sel" class="md-select min-w-0">
							<option value="">Toàn hệ thống</option>
							${(fltOpts.stores || []).map((st) => `<option value="${esc(st.value)}" ${state.repStore === st.value ? "selected" : ""}>${esc(st.label)}</option>`).join("")}
						</select>
					</label>
					<label class="flex flex-col gap-1 flex-auto min-w-0 text-sm font-semibold">Nhà cung cấp
						<select id="rep-sup-sel" class="md-select min-w-0">
							<option value="">Tất cả nhà cung cấp</option>
							${(fltOpts.suppliers || []).map((sp) => `<option value="${esc(sp)}" ${state.repSupplier === sp ? "selected" : ""}>${esc(sp)}</option>`).join("")}
						</select>
					</label>
					<label class="flex flex-col gap-1 flex-auto min-w-0 text-sm font-semibold">Mức ưu tiên
						<select id="rep-prio-sel" class="md-select min-w-0">
							<option value="all" ${state.repPriority === "all" ? "selected" : ""}>Tất cả mức ưu tiên</option>
							${(fltOpts.priorities || []).map((p) => `<option value="${esc(p)}" ${state.repPriority === p ? "selected" : ""}>${esc(p)}</option>`).join("")}
						</select>
					</label>
					<button type="submit" class="md-btn md-btn-secondary">Áp dụng</button>
				</form>
				<div class="flex flex-wrap justify-between items-center gap-2">
					<strong id="rep-selection" aria-live="polite"></strong>
					${s.insufficient_data_count ? `<span class="md-badge md-badge-warning">${num(s.insufficient_data_count)} SKU thiếu lịch sử bán</span>` : ""}
				</div>
				<div class="md-table-wrap">
					<table class="md-table min-w-[1080px]">
						<thead>
							<tr class="border-b border-[#E5DDD2] text-left text-[#5A657C]">
								<th class="py-2 w-8"><input type="checkbox" id="rep-check-all" aria-label="Chọn tất cả"></th>
								<th class="py-2">Sản phẩm</th>
								<th class="py-2 text-right">Tồn kho</th>
								<th class="py-2 text-right">Dự báo</th>
								<th class="py-2 text-right">Đề xuất nhập</th>
								<th class="py-2">Nhà cung cấp</th>
								<th class="py-2">Ưu tiên</th>
								<th class="py-2">Cơ sở đề xuất</th>
							</tr>
						</thead>
						<tbody>
							${!recs.length ? '<tr><td colspan="8" class="py-8 text-center text-[#2E7D5B] font-bold">Không có đề xuất phù hợp với bộ lọc.</td></tr>' :
							recs.map((r) => {
								const qtyVal = state.repEdits[r.item_code] !== undefined ? state.repEdits[r.item_code] : r.suggested_qty;
								const checked = state.repSelected[r.item_code] !== undefined ? state.repSelected[r.item_code] : (r.priority === "Khẩn cấp" || r.priority === "Cao");
								return `<tr class="border-b border-[#E5DDD2]">
									<td class="py-2.5"><input type="checkbox" class="rep-row-chk" aria-label="Chọn ${esc(r.item_code)}" data-code="${esc(r.item_code)}" ${checked ? "checked" : ""}></td>
									<td class="py-2.5"><div class="font-bold text-[#1B2A4A]">${esc(r.item_name)}</div><div class="text-xs text-[#5A657C]">${esc(r.item_code)} · Kho nhận: <b>${esc(r.target_store_label)}</b>${r.lowest_store_label && r.lowest_store_label !== r.target_store_label ? ` · Thiếu nhất: <b>${esc(r.lowest_store_label)}</b>` : ""}</div></td>
									<td class="py-2.5 text-right cs-num"><div class="font-extrabold">${num(r.current_stock)} SP</div><div class="text-[11px] text-[#5A657C]">Đang về PO: ${num(r.on_order)}</div></td>
									<td class="py-2.5 text-right cs-num"><div class="font-bold text-[#1B2A4A]">${r.forecast_demand} SP</div><div class="text-[11px] text-[#5A657C]">~${r.daily_rate}/ngày (x${r.seasonal_factor})</div></td>
									<td class="py-2.5 text-right"><input type="number" aria-label="Số lượng nhập ${esc(r.item_code)}" min="0" step="1" class="rep-qty-inp md-input w-20 text-right cs-num" data-code="${esc(r.item_code)}" value="${qtyVal}"></td>
									<td class="py-2.5 text-xs"><div><b>${esc(r.supplier || "Chưa gán NCC")}</b></div><div class="text-[#5A657C]">Nhập trước ${esc(r.order_by_date)} (LT ${r.lead_time_days}d)</div></td>
									<td class="py-2.5 text-xs"><span class="md-badge ${prioBadge(r.priority)}">${esc(r.priority)}</span><div class="font-bold mt-1 ${confBadge(r.confidence)}">Tin cậy: ${esc(r.confidence)} (${r.confidence_pct}%)</div></td>
									<td class="py-2.5 text-xs text-[#5A657C] min-w-[210px]">${esc(r.reason)}${r.insufficient_data ? `<div class="text-[#9A6418] font-semibold mt-0.5">${esc(r.confidence_note)}</div>` : ""}</td>
								</tr>`;
							}).join("")}
						</tbody>
					</table>
				</div>
			</div>
		`);
		syncRepSelection();
	}

	function syncRepSelection() {
		const rows = $(".rep-row-chk");
		const count = rows.filter(":checked").length;
		$("#rep-check-all").prop("checked", count > 0 && count === rows.length)
			.prop("indeterminate", count > 0 && count < rows.length);
		$("#rep-selection").text(`Đã chọn ${count} / ${rows.length} SKU`);
		$("#rep-create-po-btn").prop("disabled", !count);
	}

	// =========================================================================
	// 7. RENDER GIAO HÀNG & COD
	// =========================================================================
	function renderDelivery(d) {
		const dispatch = d.dispatch_orders || [];
		const shippers = d.shippers || [];
		const tracking = d.tracking_orders || [];
		const remittances = d.remittances || [];
		const codSum = d.cod_summary || {};
		const sc = d.status_counts || {};

		const isPendingSt = (st) => st === "Chờ xác nhận";
		const isProcessingSt = (st) => st === "Đang xử lý";
		const isReadySt = (st) => st === "Sẵn sàng giao hàng" || st === "Sẵn sàng nhận tại điểm bán";

		const cntPending = dispatch.filter((o) => isPendingSt(o.status)).length;
		const cntProcessing = dispatch.filter((o) => isProcessingSt(o.status)).length;
		const cntReady = dispatch.filter((o) => isReadySt(o.status)).length;

		const filterKey = state.dispatchStatusFilter || "all";
		const filteredDispatch = dispatch.filter((o) => {
			if (filterKey === "pending") return isPendingSt(o.status);
			if (filterKey === "processing") return isProcessingSt(o.status);
			if (filterKey === "ready") return isReadySt(o.status);
			return true;
		});

		if (filteredDispatch.length && (!state.selectedDispatchSo || !filteredDispatch.some((x) => x.name === state.selectedDispatchSo))) {
			state.selectedDispatchSo = filteredDispatch[0].name;
		}
		const activeOrder = filteredDispatch.find((x) => x.name === state.selectedDispatchSo) || filteredDispatch[0] || null;

		const activeIsReady = activeOrder ? isReadySt(activeOrder.status) : false;
		const showStorePicker = activeOrder ? (!activeIsReady || state.expandChangeStoreSo === activeOrder.name) : false;

		const filterPills = [
			{ key: "all", label: "Tất cả", count: dispatch.length, activeCls: "bg-[#1B2A4A] text-white border-[#1B2A4A]", idleCls: "bg-white text-[#1B2A4A] border-[#D4C8B8] hover:bg-[#FAF7F2]" },
			{ key: "pending", label: "Chờ xác nhận", count: cntPending, activeCls: "bg-[#C98A2E] text-white border-[#C98A2E]", idleCls: "bg-[#FEF7E8] text-[#9A6716] border-[#F0D59E] hover:bg-[#FDECC8]" },
			{ key: "processing", label: "Đang xử lý", count: cntProcessing, activeCls: "bg-[#C86446] text-white border-[#C86446]", idleCls: "bg-[#FDF1EC] text-[#A84A2F] border-[#EFC7B8] hover:bg-[#FAE3D9]" },
			{ key: "ready", label: "Sẵn sàng giao", count: cntReady, activeCls: "bg-[#2E7D5B] text-white border-[#2E7D5B]", idleCls: "bg-[#EBF5F0] text-[#216145] border-[#B4DFCA] hover:bg-[#D9EFE4]" },
		];

		function renderStoreCards(order) {
			return `<div class="grid grid-cols-1 md:grid-cols-3 gap-2.5">
				${(order.stores || []).map((st) => {
					const isAssigned = order.assigned_store === st.store_name;
					const isEnough = st.stock_status === "enough";
					return `<div class="p-3 rounded-xl border bg-white flex flex-col justify-between ${isAssigned ? "border-[#2E7D5B] ring-1 ring-[#2E7D5B]/30" : isEnough ? "border-[#9AD0B7]" : "border-[#E7BEBE]"}">
						<div>
							<div class="flex items-start justify-between gap-1">
								<div class="font-bold text-sm text-[#1B2A4A]">${esc(st.display_name)}</div>
								${st.is_recommended ? '<span class="px-1.5 py-0.5 rounded text-[10px] font-bold bg-[#EBF5F0] text-[#2E7D5B] shrink-0">Gợi ý GPS</span>' : ""}
							</div>
							<div class="text-xs mt-1 ${isEnough ? "text-[#2E7D5B]" : "text-[#C24141]"} font-semibold">
								${st.distance_km != null ? `<span class="text-[#1B2A4A] font-bold">${st.distance_km} km</span> · ` : ""}${esc(st.stock_label)}
							</div>
						</div>
						<button type="button" class="adm-assign-store cs-btn cs-btn-sm mt-2.5 w-full ${isAssigned ? "cs-btn-success" : "cs-btn-outline"}" data-so="${esc(order.name)}" data-store="${esc(st.store_name)}" data-reason="${esc(st.routing_reason)}">
							${isAssigned ? "✓ Đã chọn chi nhánh" : "Chọn chi nhánh"}
						</button>
					</div>`;
				}).join("")}
			</div>`;
		}

		function renderOrderLogs(order) {
			const logs = order.status_logs || [];
			const dotCls = (toSt) => {
				if (isReadySt(toSt)) return "bg-[#2E7D5B]";
				if (isProcessingSt(toSt)) return "bg-[#C86446]";
				if (isPendingSt(toSt)) return "bg-[#C98A2E]";
				return "bg-[#1B2A4A]";
			};
			return `<div class="pt-3 border-t border-[#E5DDD2] space-y-2">
				<div class="flex items-center justify-between">
					<span class="text-xs font-bold uppercase tracking-wider text-[#5A657C]">Lịch sử xác nhận &amp; sẵn sàng giao</span>
					<span class="text-[11px] text-[#5A657C]">${logs.length} mốc ghi nhận</span>
				</div>
				${!logs.length
					? '<div class="text-xs text-[#5A657C] italic bg-white/80 border border-dashed border-[#D4C8B8] rounded-lg px-3 py-2">Chưa có lịch sử xác nhận. Bấm «Xác nhận &amp; Chuyển sẵn sàng giao» ở Bước 1 để ghi nhận.</div>'
					: `<div class="space-y-2 bg-white rounded-xl border border-[#E5DDD2] p-3">
						${logs.map((lg) => `<div class="flex items-start gap-2.5 text-xs">
							<span class="w-2.5 h-2.5 rounded-full mt-1 shrink-0 ${dotCls(lg.to_status)}"></span>
							<div class="min-w-0 flex-1">
								<div class="flex flex-wrap items-center justify-between gap-1">
									<div class="font-bold text-[#1B2A4A]">
										${lg.from_status ? `<span class="text-[#5A657C] font-normal">${esc(lg.from_status)}</span> → ` : ""}<span>${esc(lg.to_status)}</span>
									</div>
									<span class="text-[11px] text-[#5A657C] md-num">${esc(lg.log_time)}</span>
								</div>
								<div class="text-[#5A657C] mt-0.5">
									Người thực hiện: <b class="text-[#1B2A4A]">${esc(lg.actor_name)}</b>${lg.note ? ` · ${esc(lg.note)}` : ""}
								</div>
							</div>
						</div>`).join("")}
					</div>`}
			</div>`;
		}

		function renderRightPanel(order) {
			if (!order) {
				return '<div class="md-empty-state"><span class="text-[#5A657C]">Không có đơn nào trong nhóm trạng thái đang lọc.</span></div>';
			}
			const assignedStoreObj = (order.stores || []).find((st) => st.store_name === order.assigned_store) || null;
			const recommendedStore = (order.stores || []).find((st) => st.is_recommended && st.stock_status === "enough")
				|| (order.stores || []).find((st) => st.stock_status === "enough")
				|| null;
			const branchShippers = order.assigned_store
				? shippers.filter((sp) => !sp.retail_store || sp.retail_store === order.assigned_store)
				: shippers;
			const shipperOpts = branchShippers.length ? branchShippers : shippers;

			return `<div class="p-4 rounded-xl border border-[#E5DDD2] bg-[#FAF7F2] space-y-4">
				<!-- Header đơn hàng -->
				<div class="flex flex-wrap items-start justify-between gap-2 border-b border-[#E5DDD2] pb-3">
					<div>
						<div class="flex flex-wrap items-center gap-2">
							<h4 class="text-lg font-extrabold text-[#1B2A4A] m-0">${esc(order.customer_name)}</h4>
							<span class="md-badge md-badge-navy md-num">${esc(order.name)}</span>
							${statusBadgeHtml(order.status)}
						</div>
						<div class="text-sm text-[#5A657C] mt-1">${esc(order.customer_address)}</div>
					</div>
					<div class="text-xl font-extrabold text-[#C86446] md-num">${money(order.grand_total)}</div>
				</div>

				<!-- Thanh tiến độ 2 bước -->
				<div class="grid grid-cols-2 gap-2">
					<div class="px-3 py-2 rounded-lg border text-xs font-bold flex items-center gap-2 ${activeIsReady ? "bg-[#EBF5F0] border-[#9AD0B7] text-[#216145]" : "bg-[#1B2A4A] border-[#1B2A4A] text-white"}">
						<span class="w-5 h-5 rounded-full flex items-center justify-center text-[11px] ${activeIsReady ? "bg-[#2E7D5B] text-white" : "bg-white text-[#1B2A4A]"}">${activeIsReady ? "✓" : "1"}</span>
						<span>1. Xác nhận &amp; Chia chi nhánh</span>
					</div>
					<div class="px-3 py-2 rounded-lg border text-xs font-bold flex items-center gap-2 ${activeIsReady ? "bg-[#1B2A4A] border-[#1B2A4A] text-white" : "bg-white border-[#E5DDD2] text-[#8B95A7]"}">
						<span class="w-5 h-5 rounded-full flex items-center justify-center text-[11px] ${activeIsReady ? "bg-white text-[#1B2A4A]" : "bg-[#E5DDD2] text-[#5A657C]"}">2</span>
						<span>2. Bàn giao Shipper / GHN</span>
					</div>
				</div>

				<!-- BƯỚC 1: Xác nhận & Chia chi nhánh -->
				${!activeIsReady ? `
					<div class="space-y-2.5">
						<div class="text-xs font-bold uppercase tracking-wider text-[#5A657C]">Bước 1 · Chọn chi nhánh xử lý &amp; xác nhận đơn</div>
						${renderStoreCards(order)}
						<div class="p-3 rounded-xl bg-white border border-[#D4C8B8] flex flex-wrap items-center justify-between gap-2">
							<div class="text-xs text-[#5A657C]">
								${order.assigned_store
									? `Đã chọn chi nhánh <b class="text-[#1B2A4A]">${esc(assignedStoreObj ? assignedStoreObj.display_name : order.assigned_store)}</b>. Bấm xác nhận để chuyển sang <b class="text-[#2E7D5B]">Sẵn sàng giao hàng</b>.`
									: recommendedStore
										? `Chưa chia chi nhánh — có thể chọn ở trên hoặc bấm xác nhận để tự chia về <b class="text-[#1B2A4A]">${esc(recommendedStore.display_name)}</b>.`
										: "Vui lòng chọn chi nhánh đủ hàng ở trên trước khi xác nhận."}
							</div>
							<button type="button" class="adm-confirm-ready cs-btn cs-btn-sm cs-btn-success shrink-0"
								data-so="${esc(order.name)}"
								data-store="${esc(order.assigned_store || (recommendedStore ? recommendedStore.store_name : ""))}"
								data-reason="${esc(recommendedStore ? recommendedStore.routing_reason : "")}">
								✓ Xác nhận &amp; Sẵn sàng giao
							</button>
						</div>
					</div>
				` : `
					<div class="space-y-2">
						<div class="px-3.5 py-2.5 rounded-xl bg-[#EBF5F0] border border-[#9AD0B7] flex flex-wrap items-center justify-between gap-2">
							<div class="text-xs text-[#216145]">
								<b>✓ Đã xác nhận &amp; chia chi nhánh:</b>
								<span class="font-extrabold text-[#1B2A4A]">${esc(assignedStoreObj ? assignedStoreObj.display_name : (order.assigned_store || "Chưa gán"))}</span>
								${assignedStoreObj ? ` · ${assignedStoreObj.distance_km != null ? `${assignedStoreObj.distance_km} km · ` : ""}${esc(assignedStoreObj.stock_label)}` : ""}
							</div>
							<button type="button" class="adm-toggle-change-store px-2.5 py-1 rounded-lg text-xs font-bold border border-[#9AD0B7] bg-white text-[#216145] hover:bg-[#D9EFE4]" data-so="${esc(order.name)}">
								${showStorePicker ? "Thu gọn" : "Đổi chi nhánh"}
							</button>
						</div>
						${showStorePicker ? renderStoreCards(order) : ""}
					</div>
				`}

				<!-- BƯỚC 2: Bàn giao Shipper / Đẩy đơn GHN -->
				${!activeIsReady ? `
					<div class="pt-3 border-t border-[#E5DDD2] space-y-2 opacity-60">
						<div class="text-xs font-bold uppercase tracking-wider text-[#5A657C]">Bước 2 · Bàn giao vận chuyển (Đang khóa)</div>
						<div class="p-3 rounded-xl bg-white/70 border border-dashed border-[#D4C8B8] text-xs text-[#5A657C]">
							Hoàn tất <b>Xác nhận &amp; Sẵn sàng giao</b> ở Bước 1 để mở khóa gán Shipper nội bộ hoặc đẩy đơn sang Giao Hàng Nhanh (GHN).
						</div>
					</div>
				` : order.is_home && order.assigned_store ? `
					<div class="pt-3 border-t border-[#E5DDD2] space-y-3">
						<div class="text-xs font-bold uppercase tracking-wider text-[#5A657C]">Bước 2 · Chọn kênh giao hàng</div>
						<div class="p-3 rounded-xl bg-white border border-[#D4C8B8] space-y-2">
							<div class="text-xs font-bold text-[#1B2A4A]">Cách 1: Shipper nội bộ chi nhánh</div>
							<div class="flex flex-wrap items-center gap-2">
								<select class="adm-shipper-sel md-select flex-1 min-w-[200px]" data-so="${esc(order.name)}">
									<option value="">-- Chọn nhân viên giao --</option>
									${shipperOpts.map((sp) => `<option value="${esc(sp.user)}" ${order.shipper_name === sp.user ? "selected" : ""}>${esc(sp.full_name)} (Đang giao ${sp.active_deliveries})</option>`).join("")}
								</select>
								<button type="button" class="adm-assign-shipper cs-btn cs-btn-sm cs-btn-primary" data-so="${esc(order.name)}">Giao cho Shipper</button>
							</div>
						</div>
						<div class="flex items-center gap-2 text-[11px] font-bold uppercase tracking-wider text-[#8B95A7]">
							<span class="flex-1 h-px bg-[#E5DDD2]"></span><span>hoặc</span><span class="flex-1 h-px bg-[#E5DDD2]"></span>
						</div>
						<div class="p-3 rounded-xl bg-white border border-[#EFC7B8] flex flex-wrap items-center justify-between gap-2">
							<div>
								<div class="text-xs font-bold text-[#A84A2F]">Cách 2: Đối tác Giao Hàng Nhanh (GHN)</div>
								<div class="text-[11px] text-[#5A657C]">Tự động tạo mã vận đơn GHN lấy hàng tại ${esc(assignedStoreObj ? assignedStoreObj.display_name : order.assigned_store)}</div>
							</div>
							<button type="button" class="adm-push-ghn cs-btn cs-btn-sm cs-btn-accent shrink-0" data-so="${esc(order.name)}">Đẩy đơn GHN →</button>
						</div>
					</div>
				` : `
					<div class="pt-3 border-t border-[#E5DDD2] text-xs text-[#216145] bg-[#EBF5F0] rounded-xl p-3">
						Đơn nhận tại cửa hàng đã sẵn sàng. Nhân viên chi nhánh có thể bàn giao trực tiếp cho khách.
					</div>
				`}

				<!-- Lịch sử xác nhận & sẵn sàng giao (ngay bên dưới chỗ gán shipper) -->
				${renderOrderLogs(order)}
			</div>`;
		}

		$("#panel-delivery").html(`
			<div class="grid grid-cols-2 lg:grid-cols-4 gap-4">
				<div class="md-kpi-card"><div class="md-kpi-label">Đơn chờ điều phối</div><div class="md-kpi-value text-[#C86446]">${dispatch.length}</div></div>
				<div class="md-kpi-card"><div class="md-kpi-label">COD shipper đang giữ</div><div class="md-kpi-value text-[#C24141]">${money(codSum.unremitted_cod)}</div></div>
				<div class="md-kpi-card"><div class="md-kpi-label">Phiếu COD chờ duyệt</div><div class="md-kpi-value text-[#C98A2E]">${codSum.draft_count || 0}</div></div>
				<div class="md-kpi-card"><div class="md-kpi-label">COD đã đối soát</div><div class="md-kpi-value text-[#2E7D5B]">${money(codSum.confirmed_total)}</div></div>
			</div>

			<div class="md-card p-5 space-y-4">
				<div class="md-tab-bar">
					<button type="button" data-deliv-tab="dispatch" class="adm-deliv-tab md-tab-btn ${state.deliverySubtab === "dispatch" ? "is-active" : ""}">Điều phối đơn GPS (${dispatch.length})</button>
					<button type="button" data-deliv-tab="cod" class="adm-deliv-tab md-tab-btn ${state.deliverySubtab === "cod" ? "is-active" : ""}">Đối soát COD (${remittances.length})</button>
					<button type="button" data-deliv-tab="tracking" class="adm-deliv-tab md-tab-btn ${state.deliverySubtab === "tracking" ? "is-active" : ""}">Theo dõi hành trình (${tracking.length})</button>
				</div>

				${state.deliverySubtab === "dispatch" ? (
					!dispatch.length ? '<div class="md-empty-state"><strong class="text-[#2E7D5B]">Tất cả đơn online đã được chia và gán shipper.</strong></div>' :
					`<div class="grid grid-cols-1 lg:grid-cols-12 gap-4">
						<!-- Cột trái: Bộ lọc trạng thái + Danh sách đơn -->
						<div class="lg:col-span-5 space-y-3">
							<div class="flex flex-wrap gap-1.5">
								${filterPills.map((fp) => `
									<button type="button" data-filter="${fp.key}" class="adm-dispatch-filter px-2.5 py-1.5 rounded-lg border text-xs font-bold transition-all ${filterKey === fp.key ? fp.activeCls : fp.idleCls}">
										${fp.label} <span class="opacity-80">(${fp.count})</span>
									</button>
								`).join("")}
							</div>
							<div class="space-y-2.5 max-h-[620px] overflow-y-auto pr-1">
								${!filteredDispatch.length
									? '<div class="p-6 text-center text-xs text-[#5A657C] rounded-xl border border-dashed border-[#D4C8B8] bg-[#FAF7F2]">Không có đơn nào ở trạng thái này.</div>'
									: filteredDispatch.map((o) => {
										const isSel = activeOrder && activeOrder.name === o.name;
										const accentBorder = isReadySt(o.status)
											? "border-l-[#2E7D5B]"
											: isPendingSt(o.status)
												? "border-l-[#C98A2E]"
												: "border-l-[#C86446]";
										return `<button type="button" data-so="${esc(o.name)}" class="adm-select-dispatch w-full text-left p-3.5 rounded-xl border border-l-4 ${accentBorder} transition-all ${isSel ? "border-[#1B2A4A] bg-[#EBF0F7] shadow-sm" : "border-[#E5DDD2] bg-white hover:bg-[#FAF7F2]"}">
											<div class="flex items-start justify-between gap-2">
												<div class="min-w-0">
													<div class="font-extrabold text-[#1B2A4A] truncate">${esc(o.customer_name)}</div>
													<div class="text-xs text-[#5A657C] md-num mt-0.5">${esc(o.name)}</div>
												</div>
												<div class="text-right shrink-0">
													<div class="font-extrabold text-[#1B2A4A] md-num">${money(o.grand_total)}</div>
													<div class="mt-1">${statusBadgeHtml(o.status)}</div>
												</div>
											</div>
											<div class="text-xs text-[#5A657C] mt-2 truncate">${esc(o.customer_address || "Nhận tại cửa hàng")}</div>
											<div class="mt-1.5 flex flex-wrap items-center gap-1.5">
												<span class="text-[11px] font-semibold px-2 py-0.5 rounded-md ${o.assigned_store ? "bg-[#EBF5F0] text-[#216145]" : "bg-[#F3EFE8] text-[#5A657C]"}">
													${o.assigned_store ? `Chi nhánh: ${esc(o.assigned_store)}` : "Chưa chia chi nhánh"}
												</span>
												${o.needs_manual ? '<span class="md-badge md-badge-danger text-[11px]">Cần xử lý thủ công</span>' : ""}
											</div>
										</button>`;
									}).join("")}
							</div>
						</div>

						<!-- Cột phải: Chi tiết điều phối theo bước + Lịch sử xác nhận -->
						<div class="lg:col-span-7">
							${renderRightPanel(activeOrder)}
						</div>
					</div>`
				) : state.deliverySubtab === "cod" ? `
					<div class="md-table-wrap"><table class="md-table">
						<thead><tr><th>Phiếu nộp</th><th>Shipper</th><th>Ngày</th><th class="text-right">Phải thu</th><th class="text-right">Thực nộp</th><th>Trạng thái</th><th class="text-right">Thao tác</th></tr></thead>
						<tbody>${remittances.map((r) => `<tr>
							<td class="font-bold text-[#1B2A4A] md-num">${esc(r.name)}</td><td>${esc(r.shipper_name || r.shipper)}</td><td class="md-num">${esc(r.remittance_date)}</td>
							<td class="text-right md-num">${money(r.expected_amount)}</td><td class="text-right font-extrabold md-num">${money(r.actual_amount)}</td>
							<td>${statusBadgeHtml(r.status)}</td>
							<td class="text-right">${r.docstatus === 0 ? `<button type="button" class="adm-confirm-cod cs-btn cs-btn-sm cs-btn-success" data-remit="${esc(r.name)}">Duyệt đối soát COD</button>` : "—"}</td>
						</tr>`).join("")}</tbody>
					</table></div>` : `
					<div class="flex flex-wrap gap-2 mb-3">${Object.entries(sc).map(([k, v]) => `<span class="md-badge md-badge-neutral">${esc(k)}: <b>${v}</b></span>`).join("")}</div>
					<div class="md-table-wrap"><table class="md-table">
						<thead><tr><th>Đơn hàng</th><th>Khách</th><th>Chi nhánh</th><th>Shipper</th><th>Trạng thái</th><th class="text-right">Giá trị</th></tr></thead>
						<tbody>${tracking.map((t) => `<tr>
							<td class="font-bold text-[#1B2A4A] md-num">${esc(t.name)}</td><td>${esc(t.customer_name)}</td><td>${esc(t.store)}</td>
							<td>${esc(t.shipper_name)}</td><td>${statusBadgeHtml(t.status)}</td><td class="text-right font-bold md-num">${money(t.grand_total)}</td>
						</tr>`).join("")}</tbody>
					</table></div>`}
			</div>
		`);
	}

	// =========================================================================
	// 8. RENDER TÀI CHÍNH
	// =========================================================================
	function renderFinance(d) {
		const a = d.accrual || {};
		const cf = d.cashflow || {};
		const rec = d.receivables || [];
		const pay = d.payables || [];
		const closings = (d.daily_reconciliation && d.daily_reconciliation.pos_closings) || [];
		$("#panel-finance").html(`
			<div class="grid grid-cols-1 lg:grid-cols-2 gap-5">
				<div class="cs-card p-5 space-y-3">
					<h2 class="text-lg font-extrabold m-0">Kết quả kinh doanh (Kế toán dồn tích)</h2>
					<div class="space-y-2 text-base">
						<div class="flex justify-between py-1.5 border-b border-[#E5DDD2]"><span>Doanh thu bán hàng (trước giảm giá)</span><b class="cs-num">${money(a.gross_revenue + (a.discount_total || 0))}</b></div>
						${a.discount_total ? `<div class="flex justify-between py-1.5 border-b border-[#E5DDD2] text-[#C86446]"><span>(&minus;) Giảm giá / Khuyến mãi</span><b class="cs-num">${money(a.discount_total)}</b></div>` : ""}
						<div class="flex justify-between py-1.5 border-b border-[#E5DDD2] text-[#C24141]"><span>(&minus;) Hàng trả lại (Credit Note / Hoàn POS)</span><b class="cs-num">${money(a.sales_deductions)}</b></div>
						<div class="flex justify-between py-1.5 border-b border-[#E5DDD2] font-bold"><span>(=) Doanh thu thuần</span><b class="cs-num text-[#1B2A4A]">${money(a.net_revenue)}</b></div>
						<div class="flex justify-between py-1.5 border-b border-[#E5DDD2]"><span>(&minus;) Giá vốn hàng bán (COGS)</span><b class="cs-num">${money(a.cogs)}</b></div>
						<div class="flex justify-between py-1.5 border-b border-[#E5DDD2]"><span>(=) Lợi nhuận gộp (${a.profit_margin || 0}%)</span><b class="cs-num text-[#2E7D5B]">${money(a.gross_profit)}</b></div>
						<div class="flex justify-between py-1.5 border-b border-[#E5DDD2]"><span>(&minus;) Chi phí vận hành (Sổ cái GL)</span><b class="cs-num">${money(a.operating_expenses)}</b></div>
						<div class="flex justify-between py-2 font-extrabold text-lg"><span>(=) Lợi nhuận ròng</span><b class="cs-num text-[#2E7D5B]">${money(a.net_profit)}</b></div>
					</div>
				</div>

				<div class="cs-card p-5 space-y-3">
					<h2 class="text-lg font-extrabold m-0">Dòng tiền thực thu &amp; Công nợ</h2>
					<div class="space-y-2 text-base">
						<div class="flex justify-between py-1.5 border-b border-[#E5DDD2]"><span>Thực thu tại quầy POS</span><b class="cs-num">${money(cf.pos_collected)}</b></div>
						<div class="flex justify-between py-1.5 border-b border-[#E5DDD2]"><span>Thực thu chuyển khoản / PayOS Online</span><b class="cs-num">${money(cf.payos_online_collected)}</b></div>
						<div class="flex justify-between py-1.5 border-b border-[#E5DDD2]"><span>Thực thu COD shipper đã nộp</span><b class="cs-num">${money(cf.cod_remitted_confirmed)}</b></div>
						<div class="flex justify-between py-1.5 border-b border-[#E5DDD2] text-[#C24141]"><span>(&minus;) Chi hoàn tiền trả hàng BORIS</span><b class="cs-num">${money(cf.boris_refund_paid)}</b></div>
						<div class="flex justify-between py-2 border-b border-[#E5DDD2] font-extrabold text-lg"><span>(=) Dòng tiền ròng thực nhận</span><b class="cs-num text-[#2E7D5B]">${money(cf.net_cash_flow)}</b></div>
						<div class="flex justify-between py-1.5 text-[#C86446]"><span>Công nợ phải thu (COD chưa nộp + Online chưa trả)</span><b class="cs-num">${money(cf.receivable_total)}</b></div>
					</div>
				</div>
			</div>

			<div class="grid grid-cols-1 lg:grid-cols-2 gap-5">
				<div class="cs-card p-5 space-y-2">
					<h3 class="text-lg font-extrabold m-0">Chốt ca POS hôm nay (3 chi nhánh)</h3>
					${closings.map((c) => `<div class="p-3 rounded-xl border border-[#E5DDD2] flex justify-between items-center text-sm">
						<div><b>${esc(c.store_name || c.pos_profile)}</b><div class="text-xs text-[#5A657C]">${esc(c.status_label)}</div></div>
						<b class="cs-num">${money(c.expected_cash)}</b>
					</div>`).join("")}
				</div>
				<div class="cs-card p-5 space-y-2">
					<h3 class="text-lg font-extrabold m-0">Hóa đơn công nợ phải thu / phải trả</h3>
					<div class="text-sm text-[#5A657C]">Phải thu khách hàng mở: <b>${rec.length}</b> · Phải trả NCC mở: <b>${pay.length}</b></div>
					${!rec.length && !pay.length ? '<div class="text-sm text-[#2E7D5B] font-bold py-3">Không có công nợ hóa đơn quá hạn.</div>' : `
						<div class="space-y-1.5 max-h-56 overflow-y-auto text-sm">
							${rec.map((r) => `<div class="flex justify-between p-2 rounded bg-[#FAF7F2]"><span>Phải thu: ${esc(r.customer_name)} (${esc(r.name)})</span><b class="cs-num text-[#C86446]">${money(r.outstanding_amount)}</b></div>`).join("")}
							${pay.map((p) => `<div class="flex justify-between p-2 rounded bg-[#FAF7F2]"><span>Phải trả: ${esc(p.supplier_name)} (${esc(p.name)})</span><b class="cs-num text-[#C24141]">${money(p.outstanding_amount)}</b></div>`).join("")}
						</div>`}
				</div>
			</div>
		`);
	}

	// =========================================================================
	// 9. RENDER CHI NHÁNH
	// =========================================================================
	function renderBranches(d) {
		const branches = d.branches || [];
		$("#panel-branches").html(`
			<div class="grid grid-cols-1 lg:grid-cols-3 gap-5">
				${branches.map((b) => `
					<div class="cs-card p-5 space-y-3">
						<div class="flex items-start justify-between gap-2">
							<div>
								<h3 class="text-lg font-extrabold text-[#1B2A4A] m-0">${esc(b.store_name)}</h3>
								<div class="text-xs text-[#5A657C]">${esc([b.district, b.city].filter(Boolean).join(", "))}</div>
							</div>
							<span class="px-2.5 py-0.5 rounded-full text-xs font-bold ${b.is_active ? "bg-[#EBF5F0] text-[#2E7D5B]" : "bg-[#E5DDD2] text-[#5A657C]"}">${b.is_active ? "Đang hoạt động" : "Tạm ngưng"}</span>
						</div>
						<div class="grid grid-cols-2 gap-2 text-sm bg-[#FAF7F2] p-3 rounded-xl">
							<div><span class="text-[#5A657C] text-xs block">Doanh thu kỳ</span><b class="cs-num text-[#1B2A4A]">${money(b.revenue)}</b></div>
							<div><span class="text-[#5A657C] text-xs block">Tồn kho</span><b class="cs-num">${num(b.stock_qty)} SP</b></div>
							<div><span class="text-[#5A657C] text-xs block">Quầy POS</span><b>${esc(b.pos_profile || "—")}</b></div>
							<div><span class="text-[#5A657C] text-xs block">Ca làm việc</span><b class="${b.open_shift ? "text-[#2E7D5B]" : "text-[#5A657C]"}">${b.open_shift ? "Đang mở" : "Chưa mở"}</b></div>
						</div>
						<div class="text-sm">
							<div>Quản lý: <b>${esc(b.manager_name)}</b></div>
							<div class="text-xs text-[#5A657C] mt-1">Nhân viên POS: ${b.staff.length ? b.staff.map((s) => esc(s.full_name)).join(", ") : "Chưa gắn nhân viên"}</div>
						</div>
						<button type="button" class="adm-edit-branch cs-btn cs-btn-sm cs-btn-outline w-full" data-store="${esc(b.name)}">Quản lý nhân sự &amp; cài đặt</button>
					</div>`).join("")}
			</div>
		`);
	}

	// =========================================================================
	// 10. RENDER BÁO CÁO (9 LOẠI BÁO CÁO + EXCEL / PDF)
	// =========================================================================
	function renderReports(d) {
		const headers = d.headers || [];
		const rows = d.rows || [];
		$("#panel-reports").html(`
			<div class="cs-card p-5 space-y-4">
				<div class="flex flex-wrap items-center justify-between gap-3">
					<div>
						<h2 class="text-xl font-extrabold m-0">${esc(d.title || "Báo cáo tổng hợp")}</h2>
						<p class="text-sm text-[#5A657C] m-0">Lọc theo ngày/tháng/năm, chi nhánh ở thanh trên và xuất file Excel (.xlsx) hoặc PDF khớp đúng dữ liệu</p>
					</div>
					<div class="flex flex-wrap items-center gap-2">
						<select id="rep-type-sel" class="min-h-[42px] px-3 text-sm font-bold border border-[#D4C8B8] rounded-xl bg-white">
							<option value="summary" ${state.reportType === "summary" ? "selected" : ""}>Tổng hợp P&amp;L &amp; KPI</option>
							<option value="stores" ${state.reportType === "stores" ? "selected" : ""}>Hiệu quả 3 chi nhánh</option>
							<option value="products" ${state.reportType === "products" ? "selected" : ""}>Sản phẩm &amp; Biên lợi nhuận</option>
							<option value="inventory" ${state.reportType === "inventory" ? "selected" : ""}>Tồn kho chi nhánh</option>
							<option value="suppliers" ${state.reportType === "suppliers" ? "selected" : ""}>Nhà cung cấp &amp; Công nợ</option>
							<option value="promotions" ${state.reportType === "promotions" ? "selected" : ""}>Hiệu quả Khuyến mãi &amp; Coupon</option>
							<option value="replenishment" ${state.reportType === "replenishment" ? "selected" : ""}>Đề xuất nhập hàng AI</option>
							<option value="cod" ${state.reportType === "cod" ? "selected" : ""}>Đối soát COD</option>
							<option value="staff" ${state.reportType === "staff" ? "selected" : ""}>Hiệu suất Nhân viên</option>
						</select>
						<button type="button" id="rep-dl-xlsx" class="cs-btn cs-btn-sm cs-btn-success">Tải Excel (.xlsx)</button>
						<button type="button" id="rep-dl-pdf" class="cs-btn cs-btn-sm cs-btn-accent">Tải PDF (.pdf)</button>
					</div>
				</div>
				<div class="overflow-x-auto">
					<table class="w-full text-sm">
						<thead><tr class="border-b border-[#E5DDD2] text-left text-[#5A657C]">${headers.map((h) => `<th class="py-2.5 pr-3">${esc(h)}</th>`).join("")}</tr></thead>
						<tbody>
							${!rows.length ? `<tr><td colspan="${headers.length || 1}" class="py-6 text-center text-[#5A657C]">Không có dữ liệu cho kỳ báo cáo này.</td></tr>`
								: rows.slice(0, 100).map((row) => `<tr class="border-b border-[#E5DDD2]">${row.map((c) => `<td class="py-2 pr-3 ${typeof c === "number" ? "font-bold cs-num" : ""}">${typeof c === "number" ? num(c) : esc(c)}</td>`).join("")}</tr>`).join("")}
						</tbody>
					</table>
				</div>
			</div>
		`);
	}

	// =========================================================================
	// 11. NGƯỜI DÙNG & 12. HỆ THỐNG (Admin only)
	// =========================================================================
	function renderUsers(d) {
		if (!IS_ADMIN) return;
		const users = d.users || [];
		$("#panel-users").html(`
			<div class="cs-card p-5 space-y-4">
				<div class="flex flex-wrap items-center justify-between gap-3">
					<div>
						<h2 class="text-xl font-extrabold m-0">Người dùng, Vai trò &amp; Phạm vi chi nhánh</h2>
						<p class="text-sm text-[#5A657C] m-0">Quản lý tài khoản và giới hạn phạm vi dữ liệu từng chi nhánh</p>
					</div>
					<button type="button" id="adm-new-user-btn" class="cs-btn cs-btn-sm cs-btn-primary">+ Tạo tài khoản</button>
				</div>
				<div class="overflow-x-auto">
					<table class="w-full text-sm">
						<thead><tr class="border-b border-[#E5DDD2] text-left text-[#5A657C]"><th class="py-2">Họ tên &amp; Email</th><th class="py-2">Vai trò</th><th class="py-2">Phạm vi chi nhánh</th><th class="py-2">Trạng thái</th><th class="py-2 text-right">Thao tác</th></tr></thead>
						<tbody>
							${users.map((u) => `<tr class="border-b border-[#E5DDD2]">
								<td class="py-2.5 font-bold">${esc(u.full_name)}<div class="text-xs font-normal text-[#5A657C]">${esc(u.name)}</div></td>
								<td class="py-2.5"><span class="px-2.5 py-0.5 rounded-full text-xs font-bold bg-[#EEF4FA] text-[#1B2A4A]">${esc(u.role_profile || (u.roles || []).join(", "))}</span></td>
								<td class="py-2.5 text-xs text-[#5A657C]">${u.allowed_stores.length ? u.allowed_stores.map(esc).join(", ") : "Toàn hệ thống"}</td>
								<td class="py-2.5"><span class="px-2 py-0.5 rounded-full text-xs font-bold ${u.enabled ? "bg-[#EBF5F0] text-[#2E7D5B]" : "bg-[#FCEEEE] text-[#C24141]"}">${u.enabled ? "Hoạt động" : "Đã khóa"}</span></td>
								<td class="py-2.5 text-right flex justify-end gap-2">
									<button type="button" class="adm-edit-user cs-btn cs-btn-sm cs-btn-outline" data-user="${esc(u.name)}">Phân quyền</button>
									${u.name !== "Administrator" ? `<button type="button" class="adm-toggle-user cs-btn cs-btn-sm cs-btn-outline" data-user="${esc(u.name)}" data-next="${u.enabled ? 0 : 1}">${u.enabled ? "Khóa" : "Mở"}</button>` : ""}
								</td>
							</tr>`).join("")}
						</tbody>
					</table>
				</div>
			</div>
		`);
	}

	function renderSystem(d) {
		if (!IS_ADMIN) return;
		const s = d.settings || {};
		const logs = d.activity_logs || [];
		const notifs = d.notifications || [];
		$("#panel-system").html(`
			<div class="grid grid-cols-1 lg:grid-cols-12 gap-5">
				<div class="lg:col-span-5 cs-card p-5 space-y-3">
					<h2 class="text-lg font-extrabold m-0">Cấu hình hệ thống MODAURA</h2>
					<div class="space-y-3 text-sm">
						<div><label class="font-bold block mb-1">Kho tổng mặc định</label><input type="text" value="${esc(s.central_warehouse)}" disabled class="w-full min-h-[40px] px-3 border rounded-xl bg-[#F2ECE3]"></div>
						<div class="grid grid-cols-2 gap-3">
							<div><label class="font-bold block mb-1">Hạn giữ đơn BOPIS (ngày)</label><input id="sys-bopis-days" type="number" value="${s.pickup_expiry_days}" class="w-full min-h-[40px] px-3 border border-[#D4C8B8] rounded-xl"></div>
							<div><label class="font-bold block mb-1">Hạn đổi trả BORIS (ngày)</label><input id="sys-boris-days" type="number" value="${s.return_window_days}" class="w-full min-h-[40px] px-3 border border-[#D4C8B8] rounded-xl"></div>
							<div><label class="font-bold block mb-1">Số lần giao tối đa</label><input id="sys-max-deliv" type="number" value="${s.max_delivery_attempts}" class="w-full min-h-[40px] px-3 border border-[#D4C8B8] rounded-xl"></div>
							<div><label class="font-bold block mb-1">Hạn mức giữ COD (đ)</label><input id="sys-cod-limit" type="number" value="${s.cod_hold_limit}" class="w-full min-h-[40px] px-3 border border-[#D4C8B8] rounded-xl"></div>
						</div>
						<div class="flex flex-wrap gap-4 pt-1">
							<label class="flex items-center gap-2 font-semibold"><input id="sys-payos" type="checkbox" ${s.payos_enabled ? "checked" : ""}> Bật PayOS QR</label>
							<label class="flex items-center gap-2 font-semibold"><input id="sys-ai" type="checkbox" ${s.ai_enabled ? "checked" : ""}> Bật AI dự báo nhập</label>
							<label class="flex items-center gap-2 font-semibold"><input id="sys-cod-rem" type="checkbox" ${s.cod_reminder_enabled ? "checked" : ""}> Nhắc nộp COD</label>
						</div>
						<button type="button" id="sys-save-btn" class="cs-btn cs-btn-primary w-full">Lưu cấu hình hệ thống</button>
					</div>
				</div>

				<div class="lg:col-span-7 space-y-5">
					<div class="cs-card p-5 space-y-2">
						<h3 class="text-lg font-extrabold m-0">Thông báo hệ thống gần đây (${notifs.length})</h3>
						<div class="space-y-1.5 max-h-40 overflow-y-auto text-sm">
							${!notifs.length ? '<div class="text-[#5A657C]">Chưa có thông báo mới.</div>' : notifs.map((n) => `<div class="p-2 rounded bg-[#FAF7F2] flex justify-between gap-2"><span>${esc(n.subject)}</span><span class="text-xs text-[#5A657C] shrink-0">${esc(n.creation)}</span></div>`).join("")}
						</div>
					</div>
					<div class="cs-card p-5 space-y-2">
						<h3 class="text-lg font-extrabold m-0">Nhật ký hoạt động (${logs.length})</h3>
						<div class="space-y-1.5 max-h-64 overflow-y-auto text-sm">
							${logs.map((l) => `<div class="p-2 rounded border border-[#E5DDD2] flex justify-between gap-2">
								<div><b>${esc(l.user)}</b>: ${esc(l.subject)}</div>
								<span class="text-xs text-[#5A657C] shrink-0">${esc(l.creation)}</span>
							</div>`).join("")}
						</div>
					</div>
				</div>
			</div>
		`);
	}

	// =========================================================================
	// DRILL-DOWN MODAL & TRỢ LÝ AI DRAWER
	// =========================================================================
	async function openDrilldown(metric, page = 1) {
		$("#adm-drilldown-modal").removeClass("hidden");
		$("#adm-drilldown-title").text("Đang tải chi tiết dữ liệu...");
		$("#adm-drilldown-body").html('<div class="py-10 text-center text-sm text-[#5A657C]">Đang truy vấn chứng từ từ ERPNext...</div>');
		try {
			const r = await frappe.call({
				method: "omni_retail.admin_console.get_kpi_drilldown",
				args: filterArgs({ metric, page, page_size: 20 }),
			});
			const d = r.message || {};
			$("#adm-drilldown-title").text(d.title || "Chi tiết dữ liệu");
			$("#adm-drilldown-meta").text(`Tổng ${num(d.total || 0)} bản ghi · Trang ${d.page || 1}`);
			const headers = d.headers || [];
			const rows = d.rows || [];
			const totalPages = Math.max(1, Math.ceil((d.total || 0) / (d.page_size || 20)));
			$("#adm-drilldown-body").html(`
				<div class="overflow-x-auto">
					<table class="w-full text-sm">
						<thead><tr class="border-b border-[#E5DDD2] text-left text-[#5A657C]">${headers.map((h) => `<th class="py-2 pr-3">${esc(h)}</th>`).join("")}</tr></thead>
						<tbody>
							${!rows.length ? `<tr><td colspan="${headers.length || 1}" class="py-8 text-center text-[#5A657C]">Không có bản ghi nào phát sinh.</td></tr>` :
								rows.map((row) => `<tr class="border-b border-[#E5DDD2]">${row.map((c) => `<td class="py-2 pr-3 ${typeof c === "number" ? "font-bold cs-num" : ""}">${typeof c === "number" ? num(c) : esc(c)}</td>`).join("")}</tr>`).join("")}
						</tbody>
					</table>
				</div>
				${totalPages > 1 ? `<div class="flex justify-end gap-2 mt-4">
					<button type="button" class="adm-dd-pg cs-btn cs-btn-sm cs-btn-outline" data-metric="${esc(metric)}" data-pg="${d.page - 1}" ${d.page <= 1 ? "disabled" : ""}>Trước</button>
					<button type="button" class="adm-dd-pg cs-btn cs-btn-sm cs-btn-outline" data-metric="${esc(metric)}" data-pg="${d.page + 1}" ${d.page >= totalPages ? "disabled" : ""}>Sau</button>
				</div>` : ""}
			`);
		} catch (e) {
			$("#adm-drilldown-body").html(`<div class="py-8 text-center text-sm text-[#C24141]">${esc((e && e.message) || "Không thể tải chi tiết.")}</div>`);
		}
	}

	function formatInlineAiMd(str) {
		return esc(str || "")
			.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+|\/[^\s)]+)\)/g, (_, label, url) => {
				const extra = url.startsWith("/boss#") ? "" : ' target="_blank" rel="noopener noreferrer"';
				return `<a href="${url}"${extra} class="underline font-bold text-[#1B2A4A] hover:text-[#B8860B]">${label}</a>`;
			})
			.replace(/\*\*(.+?)\*\*/g, "<b>$1</b>")
			.replace(/`([^`]+)`/g, '<code class="px-1 py-0.5 rounded bg-[#F2ECE3] text-[#1B2A4A] text-xs font-bold">$1</code>')
			.replace(/\*(.+?)\*/g, "<em>$1</em>");
	}

	function formatAiMarkdown(text) {
		const lines = String(text || "").split(/\r?\n/);
		const blocks = [];
		let i = 0;
		while (i < lines.length) {
			const line = lines[i].trim();
			const nextLine = i + 1 < lines.length ? lines[i + 1].trim() : "";
			const isTableStart =
				line.includes("|") &&
				nextLine.includes("|") &&
				/^\|?[\s:-]+\|[\s|:-]*$/.test(nextLine);
			if (isTableStart) {
				const splitCells = (row) =>
					row
						.replace(/^\|/, "")
						.replace(/\|$/, "")
						.split("|")
						.map((c) => c.trim());
				const headers = splitCells(line);
				i += 2;
				const bodyRows = [];
				while (i < lines.length && lines[i].trim().includes("|") && lines[i].trim() !== "") {
					bodyRows.push(splitCells(lines[i].trim()));
					i += 1;
				}
				const thead = `<thead><tr class="bg-[#F2ECE3] text-[#1B2A4A]">${headers
					.map((h) => `<th class="px-2 py-1.5 text-left font-bold border-b border-[#D4C8B8] whitespace-nowrap">${formatInlineAiMd(h)}</th>`)
					.join("")}</tr></thead>`;
				const tbody = `<tbody>${bodyRows
					.map(
						(cells) =>
							`<tr class="border-b border-[#E5DDD2] last:border-b-0">${headers
								.map((_, idx) => `<td class="px-2 py-1.5 align-top whitespace-nowrap">${formatInlineAiMd(cells[idx] || "")}</td>`)
								.join("")}</tr>`
					)
					.join("")}</tbody>`;
				blocks.push(`<div class="overflow-x-auto my-2 rounded-lg border border-[#E5DDD2] bg-white"><table class="w-full text-xs border-collapse">${thead}${tbody}</table></div>`);
				continue;
			}
			blocks.push(formatInlineAiMd(lines[i]));
			i += 1;
		}
		return blocks.join("<br>").replace(/<\/div><br>/g, "</div>").replace(/<br><div class="overflow-x-auto/g, '<div class="overflow-x-auto');
	}

	function slugifyRoute(segment) {
		return String(segment || "")
			.trim()
			.toLowerCase()
			.replace(/[^a-z0-9]+/g, "-")
			.replace(/^-|-$/g, "");
	}

	function actionToUrl(action) {
		if (!action) return "";
		if (typeof action.url === "string" && action.url) return action.url;
		const r = Array.isArray(action.route) ? action.route : [];
		if (!r.length) return "";
		if (r[0] === "Form" && r[1]) {
			return `/app/${slugifyRoute(r[1])}${r[2] ? "/" + encodeURIComponent(r[2]) : ""}`;
		}
		if (r[0] === "List" && r[1]) {
			if (r[2] === "Kanban" && r[3]) {
				return `/app/${slugifyRoute(r[1])}/view/kanban/${encodeURIComponent(r[3])}`;
			}
			let url = `/app/${slugifyRoute(r[1])}`;
			if (action.filters && typeof action.filters === "object") {
				const qs = Object.entries(action.filters)
					.map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(v)}`)
					.join("&");
				if (qs) url += `?${qs}`;
			}
			return url;
		}
		if (r[0] === "query-report" && r[1]) {
			return `/app/query-report/${encodeURIComponent(r[1])}`;
		}
		return `/app/${r.map(slugifyRoute).join("/")}`;
	}

	function renderAiMessages() {
		const $box = $("#adm-ai-messages");
		if (!state.aiHistory.length) {
			$box.html(`
				<div class="p-4 rounded-xl bg-[#FAF7F2] border border-[#E5DDD2] space-y-2 text-[#5A657C]">
					<div class="font-extrabold text-[#1B2A4A]">Trợ lý AI Quản trị MODAURA</div>
					<p class="m-0 text-xs">Truy vấn trực tiếp doanh thu, chi nhánh, tồn kho, AI đề xuất nhập hàng, công nợ nhà cung cấp và đơn hàng chậm theo dữ liệu thực.</p>
				</div>
			`);
			return;
		}
		$box.html(
			state.aiHistory
				.map((m) => {
					if (m.role === "user") {
						return `<div class="flex justify-end"><div class="max-w-[85%] px-3.5 py-2.5 rounded-2xl rounded-tr-sm bg-[#1B2A4A] text-white">${esc(m.content)}</div></div>`;
					}
					const actionsHtml = (m.actions || [])
						.map((a) => {
							const href = actionToUrl(a);
							if (!href) return "";
							const isBossInPage = href.startsWith("/boss#");
							const targetAttr = isBossInPage ? "" : ' target="_blank" rel="noopener noreferrer"';
							return `<a href="${esc(href)}"${targetAttr} class="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-bold bg-[#1B2A4A] text-white hover:bg-[#2A3F6A] transition no-underline">${esc(a.label || href)} →</a>`;
						})
						.filter(Boolean)
						.join("");
					return `<div class="space-y-1.5">
						<div class="p-3.5 rounded-2xl rounded-tl-sm bg-[#FAF7F2] border border-[#E5DDD2] text-[#1B2A4A] leading-relaxed">${formatAiMarkdown(m.content)}</div>
						${actionsHtml ? `<div class="flex flex-wrap gap-1.5 px-1">${actionsHtml}</div>` : ""}
						${m.as_of || (m.tools_used && m.tools_used.length) ? `<div class="text-[11px] text-[#8A94A6] px-1">Nguồn: ${esc((m.tools_used || []).join(", ") || "Hệ thống")} · Lúc ${esc(m.as_of || "")}</div>` : ""}
					</div>`;
				})
				.join("")
		);
		$box.scrollTop($box[0].scrollHeight);
	}

	async function openAiDrawer() {
		state.aiOpen = true;
		$("#adm-ai-open-btn").attr("aria-expanded", "true").hide();
		$("#adm-ai-drawer").removeClass("hidden");
		$("#adm-ai-input").trigger("focus");
		renderAiMessages();
		if (!state.aiPromptsLoaded) {
			try {
				const r = await frappe.call({ method: "omni_retail.assistant.api.get_assistant_context", args: { route: "boss" } });
				const ctx = r.message || {};
				state.aiPromptsLoaded = true;
				$("#adm-ai-subtitle").text(ctx.ai_ready ? "Trợ lý AI và tra cứu ERP" : "Truy vấn ERP trực tiếp (Read-only)");
				$("#adm-ai-prompts").html(
					(ctx.quick_prompts || [])
						.map((p) => `<button type="button" class="adm-ai-chip px-2.5 py-1 rounded-full text-xs font-bold bg-white border border-[#D4C8B8] text-[#1B2A4A] hover:bg-[#F2ECE3]" data-msg="${esc(p.message || p.label)}" data-guide="${esc(p.guide_id || "")}">${esc(p.label)}</button>`)
						.join("")
				);
			} catch (e) {}
		}
	}

	async function sendAiQuestion(message, guideId = "") {
		const text = (message || "").trim();
		if (!text && !guideId) return;
		state.aiHistory.push({ role: "user", content: text || guideId });
		renderAiMessages();
		$("#adm-ai-input").val("");
		$("#adm-ai-send").prop("disabled", true).text("Đang xử lý...");
		try {
			const r = await frappe.call({
				method: "omni_retail.assistant.api.chat",
				args: {
					message: text,
					guide_id: guideId || undefined,
					route: "boss",
					history: JSON.stringify(state.aiHistory.slice(-6).map((m) => ({ role: m.role, content: m.content }))),
				},
			});
			const res = r.message || {};
			state.aiHistory.push({
				role: "assistant",
				content: res.reply || "Không có phản hồi.",
				actions: res.actions || [],
				tools_used: res.tools_used || [],
				as_of: res.as_of || "",
			});
			renderAiMessages();
		} catch (e) {
			state.aiHistory.push({ role: "assistant", content: (e && e.message) || "Không thể truy vấn dữ liệu lúc này." });
			renderAiMessages();
		} finally {
			$("#adm-ai-send").prop("disabled", false).text("Gửi");
		}
	}

	// =========================================================================
	// GLOBAL & SECTION EVENTS
	// =========================================================================
	function downloadReport(kind) {
		const rt = state.section === "replenishment" ? "replenishment" : state.section === "reports" ? state.reportType : "summary";
		const endpoint = kind === "xlsx" ? "omni_retail.admin_console.export_admin_report_xlsx" : "omni_retail.admin_console.export_admin_report_pdf";
		const qs = $.param({
			report_type: rt,
			preset: state.preset,
			from_date: state.preset === "custom" ? state.fromDate : "",
			to_date: state.preset === "custom" ? state.toDate : "",
			store: state.section === "replenishment" ? state.repStore : state.store || "",
		});
		window.open(`/api/method/${endpoint}?${qs}`, "_blank");
	}

	$("[data-portal-nav]").on("click", function (e) {
		const href = $(this).attr("href") || "";
		if (href.startsWith("#")) {
			e.preventDefault();
			setActiveSection(href.slice(1));
		}
	});
	$("#admin-console-root").on("click", "[data-jump-sec]", function () {
		setActiveSection($(this).data("jump-sec"));
	});
	$("#admin-console-root").on("click", "[data-drilldown]", function () {
		openDrilldown($(this).data("drilldown"), 1);
	});
	$("#admin-console-root").on("click", ".adm-retry-btn", function () {
		loadSection($(this).data("sec"));
	});
	$("#adm-drilldown-close").on("click", () => $("#adm-drilldown-modal").addClass("hidden"));
	$("#adm-drilldown-body").on("click", ".adm-dd-pg", function () {
		openDrilldown($(this).data("metric"), Number($(this).data("pg")));
	});

	$("#adm-ai-open-btn").on("click", openAiDrawer);
	function closeAiDrawer() {
		state.aiOpen = false;
		$("#adm-ai-drawer").addClass("hidden");
		$("#adm-ai-open-btn").attr("aria-expanded", "false").show().trigger("focus");
	}
	$("#adm-ai-close").on("click", closeAiDrawer);
	$(document).on("keydown", (event) => {
		if (state.aiOpen && event.key === "Escape") closeAiDrawer();
	});
	$("#adm-ai-prompts").on("click", ".adm-ai-chip", function () {
		sendAiQuestion($(this).data("msg"), $(this).data("guide"));
	});
	$("#adm-ai-messages").on("click", 'a[href^="/boss#"]', function (e) {
		const href = $(this).attr("href") || "";
		const sec = href.slice("/boss#".length);
		if (sec) {
			e.preventDefault();
			setActiveSection(sec);
			closeAiDrawer();
		}
	});
	$("#adm-ai-form").on("submit", function (e) {
		e.preventDefault();
		sendAiQuestion($("#adm-ai-input").val());
	});

	$(".adm-preset-btn").on("click", function () {
		state.preset = $(this).data("preset");
		$(".adm-preset-btn").removeClass("cs-btn-primary").addClass("cs-btn-outline");
		$(this).removeClass("cs-btn-outline").addClass("cs-btn-primary");
		loadSection(state.section);
	});
	$("#adm-apply-custom-date").on("click", function () {
		state.fromDate = $("#adm-from-date").val();
		state.toDate = $("#adm-to-date").val();
		if (!state.fromDate || !state.toDate) return;
		state.preset = "custom";
		$(".adm-preset-btn").removeClass("cs-btn-primary").addClass("cs-btn-outline");
		loadSection(state.section);
	});
	$("#adm-store-filter").on("change", function () {
		state.store = $(this).val() || "";
		loadSection(state.section);
	});
	$("#adm-channel-filter").on("change", function () {
		state.channel = $(this).val() || "all";
		loadSection(state.section);
	});
	$("#adm-refresh-btn").on("click", () => loadSection(state.section));
	$("#adm-export-xlsx-btn").on("click", () => downloadReport("xlsx"));
	$("#adm-export-pdf-btn").on("click", () => downloadReport("pdf"));

	// Pagination generic handler
	$root.on("click", ".adm-pager", function () {
		const key = $(this).data("pg-key");
		const pg = Number($(this).data("pg"));
		if (!key || pg < 1) return;
		state[key] = pg;
		if (state.section === "sales" && state.cache.sales) renderSales(state.cache.sales);
		if (state.section === "products" && state.cache.products) renderProducts(state.cache.products);
		if (state.section === "stock-entry" && state.cache.transfers) renderTransfers();
		if (state.section === "inventory" && state.cache.inventory) renderInventory(state.cache.inventory);
		if (state.section === "suppliers" && state.cache.suppliers) renderSuppliers(state.cache.suppliers);
	});

	// Dashboard top products switch
	$root.on("click", ".adm-top-btn", function () {
		state.topMetric = $(this).data("top-metric");
		if (state.cache.dashboard) renderDashboard(state.cache.dashboard);
	});

	// Sales interactions
	$root.on("click", ".adm-sales-tab", function () {
		state.salesSubtab = $(this).data("sales-tab");
		if (state.cache.sales) renderSales(state.cache.sales);
	});
	$root.on("click", "#sales-filter-go", function () {
		state.salesSearch = $("#sales-search-inp").val() || "";
		state.salesChannel = $("#sales-channel-sel").val() || "all";
		state.salesPage = 1;
		loadSection("sales");
	});
	$root.on("input", "#cust-search-inp", function () {
		state.custSearch = $(this).val() || "";
		state.custPage = 1;
		if (state.cache.sales) renderSales(state.cache.sales);
	});
	$root.on("input", "#promo-search-inp", function () {
		state.promoSearch = $(this).val() || "";
		if (state.cache.sales) renderSales(state.cache.sales);
	});
	$root.on("change", "#promo-kind-sel, #promo-chan-sel", function () {
		state.promoKind = $("#promo-kind-sel").val() || "all";
		state.promoChannel = $("#promo-chan-sel").val() || "all";
		if (state.cache.sales) renderSales(state.cache.sales);
	});
	$root.on("click", ".adm-cust-history", function () {
		const cust = $(this).data("cust");
		frappe.call({ method: "omni_retail.role_dashboards.get_customer_purchase_history", args: { customer: cust } })
			.then((r) => {
				const d = r.message || {};
				const rows = d.history || [];
				$("#adm-drilldown-modal").removeClass("hidden");
				$("#adm-drilldown-title").text(`Lịch sử mua hàng: ${d.customer_name || cust}`);
				$("#adm-drilldown-meta").text(`${rows.length} giao dịch gần nhất`);
				$("#adm-drilldown-body").html(
					!rows.length ? '<div class="py-6 text-center text-[#5A657C]">Chưa phát sinh đơn hàng.</div>' :
					`<table class="w-full text-sm"><thead><tr class="border-b text-left text-[#5A657C]"><th class="py-2">Chứng từ</th><th class="py-2">Kênh</th><th class="py-2">Ngày</th><th class="py-2">Trạng thái</th><th class="py-2 text-right">Tổng tiền</th></tr></thead><tbody>` +
					rows.map((h) => `<tr class="border-b"><td class="py-2 font-bold">${esc(h.name)}</td><td class="py-2">${esc(h.channel)}</td><td class="py-2">${esc(h.date)}</td><td class="py-2">${esc(h.status)}</td><td class="py-2 text-right font-bold cs-num">${money(h.grand_total)}</td></tr>`).join("") +
					`</tbody></table>`
				);
			}).catch(showErr);
	});
	$root.on("click", ".adm-toggle-rule", function () {
		frappe.call({
			method: "omni_retail.admin_console.toggle_pricing_rule",
			args: { name: $(this).data("name"), disable: $(this).data("next") },
		}).then(() => loadSection("sales")).catch(showErr);
	});

	function openPromoModal(existingCoupon = null) {
		const d = state.cache.sales || {};
		const igs = ["", ...(d.item_groups || [])];
		frappe.prompt(
			[
				{ fieldname: "title", label: "Tên chương trình / Khuyến mãi", fieldtype: "Data", default: existingCoupon ? existingCoupon.coupon_name : "", reqd: 1 },
				{ fieldname: "promo_kind", label: "Phân loại", fieldtype: "Select", options: ["Coupon", "Voucher", "Promotion"], default: existingCoupon ? existingCoupon.promo_kind : "Coupon", reqd: 1 },
				{ fieldname: "coupon_code", label: "Mã ưu đãi (để trống nếu là Promotion tự động)", fieldtype: "Data", default: existingCoupon ? existingCoupon.coupon_code : "" },
				{ fieldname: "apply_channel", label: "Kênh áp dụng", fieldtype: "Select", options: ["Tất cả kênh", "POS", "Online"], default: existingCoupon ? existingCoupon.apply_channel : "Tất cả kênh", reqd: 1 },
				{ fieldname: "rate_or_discount", label: "Hình thức giảm", fieldtype: "Select", options: ["Discount Percentage", "Discount Amount"], default: existingCoupon && existingCoupon.discount_amount_rule > 0 ? "Discount Amount" : "Discount Percentage", reqd: 1 },
				{ fieldname: "discount_percentage", label: "Mức giảm (%)", fieldtype: "Float", default: existingCoupon ? existingCoupon.discount_percentage : 10 },
				{ fieldname: "discount_amount", label: "Số tiền giảm cố định (đ)", fieldtype: "Currency", default: existingCoupon ? existingCoupon.discount_amount_rule : 0 },
				{ fieldname: "apply_on", label: "Phạm vi áp dụng", fieldtype: "Select", options: ["Transaction", "Item Group"], default: existingCoupon ? existingCoupon.apply_on : "Transaction" },
				{ fieldname: "target_item_group", label: "Nhóm hàng (nếu chọn Item Group)", fieldtype: "Select", options: igs, default: "" },
				{ fieldname: "min_amt", label: "Giá trị đơn tối thiểu (đ)", fieldtype: "Currency", default: existingCoupon ? existingCoupon.min_amt : 0 },
				{ fieldname: "maximum_use", label: "Tổng lượt dùng tối đa", fieldtype: "Int", default: existingCoupon ? existingCoupon.maximum_use : 100 },
				{ fieldname: "max_uses_per_customer", label: "Giới hạn lượt / khách (0 = không giới hạn)", fieldtype: "Int", default: existingCoupon ? existingCoupon.max_uses_per_customer : 0 },
				{ fieldname: "customer", label: "Khách hàng cụ thể (nếu là Voucher cá nhân)", fieldtype: "Data", default: existingCoupon ? existingCoupon.customer : "" },
				{ fieldname: "valid_from", label: "Từ ngày", fieldtype: "Date", default: (existingCoupon && existingCoupon.valid_from) || frappe.datetime.get_today() },
				{ fieldname: "valid_upto", label: "Đến ngày", fieldtype: "Date", default: existingCoupon ? existingCoupon.valid_upto : "" },
				{ fieldname: "allow_stacking", label: "Cho phép cộng dồn", fieldtype: "Check", default: 0 },
			],
			(vals) => {
				if (existingCoupon) {
					vals.pricing_rule = existingCoupon.pricing_rule;
					vals.coupon_doc_name = existingCoupon.name;
				}
				frappe.call({ method: "omni_retail.admin_console.save_promotion_bundle", args: { payload_json: JSON.stringify(vals) } })
					.then(() => {
						frappe.show_alert({ message: "Đã đồng bộ khuyến mãi lên POS & Website", indicator: "green" });
						loadSection("sales");
					}).catch(showErr);
			},
			existingCoupon ? `Cập nhật mã ${existingCoupon.coupon_code}` : "Tạo Khuyến mãi / Coupon / Voucher"
		);
	}

	$root.on("click", "#adm-new-promo-btn", () => openPromoModal(null));
	$root.on("click", ".adm-edit-coupon", function () {
		const code = $(this).data("code");
		const cc = ((state.cache.sales && state.cache.sales.coupons) || []).find((x) => x.coupon_code === code);
		if (cc) openPromoModal(cc);
	});

	// Products interactions
	$root.on("click", "#prod-filter-go", function () {
		state.productSearch = $("#prod-search-inp").val() || "";
		state.productGroup = $("#prod-group-sel").val() || "";
		state.productPage = 1;
		loadSection("products");
	});
	$root.on("click", ".adm-edit-price", function () {
		const code = $(this).data("code");
		const cur = $(this).data("price");
		frappe.prompt(
			[{ fieldname: "new_rate", label: `Giá bán mới cho ${$(this).data("name")} (${code})`, fieldtype: "Currency", default: cur, reqd: 1 }],
			(v) => {
				frappe.call({ method: "omni_retail.admin_console.update_item_selling_price", args: { item_code: code, new_rate: v.new_rate } })
					.then(() => { frappe.show_alert({ message: `Đã cập nhật giá bán ${code}`, indicator: "green" }); loadSection("products"); })
					.catch(showErr);
			},
			"Cập nhật giá bán"
		);
	});

	// Inventory interactions
	$root.on("click", "#inv-filter-go", function () {
		state.invSearch = $("#inv-search-inp").val() || "";
		state.invOnlyAlerts = $("#inv-alerts-chk").is(":checked") ? 1 : 0;
		state.invPage = 1;
		loadSection("inventory");
	});
	$root.on("click", ".adm-stock-audit", function () {
		const code = $(this).data("code");
		const wh = $(this).data("wh");
		const cur = $(this).data("qty");
		frappe.prompt(
			[
				{ fieldname: "counted_qty", label: `Số lượng thực tế (${code} tại ${wh})`, fieldtype: "Float", default: cur, reqd: 1 },
				{ fieldname: "reason", label: "Lý do kiểm kê", fieldtype: "Data", default: "Kiểm kê định kỳ" },
			],
			(v) => {
				frappe.call({
					method: "omni_retail.admin_console.create_quick_stock_audit",
					args: { warehouse: wh, item_code: code, counted_qty: v.counted_qty, reason: v.reason },
				}).then((r) => {
					frappe.show_alert({ message: r.message && r.message.changed ? "Đã điều chỉnh tồn kho thực tế" : "Tồn kho đã khớp", indicator: "green" });
					loadSection("inventory");
				}).catch(showErr);
			},
			"Kiểm kê nhanh tồn kho"
		);
	});
	$root.on("click", ".adm-approve-plan", function () {
		const plan = $(this).data("plan");
		frappe.confirm("Duyệt kế hoạch nhập hàng và tạo đơn đặt hàng NCC?", () => {
			frappe.call({ method: "omni_retail.boss_hub.boss_approve_purchase_plan", args: { plan_name: plan }, freeze: true })
				.then(() => { frappe.show_alert({ message: "Đã duyệt kế hoạch nhập hàng", indicator: "green" }); loadSection(state.section); })
				.catch(showErr);
		});
	});
	$root.on("click", ".adm-reject-plan", function () {
		const plan = $(this).data("plan");
		frappe.confirm("Từ chối kế hoạch nhập hàng này?", () => {
			frappe.call({ method: "omni_retail.boss_hub.boss_reject_purchase_plan", args: { plan_name: plan } })
				.then(() => { frappe.show_alert({ message: "Đã từ chối kế hoạch", indicator: "orange" }); loadSection(state.section); })
				.catch(showErr);
		});
	});

	// Suppliers interactions
	$root.on("click", ".adm-sup-tab", function () {
		state.supSubtab = $(this).data("sup-tab");
		if (state.cache.suppliers) renderSuppliers(state.cache.suppliers);
	});
	$root.on("click", "#sup-filter-go", function () {
		state.supSearch = $("#sup-search-inp").val() || "";
		state.supStatus = $("#sup-status-sel").val() || "all";
		state.supPage = 1;
		loadSection("suppliers");
	});
	$root.on("click", ".adm-sup-tx", function () {
		const sup = $(this).data("sup");
		frappe.call({ method: "omni_retail.admin_console.get_supplier_transactions", args: { supplier: sup } })
			.then((r) => {
				const d = r.message || {};
				$("#adm-drilldown-modal").removeClass("hidden");
				$("#adm-drilldown-title").text(`Lịch sử giao dịch NCC: ${d.supplier_name || sup}`);
				$("#adm-drilldown-meta").text(`PO: ${(d.purchase_orders || []).length} · Phiếu nhập: ${(d.purchase_receipts || []).length} · Hóa đơn: ${(d.purchase_invoices || []).length}`);
				$("#adm-drilldown-body").html(`
					<div class="space-y-4 text-sm">
						<div><h4 class="font-extrabold mb-1">Đơn đặt hàng (PO)</h4>
							${!(d.purchase_orders || []).length ? '<div class="text-[#5A657C]">Chưa có PO.</div>' : `<table class="w-full"><thead><tr class="border-b text-left"><th>Mã</th><th>Ngày</th><th>Nhận</th><th class="text-right">Giá trị</th></tr></thead><tbody>${d.purchase_orders.map((p) => `<tr class="border-b"><td class="py-1.5 font-bold">${esc(p.name)}</td><td>${esc(p.transaction_date)}</td><td>${p.per_received}%</td><td class="text-right font-bold cs-num">${money(p.base_grand_total)}</td></tr>`).join("")}</tbody></table>`}
						</div>
						<div><h4 class="font-extrabold mb-1">Phiếu nhập kho (PR)</h4>
							${!(d.purchase_receipts || []).length ? '<div class="text-[#5A657C]">Chưa có phiếu nhập.</div>' : `<table class="w-full"><thead><tr class="border-b text-left"><th>Mã</th><th>Ngày</th><th>SL</th><th class="text-right">Giá trị</th></tr></thead><tbody>${d.purchase_receipts.map((p) => `<tr class="border-b"><td class="py-1.5 font-bold">${esc(p.name)}</td><td>${esc(p.posting_date)}</td><td>${num(p.total_qty)}</td><td class="text-right font-bold cs-num">${money(p.base_grand_total)}</td></tr>`).join("")}</tbody></table>`}
						</div>
						<div><h4 class="font-extrabold mb-1">Hóa đơn mua &amp; Công nợ (PI)</h4>
							${!(d.purchase_invoices || []).length ? '<div class="text-[#5A657C]">Chưa có hóa đơn.</div>' : `<table class="w-full"><thead><tr class="border-b text-left"><th>Mã</th><th>Ngày</th><th>Trạng thái</th><th class="text-right">Còn nợ</th></tr></thead><tbody>${d.purchase_invoices.map((p) => `<tr class="border-b"><td class="py-1.5 font-bold">${esc(p.name)}</td><td>${esc(p.posting_date)}</td><td>${esc(p.status)}</td><td class="text-right font-bold text-[#C24141] cs-num">${money(p.outstanding_amount)}</td></tr>`).join("")}</tbody></table>`}
						</div>
					</div>
				`);
			}).catch(showErr);
	});
	function openSupplierModal(supObj = null) {
		const groups = (state.cache.suppliers && state.cache.suppliers.supplier_groups) || ["Local"];
		frappe.prompt(
			[
				{ fieldname: "supplier_name", label: "Tên doanh nghiệp NCC", fieldtype: "Data", default: supObj ? supObj.supplier_name : "", reqd: 1 },
				{ fieldname: "supplier_group", label: "Nhóm NCC", fieldtype: "Select", options: groups, default: supObj ? supObj.supplier_group : groups[0] },
				{ fieldname: "contact_person", label: "Người liên hệ", fieldtype: "Data", default: supObj && supObj.contact_person !== "—" ? supObj.contact_person : "" },
				{ fieldname: "phone", label: "Số điện thoại", fieldtype: "Data", default: supObj ? supObj.phone : "" },
				{ fieldname: "email", label: "Email nhận PO", fieldtype: "Data", default: supObj ? supObj.email : "" },
				{ fieldname: "address", label: "Địa chỉ", fieldtype: "Data", default: supObj ? supObj.address : "" },
				{ fieldname: "product_categories", label: "Nhóm hàng cung cấp", fieldtype: "Data", default: supObj ? supObj.product_categories : "" },
				{ fieldname: "cooperation_status", label: "Trạng thái hợp tác", fieldtype: "Select", options: ["Đang hợp tác", "Tạm ngưng", "Ngừng hợp tác"], default: supObj ? supObj.cooperation_status : "Đang hợp tác" },
				{ fieldname: "rating", label: "Đánh giá hiệu quả (1–5)", fieldtype: "Float", default: supObj && supObj.rating ? supObj.rating : 5 },
			],
			(v) => {
				if (supObj) v.name = supObj.name;
				frappe.call({ method: "omni_retail.admin_console.save_supplier_profile", args: v })
					.then(() => { frappe.show_alert({ message: "Đã lưu thông tin nhà cung cấp", indicator: "green" }); loadSection("suppliers"); })
					.catch(showErr);
			},
			supObj ? `Cập nhật NCC: ${supObj.supplier_name}` : "Thêm Nhà cung cấp mới"
		);
	}
	$root.on("click", "#adm-new-sup-btn", () => openSupplierModal(null));
	$root.on("click", ".adm-sup-edit", function () {
		const sup = ((state.cache.suppliers && state.cache.suppliers.suppliers) || []).find((x) => x.name === $(this).data("sup"));
		if (sup) openSupplierModal(sup);
	});

	// AI Replenishment interactions
	$root.on("submit", "#rep-filters", function (e) {
		e.preventDefault();
		state.repSearch = $("#rep-search-inp").val() || "";
		state.repStore = $("#rep-store-sel").val() || "";
		state.repSupplier = $("#rep-sup-sel").val() || "";
		state.repPriority = $("#rep-prio-sel").val() || "all";
		loadSection("replenishment");
	});
	$root.on("input", ".rep-qty-inp", function () {
		state.repEdits[$(this).data("code")] = Math.max(0, Number($(this).val() || 0));
	});
	$root.on("change", ".rep-row-chk", function () {
		state.repSelected[$(this).data("code")] = $(this).is(":checked");
		syncRepSelection();
	});
	$root.on("change", "#rep-check-all", function () {
		const checked = $(this).is(":checked");
		$(".rep-row-chk").each(function () {
			$(this).prop("checked", checked);
			state.repSelected[$(this).data("code")] = checked;
		});
		syncRepSelection();
	});
	$root.on("click", "#rep-create-po-btn", function () {
		const recs = (state.cache.replenishment && state.cache.replenishment.recommendations) || [];
		const chosen = [];
		$(".rep-row-chk:checked").each(function () {
			const code = $(this).data("code");
			const r = recs.find((x) => x.item_code === code);
			if (!r) return;
			const qty = Number($(`.rep-qty-inp[data-code="${CSS.escape(code)}"]`).val() || r.suggested_qty || 0);
			if (qty > 0) chosen.push({ item_code: code, qty, supplier: r.supplier, rate: r.rate, target_warehouse: r.target_warehouse });
		});
		if (!chosen.length) return frappe.msgprint("Vui lòng chọn ít nhất 1 SKU có số lượng > 0.");
		frappe.confirm(`Tạo Đơn đặt hàng (PO) Nháp cho ${chosen.length} SKU đã chọn?`, () => {
			frappe.call({
				method: "omni_retail.admin_console.create_po_from_replenishment",
				args: { items_json: JSON.stringify(chosen), submit_po: 0 },
				freeze: true,
			}).then((res) => {
				const pos = (res.message && res.message.created) || [];
				frappe.msgprint({
					title: "Đã tạo Đơn đặt hàng (Nháp)",
					indicator: "green",
					message: pos.map((p) => `<a href="/app/purchase-order/${encodeURIComponent(p.name)}" class="underline font-bold text-[#1B2A4A] hover:text-[#B8860B]">${esc(p.name)}</a> (${esc(p.supplier)}): ${money(p.grand_total)}`).join("<br>"),
				});
				loadSection("replenishment");
			}).catch(showErr);
		});
	});

	// Delivery & COD interactions
	$root.on("click", ".adm-deliv-tab", function () {
		state.deliverySubtab = $(this).data("deliv-tab");
		if (state.cache.delivery) renderDelivery(state.cache.delivery);
	});
	$root.on("click", ".adm-dispatch-filter", function () {
		state.dispatchStatusFilter = $(this).data("filter") || "all";
		state.expandChangeStoreSo = null;
		if (state.cache.delivery) renderDelivery(state.cache.delivery);
	});
	$root.on("click", ".adm-select-dispatch", function () {
		state.selectedDispatchSo = $(this).data("so");
		state.expandChangeStoreSo = null;
		if (state.cache.delivery) renderDelivery(state.cache.delivery);
	});
	$root.on("click", ".adm-toggle-change-store", function () {
		const so = $(this).data("so");
		state.expandChangeStoreSo = state.expandChangeStoreSo === so ? null : so;
		if (state.cache.delivery) renderDelivery(state.cache.delivery);
	});
	$root.on("click", ".adm-assign-store", function () {
		const so = $(this).data("so");
		const args = { sales_order_name: so, store_name: $(this).data("store"), routing_reason: $(this).data("reason") };
		frappe.call({ method: "omni_retail.boss_hub.boss_assign_order", args, freeze: true, freeze_message: "Đang chia đơn về chi nhánh..." })
			.then(() => {
				state.selectedDispatchSo = so;
				state.expandChangeStoreSo = null;
				if (state.dispatchStatusFilter === "pending") {
					state.dispatchStatusFilter = "processing";
				}
				frappe.show_alert({ message: "Đã chia về chi nhánh — Đơn chuyển sang Đang xử lý", indicator: "green" });
				loadSection("delivery");
			})
			.catch(showErr);
	});
	$root.on("click", ".adm-confirm-ready", function () {
		const so = $(this).data("so");
		const store = $(this).data("store") || "";
		const reason = $(this).data("reason") || "";
		frappe.call({
			method: "omni_retail.boss_hub.boss_confirm_ready_to_ship",
			args: { sales_order_name: so, store_name: store || undefined, routing_reason: reason || undefined },
			freeze: true,
			freeze_message: "Đang xác nhận đơn & lưu lịch sử...",
		})
			.then(() => {
				state.selectedDispatchSo = so;
				state.expandChangeStoreSo = null;
				if (state.dispatchStatusFilter === "pending" || state.dispatchStatusFilter === "processing") {
					state.dispatchStatusFilter = "ready";
				}
				frappe.show_alert({ message: "Đã xác nhận đơn và chuyển sang Sẵn sàng giao hàng", indicator: "green" });
				loadSection("delivery");
			})
			.catch(showErr);
	});
	$root.on("click", ".adm-assign-shipper", function () {
		const so = $(this).data("so");
		const shipper = $(`.adm-shipper-sel[data-so="${so}"]`).val();
		if (!shipper) return frappe.msgprint("Vui lòng chọn shipper.");
		frappe.call({ method: "omni_retail.boss_hub.boss_assign_shipper", args: { sales_order_name: so, shipper_user: shipper }, freeze: true })
			.then(() => { frappe.show_alert({ message: "Đã gán shipper", indicator: "green" }); loadSection("delivery"); })
			.catch(showErr);
	});
	$root.on("click", ".adm-push-ghn", function () {
		const so = $(this).data("so");
		frappe.confirm(`Đẩy đơn <b>${esc(so)}</b> sang Giao Hàng Nhanh (GHN Sandbox)?`, () => {
			frappe.call({
				method: "omni_retail.shipping.ghn.create_ghn_order",
				args: { sales_order_name: so },
				freeze: true,
				freeze_message: "Đang tạo vận đơn trên GHN...",
			}).then((res) => {
				const d = res.message || {};
				frappe.msgprint({
					title: "Đã tạo vận đơn GHN",
					indicator: "green",
					message: `Đơn <b>${esc(so)}</b> đã được đẩy sang GHN.<br>Chi nhánh lấy hàng: <b>${esc(d.branch_name || "")}</b> (Shop ID: <b>${esc(d.shop_id || "")}</b>)<br>Mã vận đơn: <b>${esc(d.order_code)}</b><br>Phí vận chuyển dự kiến: <b>${money(d.total_fee)}</b>`,
				});
				loadSection("delivery");
			}).catch(showErr);
		});
	});
	$root.on("click", ".adm-confirm-cod", function () {
		const rem = $(this).data("remit");
		frappe.confirm("Duyệt phiếu đối soát COD và tất toán công nợ?", () => {
			frappe.call({ method: "omni_retail.boss_hub.boss_confirm_cod_remittance", args: { remittance_name: rem }, freeze: true })
				.then(() => { frappe.show_alert({ message: "Đã duyệt đối soát COD", indicator: "green" }); loadSection("delivery"); })
				.catch(showErr);
		});
	});

	// Branches interactions
	$root.on("click", ".adm-edit-branch", function () {
		const storeName = $(this).data("store");
		const d = state.cache.branches || {};
		const b = (d.branches || []).find((x) => x.name === storeName);
		const candidates = d.staff_candidates || [];
		if (!b) return;
		const userOpts = ["", ...candidates.map((c) => c.user)];
		frappe.prompt(
			[
				{ fieldname: "manager", label: "Quản lý chi nhánh", fieldtype: "Select", options: userOpts, default: b.manager || "" },
				{ fieldname: "staff_csv", label: "Email nhân viên POS (cách nhau dấu phẩy)", fieldtype: "Data", default: (b.staff || []).map((s) => s.user).join(", ") },
				{ fieldname: "is_active", label: "Đang hoạt động", fieldtype: "Check", default: b.is_active },
			],
			(v) => {
				const staffList = String(v.staff_csv || "").split(",").map((x) => x.trim()).filter(Boolean);
				frappe.call({
					method: "omni_retail.admin_console.update_branch_assignment",
					args: { store_name: storeName, manager: v.manager, staff_users: JSON.stringify(staffList), is_active: v.is_active ? 1 : 0 },
				}).then(() => { frappe.show_alert({ message: "Đã cập nhật chi nhánh", indicator: "green" }); loadSection("branches"); })
					.catch(showErr);
			},
			`Cấu hình ${b.store_name}`
		);
	});

	// Reports interactions
	$root.on("change", "#rep-type-sel", function () {
		state.reportType = $(this).val();
		loadSection("reports");
	});
	$root.on("click", "#rep-dl-xlsx", () => downloadReport("xlsx"));
	$root.on("click", "#rep-dl-pdf", () => downloadReport("pdf"));

	// Users interactions (Admin only)
	$root.on("click", ".adm-toggle-user", function () {
		frappe.call({
			method: "omni_retail.admin_console.update_user_access",
			args: { user_email: $(this).data("user"), enabled: $(this).data("next") },
		}).then(() => loadSection("users")).catch(showErr);
	});
	$root.on("click", ".adm-edit-user", function () {
		const email = $(this).data("user");
		const d = state.cache.users || {};
		const u = (d.users || []).find((x) => x.name === email);
		if (!u) return;
		frappe.prompt(
			[
				{ fieldname: "role_profile", label: "Vai trò hệ thống", fieldtype: "Select", options: d.role_profiles || [], default: u.role_profile || "" },
				{ fieldname: "stores_csv", label: "Phạm vi chi nhánh (cách nhau dấu phẩy, để trống = toàn hệ thống)", fieldtype: "Data", default: (u.allowed_stores || []).join(", ") },
			],
			(v) => {
				const stores = String(v.stores_csv || "").split(",").map((x) => x.trim()).filter(Boolean);
				frappe.call({
					method: "omni_retail.admin_console.update_user_access",
					args: { user_email: email, role_profile: v.role_profile, allowed_stores: JSON.stringify(stores) },
				}).then(() => { frappe.show_alert({ message: "Đã cập nhật phân quyền người dùng", indicator: "green" }); loadSection("users"); })
					.catch(showErr);
			},
			`Phân quyền: ${u.full_name}`
		);
	});
	$root.on("click", "#adm-new-user-btn", function () {
		const d = state.cache.users || {};
		frappe.prompt(
			[
				{ fieldname: "email", label: "Email đăng nhập", fieldtype: "Data", reqd: 1 },
				{ fieldname: "first_name", label: "Họ và tên", fieldtype: "Data", reqd: 1 },
				{ fieldname: "password", label: "Mật khẩu", fieldtype: "Password", reqd: 1 },
				{ fieldname: "role_profile", label: "Vai trò", fieldtype: "Select", options: d.role_profiles || [], reqd: 1 },
			],
			(v) => {
				frappe.call({ method: "omni_retail.admin_console.create_staff_user", args: v })
					.then(() => { frappe.show_alert({ message: "Đã tạo tài khoản mới", indicator: "green" }); loadSection("users"); })
					.catch(showErr);
			},
			"Tạo tài khoản nhân viên mới"
		);
	});

	// System settings save
	$root.on("click", "#sys-save-btn", function () {
		const payload = {
			pickup_expiry_days: Number($("#sys-bopis-days").val() || 5),
			return_window_days: Number($("#sys-boris-days").val() || 7),
			max_delivery_attempts: Number($("#sys-max-deliv").val() || 3),
			cod_hold_limit: Number($("#sys-cod-limit").val() || 0),
			payos_enabled: $("#sys-payos").is(":checked") ? 1 : 0,
			ai_enabled: $("#sys-ai").is(":checked") ? 1 : 0,
			cod_reminder_enabled: $("#sys-cod-rem").is(":checked") ? 1 : 0,
		};
		frappe.call({ method: "omni_retail.admin_console.save_system_settings", args: { settings_json: JSON.stringify(payload) } })
			.then(() => { frappe.show_alert({ message: "Đã lưu cấu hình hệ thống", indicator: "green" }); loadSection("system"); })
			.catch(showErr);
	});

	function openHashSection() {
		setActiveSection(window.location.hash.slice(1), false);
	}
	window.addEventListener("hashchange", openHashSection);
	openHashSection();
});
