frappe.pages["omni-dashboard"].on_page_load = function (wrapper) {
	wrapper.omni_dashboard = new OmniDashboard(wrapper);
};

frappe.pages["omni-dashboard"].on_page_show = function (wrapper) {
	wrapper.omni_dashboard.load();
};

const format_vnd = (value) =>
	`${new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 0 }).format(Math.round(Number(value) || 0))} đ`;

const format_num = (value) =>
	new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 2 }).format(Number(value) || 0);

const format_duration = (mins) => {
	if (mins === null || mins === undefined || Number.isNaN(Number(mins))) {
		return "Chưa có dữ liệu";
	}
	const total = Math.max(0, Math.round(Number(mins)));
	if (total >= 1440) {
		const days = Math.floor(total / 1440);
		const hours = Math.floor((total % 1440) / 60);
		return hours > 0 ? `${days} ngày ${hours} giờ` : `${days} ngày`;
	}
	if (total >= 60) {
		const hours = Math.floor(total / 60);
		const rem = total % 60;
		return rem > 0 ? `${hours} giờ ${rem} phút` : `${hours} giờ`;
	}
	return `${total} phút`;
};

const esc = (v) => frappe.utils.escape_html(v == null ? "" : String(v));

const ORDER_STATUS_TONES = {
	"Chờ xác nhận": "warning",
	"Đang xử lý": "info",
	"Sẵn sàng giao hàng": "info",
	"Sẵn sàng nhận tại điểm bán": "info",
	"Đang giao hàng": "primary",
	"Thành công": "success",
	"Giao thất bại": "danger",
	"Đã hủy": "danger",
	"Đã trả hàng": "danger",
};

class OmniDashboard {
	constructor(wrapper) {
		this.page = frappe.ui.make_app_page({
			parent: wrapper,
			title: __("Bảng điều hành quản trị MODAURA"),
			single_column: true,
		});
		this.$root = $(wrapper).find(".layout-main");
		this.charts = {};
		this.activeTab = "store_comparison";
		this.chartMode = "trend";
		this.codScope = "today";
		this.topProductMode = "by_revenue";
		this.invAlertFilter = "all";
		this.opsFilter = "all";
		this.selectedDispatchOrder = null;
		this.dispatchDetailCache = {};
		this.filters = {
			preset: "last_7",
			from_date: "",
			to_date: "",
			store: "",
			item_group: "",
			item_code: "",
			payment_method: "",
			sort_by: "revenue",
			inventory_warehouse: "",
		};
		this.render_shell();
		this.bind_events();
		this.page.set_primary_action(__("Làm mới"), () => this.load(), "refresh");
		this.page.add_inner_button(__("Xuất CSV / Excel"), () => this.export_active_csv());
	}

	render_shell() {
		this.$root.html(`
			<div class="omni-dashboard">
				<main class="omni-dashboard-main">
						<div class="omni-dashboard-breadcrumb"><span>MODAURA</span><i class="fa fa-angle-right"></i><b>Tổng quan</b></div>
						<header class="omni-home-heading"><div><span class="omni-home-eyebrow">TRANG CHỦ / TỔNG QUAN</span><h2>Tổng quan kinh doanh</h2><p>Theo dõi hoạt động cửa hàng, đơn online và luân chuyển hàng hóa trong ngày.</p></div>
							<div class="omni-home-actions"><select data-home-period aria-label="Khoảng thời gian"><option value="today">Hôm nay</option><option value="last_7" selected>7 ngày</option><option value="week">Tuần này</option><option value="month">Tháng này</option><option value="last_30">30 ngày</option></select><button type="button" class="btn btn-primary" data-home-route="point-of-sale">＋ Tạo đơn hàng</button></div>
						</header>
						<section class="omni-home-stats" data-home-stats aria-label="Chỉ số kinh doanh"></section>
						<div class="omni-home-row">
							<section class="omni-home-card omni-home-chart"><div class="omni-home-card-head"><div><h3 data-chart-title>Doanh thu đa kênh</h3><p data-chart-caption>So sánh bán tại quầy và cửa hàng online</p></div><div class="omni-home-chart-tools"><span><i></i>Tổng doanh thu</span><div class="omni-home-range" data-chart-modes><button type="button" class="active" data-chart-mode="trend">Doanh thu</button><button type="button" data-chart-mode="channel">Theo kênh</button><button type="button" data-chart-mode="store">Theo điểm bán</button></div></div></div><div id="omni-trend-chart" class="omni-dashboard-chart"></div></section>
							<section class="omni-home-card omni-home-quick"><div class="omni-home-card-head"><div><h3>Thao tác nhanh</h3><p>Nghiệp vụ thường dùng</p></div></div><div class="omni-home-quick-grid"><button type="button" data-home-route="point-of-sale"><span class="omni-home-icon"><i class="fa fa-shopping-cart"></i></span><span><b>Mở POS</b><small>Bán hàng tại quầy</small></span></button><button type="button" data-open-doctype="Transfer Plan"><span class="omni-home-icon"><i class="fa fa-exchange"></i></span><span><b>Kế hoạch chuyển hàng</b><small>Điều phối giữa điểm bán</small></span></button><button type="button" data-open-doctype="Purchase Plan"><span class="omni-home-icon"><i class="fa fa-shopping-bag"></i></span><span><b>Kế hoạch mua AI</b><small>Dự báo &amp; đề xuất nhập</small></span></button><button type="button" data-open-doctype="Lot Receipt"><span class="omni-home-icon"><i class="fa fa-cubes"></i></span><span><b>Nhập hàng theo lô</b><small>Nhận và cộng tồn kho</small></span></button></div></section>
						</div>
						<div class="omni-home-row omni-home-row-bottom"><section class="omni-home-card"><div class="omni-home-card-head"><div><h3>Đơn hàng cần chú ý</h3><p>Đơn từ POS và kênh online</p></div><button class="omni-home-link" type="button" data-open-doctype="Sales Order">Tất cả đơn hàng →</button></div><div data-home-orders></div></section><section class="omni-home-card"><div class="omni-home-card-head"><div><h3>Kế hoạch chuyển hàng</h3><p>Theo dõi điều phối giữa kho và điểm bán</p></div><button class="omni-home-link" type="button" data-open-doctype="Transfer Plan">Mở kế hoạch →</button></div><div data-home-transfer-plans></div></section></div>
						<footer class="omni-home-footer"><span>Giao diện quản trị MODAURA · Dữ liệu hệ thống</span><button type="button" data-export-section="store_comparison">Xuất báo cáo</button></footer>
				<details class="omni-advanced">
					<summary>Phân tích nâng cao &amp; công cụ vận hành</summary>
					<div class="omni-advanced-content">
						<div class="omni-store-pills" data-store-pills></div>
						<div class="omni-today-stats" data-today-stats></div>
						<div class="omni-table-wrap" data-today-table style="margin-top:12px;"></div>
						<div class="omni-section-divider" id="omni-reconcile-section"><div><h3>Đối soát doanh thu, dòng tiền COD &amp; KPI quản trị</h3><span data-period-label class="omni-period-badge"></span></div>
							<div class="omni-inline-controls"><button type="button" class="btn btn-xs btn-default" data-open-doctype="POS Closing Entry">Đóng ca POS</button><button type="button" class="btn btn-xs btn-default" data-open-doctype="COD Remittance">Phiếu COD</button><button type="button" class="btn btn-xs btn-primary" data-export-section="store_comparison">Xuất CSV / Excel</button></div></div>
						<section class="frappe-card omni-filter-card">
							<div class="omni-preset-bar" data-presets><button type="button" data-preset="today">Hôm nay</button><button type="button" data-preset="last_7" class="active">7 ngày</button><button type="button" data-preset="week">Tuần này</button><button type="button" data-preset="month">Tháng này</button><button type="button" data-preset="quarter">Quý này</button><button type="button" data-preset="year">Năm nay</button><button type="button" data-preset="last_30">30 ngày</button></div>
							<div class="omni-filter-grid"><label><span>Từ ngày</span><input type="date" data-filter="from_date"></label><label><span>Đến ngày</span><input type="date" data-filter="to_date"></label><label><span>Điểm bán / Kho</span><select data-filter="store"><option value="">Toàn hệ thống</option></select></label><label><span>Nhóm sản phẩm</span><select data-filter="item_group"><option value="">Tất cả nhóm</option></select></label><label><span>Sản phẩm</span><select data-filter="item_code"><option value="">Tất cả sản phẩm</option></select></label><label><span>Phương thức TT</span><select data-filter="payment_method"><option value="">Tất cả</option></select></label><div class="omni-filter-actions"><button type="button" class="btn btn-sm btn-primary" data-apply-filters>Lọc</button><button type="button" class="btn btn-sm btn-default" data-reset-filters>Đặt lại</button></div></div>
						</section>
						<section class="frappe-card omni-cod-panel" data-accrual-panel></section>
						<section class="frappe-card omni-cod-panel" data-cod-panel></section>
						<section class="frappe-card omni-cod-panel" data-daily-reconcile></section>
						<div class="omni-kpi-grid" data-kpis></div>
						<div class="omni-exec-grid"><section class="frappe-card omni-dashboard-panel" data-order-analytics></section><section class="frappe-card omni-dashboard-panel" data-top-products></section></div>
						<div class="omni-tabs-bar" data-tabs><button type="button" class="active" data-tab="store_comparison">Doanh thu theo cửa hàng</button><button type="button" data-tab="product_analysis">Phân tích doanh thu SP</button><button type="button" data-tab="price_comparison">So sánh giá nhập &amp; bán</button><button type="button" data-tab="inventory">Tồn kho theo POS</button><button type="button" data-tab="operations">Điều phối đơn &amp; Shipper</button></div>
						<section class="frappe-card omni-dashboard-panel omni-tab-panel" data-tab-content></section>
					</div>
				</details>
					</main>
			</div>
		`);
		this.$root.closest(".page-container").addClass("omni-dashboard-page");
	}

	bind_events() {
		this.$root.on("click", "[data-store-pills] button", (e) => {
			const val = $(e.currentTarget).attr("data-store-val") || "";
			this.select_store(val);
		});

		this.$root.on("click", "[data-select-store]", (e) => {
			const val = $(e.currentTarget).attr("data-select-store") || "";
			if (!val || val === "__unassigned__") return;
			this.select_store(this.filters.store === val ? "" : val);
		});

		this.$root.on("click", "[data-scroll-reconcile]", () => {
			const el = document.getElementById("omni-reconcile-section");
			if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
		});

		this.$root.on("change", "[data-home-period]", (e) => {
			this.filters.preset = $(e.currentTarget).val() || "last_7";
			this.filters.from_date = "";
			this.filters.to_date = "";
			this.$root.find("[data-presets] button").removeClass("active").filter(`[data-preset='${this.filters.preset}']`).addClass("active");
			this.load();
		});

		this.$root.on("click", "[data-home-route]", (e) => {
			const route = $(e.currentTarget).attr("data-home-route");
			if (route) frappe.set_route(route);
		});

		this.$root.on("click", "[data-dashboard-route]", (e) => {
			const route = $(e.currentTarget).attr("data-dashboard-route");
			if (route) frappe.set_route(...route.split("/"));
		});

		this.$root.on("click", "[data-home-order]", (e) => {
			const name = $(e.currentTarget).attr("data-home-order");
			if (name) frappe.set_route("Form", "Sales Order", name);
		});

		this.$root.on("click", "[data-open-transfer-plan]", (e) => {
			const name = $(e.currentTarget).attr("data-open-transfer-plan");
			if (name) frappe.set_route("Form", "Transfer Plan", name);
		});

		this.$root.on("click", "summary", (e) => {
			const details = e.currentTarget.parentElement;
			window.setTimeout(() => {
				if (details && details.open) this.render_advanced_sections();
			}, 0);
		});

		this.$root.on("click", "[data-presets] button", (e) => {
			const preset = $(e.currentTarget).attr("data-preset");
			this.filters.preset = preset;
			this.filters.from_date = "";
			this.filters.to_date = "";
			this.$root.find("[data-presets] button").removeClass("active");
			$(e.currentTarget).addClass("active");
			this.load();
		});

		this.$root.on("change", "[data-filter='from_date'], [data-filter='to_date']", () => {
			const f = this.$root.find("[data-filter='from_date']").val();
			const t = this.$root.find("[data-filter='to_date']").val();
			if (f && t) {
				this.filters.preset = "custom";
				this.filters.from_date = f;
				this.filters.to_date = t;
				this.$root.find("[data-presets] button").removeClass("active");
			}
		});

		this.$root.on("click", "[data-apply-filters]", () => {
			this.sync_filters_from_dom();
			this.load();
		});

		this.$root.on("click", "[data-reset-filters]", () => {
			this.filters = {
				preset: "last_7",
				from_date: "",
				to_date: "",
				store: "",
				item_group: "",
				item_code: "",
				payment_method: "",
				sort_by: "revenue",
				inventory_warehouse: "",
			};
			this.invAlertFilter = "all";
			this.$root.find("[data-presets] button").removeClass("active").filter("[data-preset='last_7']").addClass("active");
			this.$root.find("[data-filter]").val("");
			this.load();
		});

		this.$root.on("click", "[data-cod-scope]", (e) => {
			this.codScope = $(e.currentTarget).attr("data-cod-scope") || "today";
			this.render_cod_cashflow();
		});

		this.$root.on("click", "[data-approve-cod]", (e) => {
			const name = $(e.currentTarget).attr("data-approve-cod");
			if (!name) return;
			frappe.confirm(`Xác nhận duyệt phiếu nộp tiền COD <b>${esc(name)}</b> (tạo Payment Entry &amp; xóa công nợ COD)?`, () => {
				frappe.call({
					method: "omni_retail.omni_retail.page.omni_dashboard.revenue_analytics.approve_cod_remittance",
					args: { name },
					freeze: true,
					freeze_message: `Đang duyệt phiếu ${name}...`,
				}).then(() => {
					frappe.show_alert({ message: `Đã duyệt phiếu ${name}.`, indicator: "green" });
					this.load();
				});
			});
		});

		this.$root.on("click", "[data-chart-mode]", (e) => {
			this.chartMode = $(e.currentTarget).attr("data-chart-mode") || "trend";
			this.$root.find("[data-chart-modes] button").removeClass("active");
			$(e.currentTarget).addClass("active");
			this.render_main_chart();
		});

		this.$root.on("click", "[data-top-mode]", (e) => {
			this.topProductMode = $(e.currentTarget).attr("data-top-mode") || "by_revenue";
			this.render_top_products();
		});

		this.$root.on("click", "[data-order-status]", (e) => {
			const status = $(e.currentTarget).attr("data-order-status");
			if (!status) return;
			frappe.set_route("List", "Sales Order", {
				omni_is_online: 1,
				omni_status: status,
			});
		});

		this.$root.on("click", "[data-tabs] button", (e) => {
			this.activeTab = $(e.currentTarget).attr("data-tab");
			this.$root.find("[data-tabs] button").removeClass("active");
			$(e.currentTarget).addClass("active");
			this.render_active_tab();
		});

		this.$root.on("change", "[data-sort-products]", (e) => {
			this.filters.sort_by = $(e.currentTarget).val();
			this.load();
		});

		this.$root.on("change", "[data-inv-warehouse]", (e) => {
			this.filters.inventory_warehouse = $(e.currentTarget).val();
			this.load();
		});

		this.$root.on("click", "[data-inv-alert]", (e) => {
			this.invAlertFilter = $(e.currentTarget).attr("data-inv-alert");
			this.render_active_tab();
		});

		this.$root.on("click", "[data-export-section]", (e) => {
			const section = $(e.currentTarget).attr("data-export-section");
			this.export_active_csv(section);
		});

		this.$root.on("click", "[data-open-sle]", (e) => {
			const itemCode = $(e.currentTarget).attr("data-item-code");
			const wh = $(e.currentTarget).attr("data-warehouse");
			this.open_stock_ledger_dialog(itemCode, wh);
		});

		this.$root.on("click", "[data-open-doctype]", (e) => {
			frappe.set_route("List", $(e.currentTarget).attr("data-open-doctype"));
		});

		this.$root.on("click", "[data-auto-route]", () => {
			frappe.confirm("Tự động gán chi nhánh tối ưu nhất (đủ tồn kho) và tự động điều phối Shipper cho tất cả đơn chưa chia?", () => {
				frappe.call({
					method: "omni_retail.orders.dispatch.auto_route_pending_orders",
					freeze: true,
					freeze_message: "Đang điều phối chi nhánh & Shipper...",
				}).then((r) => {
					const res = r.message || {};
					const nRouted = (res.routed || []).length;
					const nShipper = (res.dispatched_shipper || []).length;
					const nWait = (res.waiting_shipper || []).length;
					frappe.show_alert({
						message: `Đã chia ${nRouted} đơn về POS · Tự động giao Shipper: ${nShipper} · Chờ điều phối thủ công: ${nWait}.`,
						indicator: nWait > 0 ? "orange" : "green",
					});
					this.load();
				});
			});
		});

		this.$root.on("click", "[data-create-shipper]", () => {
			if (window.omni_dispatch) window.omni_dispatch.openCreateShipperDialog(() => this.load());
		});

		this.$root.on("click", "[data-toggle-shipper-accept]", (e) => {
			const user = $(e.currentTarget).attr("data-user");
			const nextVal = Number($(e.currentTarget).attr("data-next"));
			frappe.call({
				method: "omni_retail.orders.dispatch.update_pos_shipper_status",
				args: { shipper_user: user, can_accept_orders: nextVal },
				freeze: true,
			}).then(() => {
				frappe.show_alert({ message: "Đã cập nhật trạng thái nhận đơn của Shipper.", indicator: "green" });
				this.load();
			});
		});

		this.$root.on("click", "[data-toggle-shipper-active]", (e) => {
			const user = $(e.currentTarget).attr("data-user");
			const nextVal = Number($(e.currentTarget).attr("data-next"));
			frappe.call({
				method: "omni_retail.orders.dispatch.update_pos_shipper_status",
				args: { shipper_user: user, is_active: nextVal },
				freeze: true,
			}).then(() => {
				frappe.show_alert({ message: "Đã cập nhật trạng thái hoạt động của Shipper.", indicator: "green" });
				this.load();
			});
		});

		this.$root.on("click", "[data-route-order]", (e) => {
			const name = $(e.currentTarget).attr("data-route-order");
			if (window.omni_dispatch) window.omni_dispatch.openStoreRoutingDialog(name, () => this.load());
		});

		this.$root.on("click", "[data-shipper-order]", (e) => {
			const name = $(e.currentTarget).attr("data-shipper-order");
			if (window.omni_dispatch) window.omni_dispatch.openShipperDispatchDialog(name, () => this.load());
		});

		this.$root.on("click", "[data-ops-filter]", (e) => {
			this.opsFilter = $(e.currentTarget).attr("data-ops-filter") || "all";
			this.selectedDispatchOrder = null;
			this.render_active_tab();
		});

		this.$root.on("click", "[data-select-dispatch]", (e) => {
			const name = $(e.currentTarget).attr("data-select-dispatch");
			if (!name) return;
			this.selectedDispatchOrder = name;
			this.$root.find("[data-select-dispatch]").removeClass("is-selected");
			$(e.currentTarget).addClass("is-selected");
			this.load_dispatch_detail(name);
		});

		this.$root.on("click", "[data-split-assign-store]", (e) => {
			const $btn = $(e.currentTarget);
			const soName = $btn.attr("data-order");
			const storeName = $btn.attr("data-store");
			const reason = $btn.attr("data-reason") || "";
			if (!soName || !storeName) return;
			frappe.call({
				method: "omni_retail.orders.dispatch.assign_order_to_store",
				args: {
					sales_order_name: soName,
					store_name: storeName,
					auto_reserve: 1,
					routing_reason: reason,
				},
				freeze: true,
				freeze_message: `Đang chia đơn ${soName} về ${storeName}...`,
			}).then(() => {
				delete this.dispatchDetailCache[soName];
				frappe.show_alert({ message: `Đã chia đơn ${soName} về ${storeName}.`, indicator: "green" });
				this.load();
			});
		});

		this.$root.on("click", "[data-split-assign-shipper]", (e) => {
			const $btn = $(e.currentTarget);
			const soName = $btn.attr("data-order");
			const shipperUser = $btn.attr("data-shipper");
			if (!soName || !shipperUser) return;
			frappe.call({
				method: "omni_retail.orders.dispatch.assign_shipper_to_order",
				args: {
					sales_order_name: soName,
					shipper_user: shipperUser,
					dispatch_immediately: 1,
				},
				freeze: true,
				freeze_message: `Đang gán Shipper cho đơn ${soName}...`,
			}).then((res) => {
				const msg = res.message || {};
				delete this.dispatchDetailCache[soName];
				frappe.show_alert({
					message: `Đã gán ${msg.shipper_name || shipperUser} giao đơn ${soName}.`,
					indicator: "green",
				});
				this.load();
			});
		});
	}

	select_store(val) {
		this.filters.store = val || "";
		this.filters.inventory_warehouse = "";
		this.$root.find("[data-filter='store']").val(this.filters.store);
		this.load();
	}

	sync_filters_from_dom() {
		const f = this.$root.find("[data-filter='from_date']").val();
		const t = this.$root.find("[data-filter='to_date']").val();
		if (this.filters.preset === "custom" && f && t) {
			this.filters.from_date = f;
			this.filters.to_date = t;
		}
		this.filters.store = this.$root.find("[data-filter='store']").val() || "";
		this.filters.item_group = this.$root.find("[data-filter='item_group']").val() || "";
		this.filters.item_code = this.$root.find("[data-filter='item_code']").val() || "";
		this.filters.payment_method = this.$root.find("[data-filter='payment_method']").val() || "";
	}

	load() {
		const revenueRequest = frappe.call({
				method: "omni_retail.omni_retail.page.omni_dashboard.revenue_analytics.get_revenue_dashboard",
				args: this.filters,
				freeze: true,
				freeze_message: __("Đang tải dữ liệu quản trị..."),
			});
		const homeRequest = frappe.call({
			method: "omni_retail.omni_retail.page.omni_dashboard.omni_dashboard.get_dashboard_home_data",
			}).catch(() => ({ message: { recent_orders: [], transfer_plans: [], can_view_transfer_plans: false } }));
		return Promise.all([revenueRequest, homeRequest]).then(([res, home]) => {
			this.revData = res.message || {};
			this.homeData = home.message || {};
			this.populate_filter_options();
			this.render();
		});
	}

	populate_filter_options() {
		const f = (this.revData && this.revData.filters) || {};
		const period = (this.revData && this.revData.period) || {};
		const scope = (this.revData && this.revData.scope) || {};

		if (period.from_date) this.$root.find("[data-filter='from_date']").val(period.from_date);
		if (period.to_date) this.$root.find("[data-filter='to_date']").val(period.to_date);
		this.$root.find("[data-period-label]").text(
			period.from_date
				? `Kỳ lọc: ${frappe.datetime.str_to_user(period.from_date)} → ${frappe.datetime.str_to_user(period.to_date)}`
				: ""
		);

		const fillSelect = (sel, items, placeholder, valueKey, labelKey, currentVal) => {
			const $s = this.$root.find(sel);
			const opts = [];
			if (placeholder !== null) opts.push(`<option value="">${esc(placeholder)}</option>`);
			(items || []).forEach((it) => {
				const v = typeof it === "string" ? it : it[valueKey];
				const l = typeof it === "string" ? it : it[labelKey];
				opts.push(`<option value="${esc(v)}">${esc(l)}</option>`);
			});
			$s.html(opts.join("")).val(currentVal || "");
		};

		fillSelect(
			"[data-filter='store']",
			f.stores,
			scope.is_restricted ? "Điểm bán được phân quyền" : "Toàn hệ thống",
			"value",
			"label",
			this.filters.store
		);
		fillSelect("[data-filter='item_group']", f.item_groups, "Tất cả nhóm", null, null, this.filters.item_group);
		fillSelect(
			"[data-filter='item_code']",
			(f.items || []).map((i) => ({ value: i.name, label: `${i.name} — ${i.item_name}` })),
			"Tất cả sản phẩm",
			"value",
			"label",
			this.filters.item_code
		);
		fillSelect("[data-filter='payment_method']", f.payment_methods, "Tất cả", null, null, this.filters.payment_method);
	}

	render() {
		this.render_home();
		this.render_main_chart();
		if (this.$root.find(".omni-advanced").prop("open")) this.render_advanced_sections();
	}

	render_advanced_sections() {
		this.render_today_summary();
		this.render_accrual_summary();
		this.render_cod_cashflow();
		this.render_daily_reconciliation();
		this.render_kpis();
		this.render_order_analytics();
		this.render_top_products();
		this.render_active_tab();
	}

	render_home() {
		const today = this.revData.today_summary || {};
		const analytics = this.revData.order_analytics || {};
		const lowStock = Number(today.low_stock_alerts || 0);
		const lowStores = (today.by_store || []).filter((row) => Number(row.low_stock_count || 0) > 0).length;
		const codCount = Number(today.cod_held_count || 0);
		const inProgress = Number(analytics.in_progress || 0);
		this.$root.find("[data-home-period]").val(this.filters.preset || "last_7");
		this.$root.find("[data-sidebar-order-count]").text(format_num(analytics.total || inProgress));
		this.$root.find("[data-home-stats]").html(`
			<article class="omni-home-stat"><div class="omni-home-stat-label">Doanh thu hôm nay<span class="omni-home-icon"><i class="fa fa-money"></i></span></div><strong>${format_vnd(today.net_revenue)}</strong><small>POS ${format_vnd(today.pos_revenue)} · Online ${format_vnd(today.web_revenue)}</small></article>
			<article class="omni-home-stat"><div class="omni-home-stat-label">Đơn cần xử lý<span class="omni-home-icon"><i class="fa fa-list-ul"></i></span></div><strong>${format_num(inProgress)}</strong><small>${format_num(analytics.by_status?.find((row) => row.status === "Chờ xác nhận")?.count || 0)} chờ xác nhận · ${format_num(inProgress)} đang xử lý</small></article>
			<article class="omni-home-stat"><div class="omni-home-stat-label">Hàng cần bổ sung<span class="omni-home-icon"><i class="fa fa-cubes"></i></span></div><strong>${format_num(lowStock)} mã hàng</strong><small>${format_num(lowStores)} điểm bán dưới tồn kho tối thiểu</small></article>
			<article class="omni-home-stat"><div class="omni-home-stat-label">COD chờ đối soát<span class="omni-home-icon"><i class="fa fa-truck"></i></span></div><strong>${format_num(codCount)} phiếu</strong><small>Shipper cần bàn giao tiền · ${format_vnd(today.cod_held_amount)}</small></article>
		`);
		const orders = this.homeData?.recent_orders || [];
		this.$root.find("[data-home-orders]").html(!orders.length
			? '<div class="omni-home-empty">Chưa có đơn hàng để hiển thị.</div>'
			: `<div class="omni-home-table-wrap"><table class="omni-home-table"><thead><tr><th>MÃ ĐƠN</th><th>KHÁCH HÀNG</th><th>KÊNH</th><th>THÀNH TIỀN</th><th>TRẠNG THÁI</th></tr></thead><tbody>${orders.map((order) => {
				const status = order.omni_status || order.status || "Đang xử lý";
				const tone = ORDER_STATUS_TONES[status] || "info";
				return `<tr><td><button type="button" class="omni-order-link" data-home-order="${esc(order.name)}">${esc(order.name)}</button></td><td>${esc(order.customer_name || order.customer || "Khách lẻ")}</td><td>${Number(order.omni_is_online) === 1 ? "Cửa hàng online" : "POS / cửa hàng"}</td><td>${format_vnd(order.grand_total)}</td><td><span class="omni-badge is-${tone}">${esc(status)}</span></td></tr>`;
			}).join("")}</tbody></table></div>`);
		const plans = this.homeData?.transfer_plans || [];
		const canViewPlans = Boolean(this.homeData?.can_view_transfer_plans);
		this.$root.find("[data-home-transfer-plans]").html(!canViewPlans
			? '<div class="omni-home-empty">Tài khoản hiện không có quyền xem kế hoạch chuyển hàng.</div>'
			: !plans.length
				? '<div class="omni-home-empty">Chưa có kế hoạch chuyển hàng.</div>'
				: `<div class="omni-home-plans">${plans.map((plan) => `<button type="button" class="omni-home-plan" data-open-transfer-plan="${esc(plan.name)}"><span><b>${esc(plan.route_label || plan.central_warehouse || plan.name)}</b><small>${format_num(plan.item_count)} mã hàng · ${esc(plan.modified_label || "")}</small></span><em class="omni-plan-status is-${plan.docstatus === 0 ? "warning" : "success"}">${plan.docstatus === 0 ? "Chờ duyệt" : plan.stock_entry ? "Đã tạo phiếu" : "Đã duyệt"}</em></button>`).join("")}</div>`);
	}

	render_today_summary() {
		const t = this.revData.today_summary || {};
		const stores = (this.revData.filters && this.revData.filters.stores) || [];
		const scope = (this.revData && this.revData.scope) || {};
		const dispatch = this.revData.dispatch || { counts: {}, pending_orders: [] };
		const pendingCount = (dispatch.pending_orders || []).length;

		this.$root.find("[data-today-date]").text(t.date ? frappe.datetime.str_to_user(t.date) : "");

		const pills = [
			`<button type="button" class="${!this.filters.store ? "active" : ""}" data-store-val="">${
				scope.is_restricted ? "Tất cả điểm bán được giao" : "Toàn hệ thống"
			}</button>`,
			...stores.map(
				(st) =>
					`<button type="button" class="${this.filters.store === st.value ? "active" : ""}" data-store-val="${esc(
						st.value
					)}">${esc(st.label)}</button>`
			),
		];
		this.$root.find("[data-store-pills]").html(pills.join(""));

		this.$root.find("[data-today-stats]").html(`
			<div class="omni-today-tile is-primary">
				<span>Doanh thu hôm nay</span>
				<strong>${format_vnd(t.net_revenue)}</strong>
				<small>POS: ${format_vnd(t.pos_revenue)} · Online: ${format_vnd(t.web_revenue)}</small>
			</div>
			<div class="omni-today-tile is-success">
				<span>Thực thu hôm nay</span>
				<strong>${format_vnd(t.collected_revenue)}</strong>
				<small>Công nợ phát sinh: ${format_vnd(t.receivable_amount)}</small>
			</div>
			<div class="omni-today-tile">
				<span>Lợi nhuận gộp hôm nay</span>
				<strong>${format_vnd(t.gross_profit)}</strong>
				<small>Biên LN: ${Number(t.profit_margin || 0).toFixed(1)}%</small>
			</div>
			<div class="omni-today-tile">
				<span>Đơn hàng hôm nay</span>
				<strong>${format_num(t.total_orders)} đơn</strong>
				<small>Hủy / hoàn: ${format_num(t.cancel_return_count)} đơn (${format_vnd(t.cancel_return_value)})</small>
			</div>
			<div class="omni-today-tile ${t.cod_held_amount > 0 || pendingCount > 0 ? "is-alert" : ""}">
				<span>Cần xử lý ngay</span>
				<strong>${format_num(pendingCount)} đơn chờ điều phối</strong>
				<small>COD shipper giữ: ${format_vnd(t.cod_held_amount)} · Tồn thấp: ${format_num(t.low_stock_alerts)}</small>
			</div>
		`);

		const byStore = (t.by_store || []).filter((r) => !this.filters.store || r.store_id === this.filters.store);
		const sumOrders = byStore.reduce((s, r) => s + (r.orders || 0), 0);
		const sumPos = byStore.reduce((s, r) => s + (r.pos_revenue || 0), 0);
		const sumWeb = byStore.reduce((s, r) => s + (r.web_revenue || 0), 0);
		const sumRev = byStore.reduce((s, r) => s + (r.revenue || 0), 0);
		const sumProf = byStore.reduce((s, r) => s + (r.profit || 0), 0);
		const sumLow = byStore.reduce((s, r) => s + (r.low_stock_count || 0), 0);

		this.$root.find("[data-today-table]").html(`
			<table class="table table-bordered table-sm omni-table omni-today-tbl">
				<thead>
					<tr>
						<th>Chi nhánh / Kho (nhấn để lọc)</th>
						<th class="r">Đơn hôm nay</th>
						<th class="r">Bán tại quầy (POS)</th>
						<th class="r">Online</th>
						<th class="r">Tổng doanh thu</th>
						<th class="r">Lợi nhuận gộp</th>
						<th class="r">SP hết / sắp hết</th>
					</tr>
				</thead>
				<tbody>
					${byStore
						.map(
							(r) => `<tr class="omni-clickable-row ${this.filters.store === r.store_id ? "is-selected" : ""}" data-select-store="${esc(r.store_id)}">
								<td><b>${esc(r.store_name)}</b></td>
								<td class="r">${format_num(r.orders)}</td>
								<td class="r">${format_vnd(r.pos_revenue)}</td>
								<td class="r">${format_vnd(r.web_revenue)}</td>
								<td class="r"><b>${format_vnd(r.revenue)}</b></td>
								<td class="r is-pos"><b>${format_vnd(r.profit)}</b></td>
								<td class="r">${
									r.low_stock_count > 0
										? `<span class="omni-badge is-warning">${format_num(r.low_stock_count)} SP</span>`
										: '<span class="omni-badge is-success">Đủ hàng</span>'
								}</td>
							</tr>`
						)
						.join("")}
				</tbody>
				<tfoot>
					<tr>
						<th>Tổng cộng</th>
						<th class="r">${format_num(sumOrders)}</th>
						<th class="r">${format_vnd(sumPos)}</th>
						<th class="r">${format_vnd(sumWeb)}</th>
						<th class="r">${format_vnd(sumRev)}</th>
						<th class="r is-pos">${format_vnd(sumProf)}</th>
						<th class="r">${format_num(sumLow)} SP</th>
					</tr>
				</tfoot>
			</table>
		`);
	}

	render_accrual_summary() {
		const a = this.revData.accrual_summary || this.revData.kpis || {};
		const period = this.revData.period || {};
		const gross = Number(a.gross_revenue) || 0;
		const deductions = Number(a.sales_deductions != null ? a.sales_deductions : a.return_value) || 0;
		const net = Number(a.net_revenue) || 0;
		const cogs = Number(a.cogs) || 0;
		const profit = Number(a.gross_profit) || 0;
		const margin = Number(a.profit_margin) || 0;

		this.$root.find("[data-accrual-panel]").html(`
			<div class="omni-dashboard-panel-heading" style="margin-bottom:10px;">
				<div>
					<h3>Khối 1 — Hiệu quả bán hàng (Kế toán dồn tích · ${frappe.datetime.str_to_user(period.from_date)} → ${frappe.datetime.str_to_user(period.to_date)})</h3>
					<p>Phương trình chuẩn: <b>Doanh thu thuần = Doanh thu gộp − Giảm trừ/Hàng trả (Credit Note)</b> · <b>Lợi nhuận gộp = Doanh thu thuần − Giá vốn (COGS)</b></p>
				</div>
			</div>
			<div class="omni-accrual-eq">
				<div class="omni-eq-box">
					<span>Doanh thu gộp</span>
					<strong>${format_vnd(gross)}</strong>
					<small>Tổng hóa đơn bán POS &amp; Online</small>
				</div>
				<div class="omni-eq-op">&minus;</div>
				<div class="omni-eq-box is-deduct">
					<span>Giảm trừ / Hàng trả (Credit Note)</span>
					<strong>${format_vnd(deductions)}</strong>
					<small>Hóa đơn ghi giảm (is_return=1)</small>
				</div>
				<div class="omni-eq-op">=</div>
				<div class="omni-eq-box is-net">
					<span>Doanh thu thuần</span>
					<strong>${format_vnd(net)}</strong>
					<small>Cơ sở tính lợi nhuận</small>
				</div>
				<div class="omni-eq-op">&minus;</div>
				<div class="omni-eq-box">
					<span>Giá vốn hàng bán (COGS)</span>
					<strong>${format_vnd(cogs)}</strong>
					<small>Theo SLE / Giá vốn bình quân</small>
				</div>
				<div class="omni-eq-op">=</div>
				<div class="omni-eq-box is-profit">
					<span>Lợi nhuận gộp (${margin.toFixed(1)}%)</span>
					<strong>${format_vnd(profit)}</strong>
					<small>Doanh thu thuần − COGS</small>
				</div>
			</div>
		`);
	}

	render_cod_cashflow() {
		const cfWrap = this.revData.cod_cashflow || {};
		const cf = (this.codScope === "period" ? cfWrap.period : cfWrap.today) || {};
		const period = this.revData.period || {};
		const scopeLabel =
			this.codScope === "today"
				? `Hôm nay (${this.revData.today_summary ? frappe.datetime.str_to_user(this.revData.today_summary.date) : ""})`
				: `Kỳ lọc (${frappe.datetime.str_to_user(period.from_date)} → ${frappe.datetime.str_to_user(period.to_date)})`;

		const posCollected = Number(cf.pos_collected != null ? cf.pos_collected : cf.pos_cash_collected) || 0;
		const payosOnline = Number(cf.payos_online_collected != null ? cf.payos_online_collected : 0) || 0;
		const codRemitted = Number(cf.cod_remitted_confirmed) || 0;
		const borisRefund = Number(cf.boris_refund_paid) || 0;
		const codUnremitted = (Number(cf.cod_held_by_shipper) || 0) + (Number(cf.cod_pending_verification) || 0);
		const onlineUnpaid = Number(cf.online_unpaid_receivable) || 0;
		const receivableTotal = Number(cf.receivable_total != null ? cf.receivable_total : codUnremitted + onlineUnpaid) || 0;
		const netCashFlow = Number(cf.net_cash_flow != null ? cf.net_cash_flow : posCollected + payosOnline + codRemitted - borisRefund) || 0;

		this.$root.find("[data-cod-panel]").html(`
			<div class="omni-dashboard-panel-heading" style="margin-bottom:10px;">
				<div>
					<h3>Khối 2 — Dòng tiền &amp; Đối soát công nợ (${esc(scopeLabel)})</h3>
					<p>Tách rõ dòng tiền thực thu vào quỹ, chi hoàn tiền BORIS và công nợ phải thu — không gộp nhầm với doanh thu dồn tích</p>
				</div>
				<div class="omni-seg-group">
					<button type="button" class="${this.codScope === "today" ? "active" : ""}" data-cod-scope="today">Trong ngày hôm nay</button>
					<button type="button" class="${this.codScope === "period" ? "active" : ""}" data-cod-scope="period">Theo kỳ lọc</button>
				</div>
			</div>
			<div class="omni-cod-layout">
				<div class="omni-cod-grid">
					<div class="omni-cod-card is-received">
						<span class="omni-cod-label">1. Thực thu POS</span>
						<strong>${format_vnd(posCollected)}</strong>
						<small>Tiền mặt: ${format_vnd(cf.pos_cash_collected)} · CK/PayOS POS: ${format_vnd(cf.pos_bank_collected)}</small>
					</div>
					<div class="omni-cod-card is-received">
						<span class="omni-cod-label">2. Thực thu PayOS Online</span>
						<strong>${format_vnd(payosOnline)}</strong>
						<small>Đơn Online chuyển khoản đã xác nhận tiền vào</small>
					</div>
					<div class="omni-cod-card is-received">
						<span class="omni-cod-label">3. Thực thu COD đã nộp</span>
						<strong>${format_vnd(codRemitted)}</strong>
						<small>Phiếu COD Remittance đã duyệt (docstatus = 1)</small>
					</div>
					<div class="omni-cod-card is-warn">
						<span class="omni-cod-label">4. Chi hoàn tiền BORIS</span>
						<strong>&minus;${format_vnd(borisRefund)}</strong>
						<small>Tiền mặt: ${format_vnd(cf.boris_cash_refund_paid)} · CK: ${format_vnd(cf.boris_transfer_refund_paid)}</small>
					</div>
					<div class="omni-cod-card ${receivableTotal > 0 ? "is-pending" : ""}">
						<span class="omni-cod-label">5. Công nợ phải thu</span>
						<strong>${format_vnd(receivableTotal)}</strong>
						<small>COD chưa nộp: ${format_vnd(codUnremitted)} (${format_num(cf.cod_held_count)} đơn giữ) · Online chưa TT: ${format_vnd(onlineUnpaid)}</small>
					</div>
					<div class="omni-cod-card is-info">
						<span class="omni-cod-label">6. COD chờ duyệt / Đang giữ</span>
						<strong>${format_vnd(cf.cod_pending_verification)} / ${format_vnd(cf.cod_held_by_shipper)}</strong>
						<small>Phiếu nháp chờ duyệt / Shipper chưa lập phiếu nộp</small>
					</div>
				</div>
				<div class="omni-cod-total">
					<span>DÒNG TIỀN THUẦN THỰC NHẬN</span>
					<strong>${format_vnd(netCashFlow)}</strong>
					<small>= (1) Thực thu POS + (2) PayOS Online + (3) COD đã nộp &minus; (4) Chi hoàn BORIS</small>
					<div class="omni-cod-note">Công nợ phải thu (${format_vnd(receivableTotal)}) được theo dõi riêng, không cộng vào thực nhận</div>
				</div>
			</div>
		`);
	}

	render_daily_reconciliation() {
		const rec = this.revData.daily_reconciliation || { date: "", pos_closings: [], cod_remittances: [] };
		const posRows = rec.pos_closings || [];
		const codRows = rec.cod_remittances || [];

		this.$root.find("[data-daily-reconcile]").html(`
			<div class="omni-dashboard-panel-heading" style="margin-bottom:10px;">
				<div>
					<h3>Đối soát tổng hợp trong ngày (${rec.date ? frappe.datetime.str_to_user(rec.date) : ""})</h3>
					<p>Theo dõi đồng thời trạng thái chốt ca <b>POS Closing Entry</b> của 3 chi nhánh &amp; nộp tiền <b>COD Remittance</b> của Shipper</p>
				</div>
				<div class="omni-inline-controls">
					<button type="button" class="btn btn-xs btn-default" data-open-doctype="POS Closing Entry">Mở POS Closing Entry</button>
					<button type="button" class="btn btn-xs btn-default" data-open-doctype="COD Remittance">Mở COD Remittance</button>
				</div>
			</div>
			<div class="omni-reconcile-grid">
				<div>
					<div class="omni-rank-section-title">A. Trạng thái POS Closing Entry theo 3 chi nhánh</div>
					<div class="omni-table-wrap">
						<table class="table table-bordered table-sm omni-table">
							<thead>
								<tr>
									<th>Chi nhánh</th>
									<th>Trạng thái ca</th>
									<th class="r">Thu TM POS</th>
									<th class="r">Chi BORIS</th>
									<th class="r">Tiền lý thuyết / Thực</th>
									<th>Chứng từ</th>
								</tr>
							</thead>
							<tbody>
								${posRows
									.map(
										(p) => `<tr>
											<td><b>${esc(p.store_name)}</b><div class="omni-sub-code">${esc(p.pos_profile)}</div></td>
											<td><span class="omni-badge is-${esc(p.tone)}">${esc(p.status_label)}</span></td>
											<td class="r">${format_vnd(p.pos_cash_today)}</td>
											<td class="r is-neg">${p.boris_cash_today > 0 ? `&minus;${format_vnd(p.boris_cash_today)}` : "0 đ"}</td>
											<td class="r"><b>${format_vnd(p.expected_cash)}</b>${p.actual_cash != null ? `<div class="omni-sub-code">Thực: ${format_vnd(p.actual_cash)}</div>` : ""}</td>
											<td>${p.closing_entry ? `<a href="/app/pos-closing-entry/${encodeURIComponent(p.closing_entry)}">${esc(p.closing_entry)}</a>` : p.opening_entry ? `<a href="/app/pos-opening-entry/${encodeURIComponent(p.opening_entry)}">${esc(p.opening_entry)}</a>` : "—"}</td>
										</tr>`
									)
									.join("")}
							</tbody>
						</table>
					</div>
				</div>
				<div>
					<div class="omni-rank-section-title">B. Trạng thái COD Remittance của các Shipper</div>
					<div class="omni-table-wrap">
						<table class="table table-bordered table-sm omni-table">
							<thead>
								<tr>
									<th>Shipper</th>
									<th>Trạng thái</th>
									<th class="r">Đang giữ</th>
									<th class="r">Phiếu nộp</th>
									<th class="r">Thao tác</th>
								</tr>
							</thead>
							<tbody>
								${
									!codRows.length
										? '<tr><td colspan="5" class="text-center text-muted">Chưa có tài khoản Shipper.</td></tr>'
										: codRows
												.map(
													(c) => `<tr>
														<td><b>${esc(c.shipper_name)}</b><div class="omni-sub-code">${esc(c.shipper)}</div></td>
														<td><span class="omni-badge is-${esc(c.tone)}">${esc(c.status_label)}</span></td>
														<td class="r">${format_vnd(c.held_amount)}<div class="omni-sub-code">${format_num(c.held_count)} đơn</div></td>
														<td class="r">${c.remittance_name ? `<a href="/app/cod-remittance/${encodeURIComponent(c.remittance_name)}">${esc(c.remittance_name)}</a><div class="omni-sub-code">${format_vnd(c.actual_amount)}</div>` : "—"}</td>
														<td class="r">${c.docstatus === 0 && c.remittance_name ? `<button type="button" class="btn btn-xs btn-primary" data-approve-cod="${esc(c.remittance_name)}">Duyệt phiếu</button>` : "—"}</td>
													</tr>`
												)
												.join("")
								}
							</tbody>
						</table>
					</div>
				</div>
			</div>
		`);
	}

	_delta_badge(curr, prev, invertColor = false) {
		curr = Number(curr) || 0;
		prev = Number(prev) || 0;
		if (prev === 0 && curr === 0) return '<span class="omni-delta is-flat">0%</span>';
		const pct = prev > 0 ? ((curr - prev) / prev) * 100 : 100;
		const up = pct >= 0;
		const good = invertColor ? !up : up;
		const sign = up ? "+" : "";
		return `<span class="omni-delta ${good ? "is-up" : "is-down"}">${sign}${pct.toFixed(1)}%</span>`;
	}

	render_kpis() {
		const k = this.revData.kpis || {};
		const p = this.revData.prev_kpis || {};
		const cards = [
			{
				label: "Tổng doanh thu thuần",
				value: format_vnd(k.net_revenue),
				delta: this._delta_badge(k.net_revenue, p.net_revenue),
				sub: `Gộp: ${format_vnd(k.gross_revenue)}`,
				accent: "primary",
			},
			{
				label: "Doanh thu thực thu",
				value: format_vnd(k.collected_revenue),
				delta: this._delta_badge(k.collected_revenue, p.collected_revenue),
				sub: `Công nợ phải thu: ${format_vnd(k.receivable_amount)}`,
				accent: "success",
			},
			{
				label: "Giá vốn hàng bán (COGS)",
				value: format_vnd(k.cogs),
				delta: this._delta_badge(k.cogs, p.cogs, true),
				sub: "Theo SLE & giá vốn bình quân",
			},
			{
				label: "Lợi nhuận gộp",
				value: format_vnd(k.gross_profit),
				delta: this._delta_badge(k.gross_profit, p.gross_profit),
				sub: "Doanh thu thuần − Giá vốn",
				accent: "profit",
			},
			{
				label: "Biên lợi nhuận gộp",
				value: `${Number(k.profit_margin || 0).toFixed(1)}%`,
				delta: this._delta_badge(k.profit_margin, p.profit_margin),
				sub: `Kỳ trước: ${Number(p.profit_margin || 0).toFixed(1)}%`,
			},
			{
				label: "Tổng đơn hàng",
				value: format_num(k.total_orders),
				delta: this._delta_badge(k.total_orders, p.total_orders),
				sub: "POS & Online đã ghi sổ",
			},
			{
				label: "Giá trị đơn trung bình",
				value: format_vnd(k.aov),
				delta: this._delta_badge(k.aov, p.aov),
				sub: "AOV trong kỳ lọc",
			},
			{
				label: "Đơn hủy / hoàn trả",
				value: `${format_num(k.cancel_return_count)} đơn`,
				delta: this._delta_badge(k.cancel_return_value, p.cancel_return_value, true),
				sub: `Giá trị: ${format_vnd(k.cancel_return_value)}`,
				accent: "danger",
			},
		];

		this.$root.find("[data-kpis]").html(
			cards
				.map(
					(c) => `
					<div class="omni-kpi-card ${c.accent ? `is-${c.accent}` : ""}">
						<div class="omni-kpi-top">
							<span>${c.label}</span>
							${c.delta}
						</div>
						<strong class="omni-kpi-val">${c.value}</strong>
						<small>${c.sub}</small>
					</div>`
				)
				.join("")
		);
	}

	render_main_chart() {
		const t = this.revData.trend || { labels: [], revenue: [], cogs: [], profit: [], pos: [], web: [], by_store: [] };
		const labels = (t.labels || []).map((l) => (t.granularity === "month" ? l : frappe.datetime.str_to_user(l)));

		let title = "Doanh thu đa kênh";
		let caption = "So sánh bán tại quầy và cửa hàng online · Đơn vị VND";
		let datasets = [];
		let type = "line";
		let colors = ["#1B2A4A", "#C86446", "#2E7D5B"];

		if (this.chartMode === "channel") {
			title = "So sánh doanh thu theo kênh bán (POS vs Online)";
			caption = "Đơn vị: VND · Đồng bộ theo bộ lọc kỳ báo cáo & điểm bán đang chọn";
			type = "bar";
			colors = ["#1B2A4A", "#3B6B9B"];
			datasets = [
				{ name: "Bán tại quầy (POS)", values: t.pos || [] },
				{ name: "Bán Online", values: t.web || [] },
			];
		} else if (this.chartMode === "store") {
			title = "Doanh thu theo từng cửa hàng theo thời gian";
			caption = "Đơn vị: VND · Mỗi chuỗi thể hiện doanh thu thuần của từng điểm bán / kho trung tâm";
			type = "bar";
			colors = ["#1B2A4A", "#3B6B9B", "#2E7D5B", "#C86446", "#C98A2E", "#C86446"];
			datasets = t.by_store || [];
		} else {
			datasets = [{ name: "Tổng doanh thu", values: t.revenue || [] }];
		}

		this.$root.find("[data-chart-title]").text(title);
		this.$root.find("[data-chart-caption]").text(caption);

		const hasAnyValue = datasets.some((ds) => (ds.values || []).some((v) => Number(v) !== 0));
		if (!labels.length || !datasets.length || !hasAnyValue) {
			if (this.charts.trend) {
				this.charts.trend.destroy();
				delete this.charts.trend;
			}
			const el = document.getElementById("omni-trend-chart");
			if (el) {
				el.innerHTML = '<div class="omni-dashboard-empty">Chưa có phát sinh doanh thu trong kỳ lọc này.</div>';
			}
			return;
		}

		this.draw_chart("trend", "omni-trend-chart", labels, datasets, {
			type,
			height: 270,
			colors,
			axisOptions: { xAxisMode: "tick", yAxisMode: "span", xIsSeries: type === "line" ? 1 : 0 },
			lineOptions: { regionFill: 1, hideDots: labels.length > 20 ? 1 : 0 },
			barOptions: { spaceRatio: 0.35, stacked: this.chartMode === "channel" ? 1 : 0 },
			tooltipOptions: { formatTooltipY: (v) => format_vnd(v) },
		});
	}

	render_order_analytics() {
		const oa = this.revData.order_analytics || {
			total: 0,
			in_progress: 0,
			completed: 0,
			cancelled_returned: 0,
			first_delivery_rate: 0,
			average_processing_minutes: null,
			by_status: [],
		};
		const statuses = oa.by_status || [];

		this.$root.find("[data-order-analytics]").html(`
			<div class="omni-dashboard-panel-heading">
				<div>
					<h3>Phân tích đơn hàng Online (${format_num(oa.total)} đơn)</h3>
					<p>Nhấn vào từng trạng thái để mở danh sách đơn · Không tính đơn hủy vào doanh thu</p>
				</div>
			</div>
			<div class="omni-oa-pills">
				<div class="omni-oa-pill is-info">
					<span>Đang xử lý</span>
					<strong>${format_num(oa.in_progress)}</strong>
				</div>
				<div class="omni-oa-pill is-success">
					<span>Đã hoàn tất</span>
					<strong>${format_num(oa.completed)}</strong>
				</div>
				<div class="omni-oa-pill is-danger">
					<span>Đã hủy / trả hàng</span>
					<strong>${format_num(oa.cancelled_returned)}</strong>
				</div>
			</div>
			<div class="omni-oa-meta">
				<div><span>Giao thành công lần đầu:</span> <b>${Number(oa.first_delivery_rate || 0).toFixed(1)}%</b></div>
				<div><span>Thời gian xử lý TB:</span> <b>${esc(format_duration(oa.average_processing_minutes))}</b></div>
			</div>
			${
				!statuses.length
					? '<div class="omni-dashboard-empty" style="min-height:160px;">Không có đơn hàng Online nào trong kỳ lọc.</div>'
					: `
					<div id="omni-order-donut" class="omni-dashboard-chart" style="min-height:200px;"></div>
					<div class="omni-table-wrap" style="margin-top:8px;">
						<table class="table table-bordered table-sm omni-table">
							<thead>
								<tr>
									<th>Trạng thái (nhấn để xem đơn)</th>
									<th class="r">Số đơn</th>
									<th class="r">Tỷ lệ</th>
									<th class="r">Giá trị đơn</th>
								</tr>
							</thead>
							<tbody>
								${statuses
									.map((s) => {
										const tone = ORDER_STATUS_TONES[s.status] || "info";
										return `<tr class="omni-clickable-row" data-order-status="${esc(s.status)}">
											<td><span class="omni-badge is-${tone}">${esc(s.status)}</span></td>
											<td class="r"><b>${format_num(s.count)}</b></td>
											<td class="r">${Number(s.pct || 0).toFixed(1)}%</td>
											<td class="r">${format_vnd(s.amount)}</td>
										</tr>`;
									})
									.join("")}
							</tbody>
							<tfoot>
								<tr>
									<th>Tổng cộng</th>
									<th class="r">${format_num(oa.total)}</th>
									<th class="r">100%</th>
									<th class="r">${format_vnd(statuses.reduce((acc, s) => acc + (s.amount || 0), 0))}</th>
								</tr>
							</tfoot>
						</table>
					</div>`
			}
		`);

		const nonZero = statuses.filter((s) => s.count > 0);
		if (nonZero.length) {
			this.draw_chart(
				"order_donut",
				"omni-order-donut",
				nonZero.map((s) => s.status),
				[{ name: "Số đơn", values: nonZero.map((s) => s.count) }],
				{
					type: "donut",
					height: 210,
					colors: ["#1B2A4A", "#3B6B9B", "#2E7D5B", "#C86446", "#C98A2E", "#C86446", "#5A657C"],
					tooltipOptions: {
						formatTooltipY: (v) => {
							const pct = oa.total > 0 ? ((Number(v) / oa.total) * 100).toFixed(1) : "0.0";
							return `${format_num(v)} đơn (${pct}%)`;
						},
					},
				}
			);
		}
	}

	render_top_products() {
		const topObj = this.revData.top_10_products || {};
		const rows = topObj[this.topProductMode] || [];

		this.$root.find("[data-top-products]").html(`
			<div class="omni-dashboard-panel-heading">
				<div>
					<h3>Top 10 sản phẩm bán chạy</h3>
					<p>Đồng bộ theo kỳ lọc &amp; điểm bán · Sắp xếp từ cao xuống thấp</p>
				</div>
				<div class="omni-seg-group">
					<button type="button" class="${this.topProductMode === "by_quantity" ? "active" : ""}" data-top-mode="by_quantity">Số lượng</button>
					<button type="button" class="${this.topProductMode === "by_revenue" ? "active" : ""}" data-top-mode="by_revenue">Doanh thu</button>
					<button type="button" class="${this.topProductMode === "by_profit" ? "active" : ""}" data-top-mode="by_profit">Lợi nhuận</button>
				</div>
			</div>
			${
				!rows.length
					? '<div class="omni-dashboard-empty" style="min-height:220px;">Chưa có dữ liệu sản phẩm bán chạy trong kỳ lọc.</div>'
					: `<div class="omni-table-wrap">
						<table class="table table-bordered table-sm omni-table omni-top10-tbl">
							<thead>
								<tr>
									<th style="width:32px;">#</th>
									<th>Sản phẩm</th>
									<th class="r">SL</th>
									<th class="r">Doanh thu</th>
									<th class="r">Giá vốn</th>
									<th class="r">Lợi nhuận</th>
								</tr>
							</thead>
							<tbody>
								${rows
									.map(
										(r, idx) => `<tr>
											<td class="omni-rank-cell">${idx + 1}</td>
											<td class="omni-prod-name-cell">
												<div class="omni-prod-title">${esc(r.item_name)}</div>
												<div class="omni-sub-code">${esc(r.item_code)}</div>
											</td>
											<td class="r"><b>${format_num(r.sold_qty)}</b></td>
											<td class="r"><b>${format_vnd(r.revenue)}</b></td>
											<td class="r text-muted">${format_vnd(r.cogs)}</td>
											<td class="r ${r.profit >= 0 ? "is-pos" : "is-neg"}"><b>${format_vnd(r.profit)}</b></td>
										</tr>`
									)
									.join("")}
							</tbody>
						</table>
					</div>`
			}
		`);
	}

	render_active_tab() {
		const $panel = this.$root.find("[data-tab-content]");
		if (this.activeTab === "store_comparison") {
			this.render_store_comparison($panel);
		} else if (this.activeTab === "product_analysis") {
			this.render_product_analysis($panel);
		} else if (this.activeTab === "price_comparison") {
			this.render_price_comparison($panel);
		} else if (this.activeTab === "inventory") {
			this.render_inventory($panel);
		} else {
			this.render_operations($panel);
		}
	}

	render_store_comparison($panel) {
		const rows = this.revData.store_comparison || [];
		const totPos = rows.reduce((s, r) => s + (r.pos_revenue || 0), 0);
		const totWeb = rows.reduce((s, r) => s + (r.web_revenue || 0), 0);
		const totRev = rows.reduce((s, r) => s + (r.revenue || 0), 0);
		const totPrev = rows.reduce((s, r) => s + (r.prev_revenue || 0), 0);
		const totProf = rows.reduce((s, r) => s + (r.profit || 0), 0);
		const totOrders = rows.reduce((s, r) => s + (r.orders || 0), 0);
		const totMargin = totRev > 0 ? ((totProf / totRev) * 100).toFixed(1) : "0.0";
		const totAov = totOrders > 0 ? Math.round(totRev / totOrders) : 0;

		$panel.html(`
			<div class="omni-dashboard-panel-heading">
				<div>
					<h3>Doanh thu &amp; hiệu quả theo từng cửa hàng (POS vs Online)</h3>
					<p>So sánh với kỳ liền trước (${frappe.datetime.str_to_user(this.revData.period.prev_from_date)} → ${frappe.datetime.str_to_user(this.revData.period.prev_to_date)}) · Nhấn vào hàng cửa hàng để lọc chi tiết</p>
				</div>
				<button type="button" class="btn btn-sm btn-default" data-export-section="store_comparison">Xuất CSV</button>
			</div>
			<div id="omni-store-bar-chart" class="omni-dashboard-chart" style="min-height:230px;margin-bottom:14px;"></div>
			<div class="omni-table-wrap">
				<table class="table table-bordered table-sm omni-table">
					<thead>
						<tr>
							<th>Cửa hàng / Kho</th>
							<th class="r">Bán tại quầy (POS)</th>
							<th class="r">Online</th>
							<th class="r">Tổng doanh thu</th>
							<th class="r">Kỳ trước</th>
							<th class="r">Tăng / Giảm</th>
							<th class="r">Lợi nhuận</th>
							<th class="r">Biên LN</th>
							<th class="r">Số đơn</th>
							<th class="r">Đơn TB</th>
							<th>Đánh giá</th>
						</tr>
					</thead>
					<tbody>
						${rows
							.map(
								(r) => `<tr class="${r.store_id !== "__unassigned__" ? "omni-clickable-row" : ""} ${this.filters.store === r.store_id ? "is-selected" : ""}" data-select-store="${esc(r.store_id)}">
									<td><b>${esc(r.store_name)}</b>${r.store_id === "__unassigned__" ? ' <span class="omni-badge is-warning">Chưa gán</span>' : ""}</td>
									<td class="r">${format_vnd(r.pos_revenue)}</td>
									<td class="r">${format_vnd(r.web_revenue)}</td>
									<td class="r"><b>${format_vnd(r.revenue)}</b></td>
									<td class="r text-muted">${format_vnd(r.prev_revenue)}</td>
									<td class="r"><span class="omni-delta ${r.growth_pct >= 0 ? "is-up" : "is-down"}">${r.growth_pct >= 0 ? "+" : ""}${r.growth_pct.toFixed(1)}%</span></td>
									<td class="r is-pos"><b>${format_vnd(r.profit)}</b></td>
									<td class="r">${r.margin.toFixed(1)}%</td>
									<td class="r">${format_num(r.orders)}</td>
									<td class="r">${format_vnd(r.aov)}</td>
									<td><span class="omni-badge is-${esc(r.status_tone)}">${esc(r.status_label)}</span></td>
								</tr>`
							)
							.join("")}
					</tbody>
					<tfoot>
						<tr>
							<th>Tổng cộng</th>
							<th class="r">${format_vnd(totPos)}</th>
							<th class="r">${format_vnd(totWeb)}</th>
							<th class="r">${format_vnd(totRev)}</th>
							<th class="r">${format_vnd(totPrev)}</th>
							<th class="r">${this._delta_badge(totRev, totPrev)}</th>
							<th class="r is-pos">${format_vnd(totProf)}</th>
							<th class="r">${totMargin}%</th>
							<th class="r">${format_num(totOrders)}</th>
							<th class="r">${format_vnd(totAov)}</th>
							<th></th>
						</tr>
					</tfoot>
				</table>
			</div>
		`);

		if (rows.length && totRev > 0) {
			this.draw_chart(
				"store_bar",
				"omni-store-bar-chart",
				rows.map((r) => r.store_name),
				[
					{ name: "Bán tại quầy (POS)", values: rows.map((r) => r.pos_revenue) },
					{ name: "Online", values: rows.map((r) => r.web_revenue) },
					{ name: "Lợi nhuận gộp", values: rows.map((r) => r.profit) },
				],
				{
					type: "bar",
					height: 230,
					colors: ["#1B2A4A", "#3B6B9B", "#2E7D5B"],
					barOptions: { spaceRatio: 0.35 },
					tooltipOptions: { formatTooltipY: (v) => format_vnd(v) },
				}
			);
		} else {
			const el = document.getElementById("omni-store-bar-chart");
			if (el) el.innerHTML = '<div class="omni-dashboard-empty">Chưa có doanh thu theo cửa hàng trong kỳ lọc.</div>';
		}
	}

	render_product_analysis($panel) {
		const rows = this.revData.product_analysis || [];
		const totalRev = rows.reduce((s, r) => s + r.revenue, 0);
		const totalCogs = rows.reduce((s, r) => s + r.cogs, 0);
		const totalProfit = rows.reduce((s, r) => s + r.profit, 0);
		const totalQty = rows.reduce((s, r) => s + r.sold_qty, 0);
		const totalMargin = totalRev > 0 ? ((totalProfit / totalRev) * 100).toFixed(1) : "0.0";

		$panel.html(`
			<div class="omni-dashboard-panel-heading">
				<div>
					<h3>Bảng phân tích doanh thu theo sản phẩm (${rows.length} SKU)</h3>
				</div>
				<div class="omni-inline-controls">
					<select class="form-control input-sm" data-sort-products style="width:auto;">
						<option value="revenue" ${this.filters.sort_by === "revenue" ? "selected" : ""}>Sắp xếp: Doanh thu cao nhất</option>
						<option value="profit" ${this.filters.sort_by === "profit" ? "selected" : ""}>Sắp xếp: Lợi nhuận cao nhất</option>
						<option value="sold_qty" ${this.filters.sort_by === "sold_qty" ? "selected" : ""}>Sắp xếp: Số lượng bán nhiều nhất</option>
						<option value="margin" ${this.filters.sort_by === "margin" ? "selected" : ""}>Sắp xếp: Biên lợi nhuận cao nhất</option>
					</select>
					<button type="button" class="btn btn-sm btn-default" data-export-section="product_analysis">Xuất CSV</button>
				</div>
			</div>
			${
				!rows.length
					? '<div class="omni-dashboard-empty">Chưa có dữ liệu bán hàng trong kỳ lọc.</div>'
					: `<div class="omni-table-wrap">
						<table class="table table-bordered table-sm omni-table">
							<thead>
								<tr>
									<th>Sản phẩm</th>
									<th class="r">SL bán</th>
									<th class="r">Doanh thu</th>
									<th class="r">Giá vốn</th>
									<th class="r">Lợi nhuận</th>
									<th class="r">Biên LN</th>
									<th>POS phát sinh</th>
								</tr>
							</thead>
							<tbody>
								${rows
									.map(
										(r) => `<tr>
											<td class="omni-prod-name-cell">
												<div class="omni-prod-title">${esc(r.item_name)}</div>
												<div class="omni-sub-code">${esc(r.item_code)} · ${esc(r.item_group)}</div>
											</td>
											<td class="r">${format_num(r.sold_qty)}</td>
											<td class="r"><b>${format_vnd(r.revenue)}</b></td>
											<td class="r">${format_vnd(r.cogs)}</td>
											<td class="r ${r.profit >= 0 ? "is-pos" : "is-neg"}"><b>${format_vnd(r.profit)}</b></td>
											<td class="r"><span class="omni-badge ${r.margin >= 25 ? "is-success" : r.margin >= 15 ? "is-info" : "is-warning"}">${r.margin.toFixed(1)}%</span></td>
											<td class="omni-pos-tags">${esc(r.pos_sources)}</td>
										</tr>`
									)
									.join("")}
							</tbody>
							<tfoot>
								<tr>
									<th>Tổng cộng</th>
									<th class="r">${format_num(totalQty)}</th>
									<th class="r">${format_vnd(totalRev)}</th>
									<th class="r">${format_vnd(totalCogs)}</th>
									<th class="r">${format_vnd(totalProfit)}</th>
									<th class="r">${totalMargin}%</th>
									<th></th>
								</tr>
							</tfoot>
						</table>
					</div>`
			}
		`);
	}

	render_price_comparison($panel) {
		const rows = this.revData.price_comparison || [];
		$panel.html(`
			<div class="omni-dashboard-panel-heading">
				<div>
					<h3>So sánh Giá nhập, Giá vốn &amp; Giá bán theo sản phẩm</h3>
					<p>Lợi nhuận tính theo <b>Giá vốn thực tế / bình quân (Bin)</b>, tách riêng <b>Giá nhập gần nhất (PR)</b></p>
				</div>
				<button type="button" class="btn btn-sm btn-default" data-export-section="price_comparison">Xuất CSV</button>
			</div>
			${
				!rows.length
					? '<div class="omni-dashboard-empty">Chưa có dữ liệu sản phẩm.</div>'
					: `<div class="omni-table-wrap">
						<table class="table table-bordered table-sm omni-table">
							<thead>
								<tr>
									<th>Sản phẩm</th>
									<th class="r">Giá nhập gần nhất</th>
									<th class="r">Giá vốn bình quân</th>
									<th class="r">Giá vốn xuất bán</th>
									<th class="r">Giá bán niêm yết</th>
									<th class="r">Giá bán TB</th>
									<th class="r">Lợi nhuận / SP</th>
									<th class="r">Biên LN</th>
								</tr>
							</thead>
							<tbody>
								${rows
									.map(
										(r) => `<tr>
											<td class="omni-prod-name-cell">
												<div class="omni-prod-title">${esc(r.item_name)}</div>
												<div class="omni-sub-code">${esc(r.item_code)} · ${esc(r.item_group)}</div>
											</td>
											<td class="r text-muted">${r.last_purchase_rate > 0 ? format_vnd(r.last_purchase_rate) : "—"}</td>
											<td class="r">${format_vnd(r.avg_valuation_rate)}</td>
											<td class="r"><b>${format_vnd(r.actual_cogs_unit)}</b></td>
											<td class="r text-muted">${format_vnd(r.list_selling_price)}</td>
											<td class="r"><b>${format_vnd(r.avg_selling_rate)}</b></td>
											<td class="r ${r.unit_profit >= 0 ? "is-pos" : "is-neg"}"><b>${format_vnd(r.unit_profit)}</b></td>
											<td class="r"><span class="omni-badge ${r.unit_margin >= 25 ? "is-success" : r.unit_margin >= 15 ? "is-info" : "is-warning"}">${r.unit_margin.toFixed(1)}%</span></td>
										</tr>`
									)
									.join("")}
							</tbody>
						</table>
					</div>`
			}
		`);
	}

	render_inventory($panel) {
		const inv = this.revData.inventory || { summary: {}, rows: [] };
		const s = inv.summary || {};
		const stores = (this.revData.filters && this.revData.filters.stores) || [];

		const filteredRows = (inv.rows || []).filter((r) => {
			if (this.invAlertFilter === "all") return true;
			return (r.alerts || []).some((a) => a.code === this.invAlertFilter);
		});
		const sumQty = filteredRows.reduce((acc, r) => acc + (r.actual_qty || 0), 0);
		const sumVal = filteredRows.reduce((acc, r) => acc + (r.stock_value || 0), 0);

		const whOpts = ['<option value="">Theo bộ lọc điểm bán</option>']
			.concat(
				stores
					.filter((st) => st.warehouse)
					.map(
						(st) =>
							`<option value="${esc(st.warehouse)}" ${
								this.filters.inventory_warehouse === st.warehouse ? "selected" : ""
							}>${esc(st.label)}</option>`
					)
			)
			.join("");

		$panel.html(`
			<div class="omni-dashboard-panel-heading">
				<div>
					<h3>Quản lý tồn kho theo từng POS &amp; Kho trung tâm</h3>
					<p>Không cộng trùng tồn giữa các kho · Bấm <b>Sổ kho</b> để xem chi tiết Nhập / Xuất / Chuyển kho</p>
				</div>
				<div class="omni-inline-controls">
					<select class="form-control input-sm" data-inv-warehouse style="width:auto;">${whOpts}</select>
					<button type="button" class="btn btn-sm btn-default" data-export-section="inventory">Xuất CSV</button>
				</div>
			</div>
			<div class="omni-inv-chips">
				<button type="button" class="omni-chip ${this.invAlertFilter === "all" ? "active" : ""}" data-inv-alert="all">
					Tất cả (${format_num(s.total_skus)}) · Tồn: <b>${format_num(s.total_qty)}</b> · Giá trị: <b>${format_vnd(s.total_value)}</b>
				</button>
				<button type="button" class="omni-chip is-danger ${this.invAlertFilter === "out" ? "active" : ""}" data-inv-alert="out">
					Hết hàng: <b>${format_num(s.out_of_stock)}</b>
				</button>
				<button type="button" class="omni-chip is-warning ${this.invAlertFilter === "low" ? "active" : ""}" data-inv-alert="low">
					Sắp hết: <b>${format_num(s.low_stock)}</b>
				</button>
				<button type="button" class="omni-chip is-info ${this.invAlertFilter === "slow" ? "active" : ""}" data-inv-alert="slow">
					Tồn lâu ≥ 30 ngày: <b>${format_num(s.slow_moving)}</b>
				</button>
			</div>
			${
				!filteredRows.length
					? '<div class="omni-dashboard-empty">Không có mặt hàng nào phù hợp điều kiện lọc tồn kho.</div>'
					: `<div class="omni-table-wrap">
						<table class="table table-bordered table-sm omni-table">
							<thead>
								<tr>
									<th>Mã hàng &amp; Tên hàng</th>
									<th>Điểm bán / Kho</th>
									<th class="r">SL tồn</th>
									<th class="r">Đơn giá vốn</th>
									<th class="r">Giá trị tồn kho</th>
									<th>Cảnh báo</th>
									<th class="r">Chi tiết</th>
								</tr>
							</thead>
							<tbody>
								${filteredRows
									.map(
										(r) => `<tr>
											<td class="omni-prod-name-cell">
												<div class="omni-prod-title">${esc(r.item_name)}</div>
												<div class="omni-sub-code">${esc(r.item_code)} · ${esc(r.item_group)}</div>
											</td>
											<td>${esc(r.store_name)}</td>
											<td class="r"><b>${format_num(r.actual_qty)}</b></td>
											<td class="r text-muted">${format_vnd(r.valuation_rate)}</td>
											<td class="r"><b>${format_vnd(r.stock_value)}</b></td>
											<td>${
												(r.alerts || []).length
													? r.alerts
															.map((a) => `<span class="omni-badge is-${esc(a.tone)}">${esc(a.label)}</span>`)
															.join(" ")
													: '<span class="omni-badge is-success">Bình thường</span>'
											}</td>
											<td class="r">
												<button type="button" class="btn btn-xs btn-default" data-open-sle data-item-code="${esc(r.item_code)}" data-warehouse="${esc(r.warehouse)}">Sổ kho</button>
											</td>
										</tr>`
									)
									.join("")}
							</tbody>
							<tfoot>
								<tr>
									<th colspan="2">Tổng cộng (${format_num(filteredRows.length)} dòng)</th>
									<th class="r">${format_num(sumQty)}</th>
									<th></th>
									<th class="r">${format_vnd(sumVal)}</th>
									<th colspan="2"></th>
								</tr>
							</tfoot>
						</table>
					</div>`
			}
		`);
	}

	render_operations($panel) {
		const dispatch = this.revData.dispatch || { can_dispatch: false, counts: {}, pending_orders: [], pos_shippers: [] };
		const counts = dispatch.counts || {};
		const allPending = dispatch.pending_orders || [];
		const posShippers = dispatch.pos_shippers || [];

		const filtered = allPending.filter((o) => {
			if (this.opsFilter === "home") return o.omni_delivery_method === "Giao tại nhà";
			if (this.opsFilter === "bopis") return o.omni_delivery_method === "Nhận tại điểm bán";
			if (this.opsFilter === "manual") return Boolean(o.needs_manual || o.waiting_shipper);
			return true;
		});

		if (filtered.length) {
			const exists = filtered.some((o) => o.name === this.selectedDispatchOrder);
			if (!exists) this.selectedDispatchOrder = filtered[0].name;
		} else {
			this.selectedDispatchOrder = null;
		}

		const homeCount = allPending.filter((o) => o.omni_delivery_method === "Giao tại nhà").length;
		const bopisCount = allPending.filter((o) => o.omni_delivery_method === "Nhận tại điểm bán").length;
		const manualCount = allPending.filter((o) => o.needs_manual || o.waiting_shipper).length;

		$panel.html(`
			<div class="omni-ops-grid">
				<div class="omni-ops-card is-warn">
					<span>Đơn chưa phân chi nhánh</span>
					<strong>${format_num(counts.unassigned)} đơn</strong>
				</div>
				<div class="omni-ops-card is-info">
					<span>Chờ điều phối Shipper (thủ công)</span>
					<strong>${format_num(counts.waiting_shipper != null ? counts.waiting_shipper : counts.assigned)} đơn</strong>
				</div>
				<div class="omni-ops-card is-primary">
					<span>Đơn đang giao Shipper</span>
					<strong>${format_num(counts.shipping)} đơn</strong>
				</div>
				<div class="omni-ops-card is-danger">
					<span>Cần xử lý thủ công</span>
					<strong>${format_num(counts.manual != null ? counts.manual : manualCount)} đơn</strong>
				</div>
				<div class="omni-ops-card">
					<span>Shipper POS khả dụng</span>
					<strong>${format_num(posShippers.filter((s) => s.is_eligible).length)} / ${format_num(posShippers.length)}</strong>
				</div>
			</div>
			<div class="omni-dashboard-panel-heading" style="margin-top:16px;">
				<div>
					<h3>Điều phối đơn hàng Online &amp; Shipper (${format_num(allPending.length)})</h3>
					<p>Chọn đơn ở cột trái để xem xếp hạng 3 chi nhánh theo tồn khả dụng &amp; khoảng cách GPS Haversine (km) và thao tác 1-click</p>
				</div>
				<div class="omni-inline-controls">
					<button type="button" class="btn btn-sm btn-default" data-open-doctype="POS Closing Entry">POS Closing</button>
					<button type="button" class="btn btn-sm btn-default" data-open-doctype="COD Remittance">COD Remittance</button>
					${dispatch.can_dispatch ? '<button type="button" class="btn btn-sm btn-primary" data-auto-route>Tự động chia đơn &amp; Shipper</button>' : ""}
				</div>
			</div>
			<div class="omni-split-ops">
				<div class="omni-split-left">
					<div class="omni-ops-filters">
						<button type="button" class="omni-chip ${this.opsFilter === "all" ? "active" : ""}" data-ops-filter="all">Tất cả (${format_num(allPending.length)})</button>
						<button type="button" class="omni-chip ${this.opsFilter === "home" ? "active" : ""}" data-ops-filter="home">Giao tận nhà (${format_num(homeCount)})</button>
						<button type="button" class="omni-chip ${this.opsFilter === "bopis" ? "active" : ""}" data-ops-filter="bopis">BOPIS (${format_num(bopisCount)})</button>
						<button type="button" class="omni-chip is-danger ${this.opsFilter === "manual" ? "active" : ""}" data-ops-filter="manual">Cần xử lý thủ công (${format_num(manualCount)})</button>
					</div>
					<div class="omni-split-list">
						${
							!filtered.length
								? '<div class="omni-dashboard-empty" style="min-height:140px;">Không có đơn hàng nào trong nhóm lọc này.</div>'
								: filtered
										.map((o) => {
											const tone = ORDER_STATUS_TONES[o.omni_status] || "info";
											const selectedCls = o.name === this.selectedDispatchOrder ? "is-selected" : "";
											const methodBadge =
												o.omni_delivery_method === "Nhận tại điểm bán"
													? '<span class="omni-badge is-primary">BOPIS</span>'
													: '<span class="omni-badge is-info">Giao tận nhà</span>';
											const storeLabel = o.omni_assigned_store || o.omni_pickup_store;
											return `<div class="omni-dispatch-item ${selectedCls} ${(o.needs_manual || o.waiting_shipper) ? "is-manual" : ""}" data-select-dispatch="${esc(o.name)}">
												<div class="omni-dispatch-top">
													<b>${esc(o.name)}</b>
													<span class="omni-badge is-${tone}">${esc(o.omni_status)}</span>
												</div>
												<div class="omni-dispatch-cust">
													<span>${esc(o.customer_name || "")}${o.city ? ` · ${esc(o.city)}` : ""}</span>
													<b>${format_vnd(o.grand_total)}</b>
												</div>
												<div class="omni-dispatch-meta">
													${methodBadge}
													<span>${storeLabel ? `CN: <b>${esc(storeLabel)}</b>` : '<span class="text-danger">Chưa chia chi nhánh</span>'}</span>
													${o.omni_delivery_method === "Giao tại nhà" ? `<span>${o.omni_shipper ? `Shipper: <b>${esc(o.omni_shipper)}</b>` : o.waiting_shipper ? '<span class="omni-badge is-warning">Chờ điều phối Shipper</span>' : '<span class="text-muted">Chưa gán Shipper</span>'}</span>` : ""}
												</div>
												${o.needs_manual ? `<div class="omni-dispatch-alert">⚠ ${esc(o.omni_routing_reason)}</div>` : ""}
												${o.waiting_shipper && o.omni_shipper_dispatch_note ? `<div class="omni-dispatch-alert">${esc(o.omni_shipper_dispatch_note)}</div>` : ""}
											</div>`;
										})
										.join("")
						}
					</div>
				</div>
				<div class="omni-split-right" data-dispatch-detail>
					${
						this.selectedDispatchOrder
							? '<div class="omni-dashboard-empty">Đang tải đề xuất điều phối chi nhánh...</div>'
							: '<div class="omni-dashboard-empty">Chọn một đơn hàng ở cột trái để điều phối chi nhánh &amp; Shipper.</div>'
					}
				</div>
			</div>
			<div class="omni-dashboard-panel-heading" style="margin-top:20px;">
				<div>
					<h3>Quản lý Shipper theo từng chi nhánh POS (${format_num(posShippers.length)})</h3>
					<p>Mỗi Shipper được gán cố định vào 1 chi nhánh POS và chỉ nhìn thấy / xử lý đơn thuộc chi nhánh đó</p>
				</div>
				<div class="omni-inline-controls">
					<button type="button" class="btn btn-sm btn-default" data-open-doctype="POS Shipper">Danh sách POS Shipper</button>
					${dispatch.can_dispatch ? '<button type="button" class="btn btn-sm btn-primary" data-create-shipper>+ Tạo tài khoản Shipper</button>' : ""}
				</div>
			</div>
			${
				!posShippers.length
					? '<div class="omni-dashboard-empty" style="min-height:80px;">Chưa có Shipper nào được gán vào chi nhánh POS. Bấm <b>+ Tạo tài khoản Shipper</b> để cấu hình.</div>'
					: `<div class="omni-table-wrap">
						<table class="table table-bordered table-sm omni-table">
							<thead>
								<tr>
									<th>Shipper</th>
									<th>Chi nhánh POS</th>
									<th class="r">Đang giao / Giới hạn</th>
									<th class="r">COD đang giữ</th>
									<th>Trạng thái điều phối</th>
									<th class="r">Điều chỉnh nhanh</th>
								</tr>
							</thead>
							<tbody>
								${posShippers
									.map((s) => {
										const cap = s.max_active_orders > 0 ? `${s.active_deliveries} / ${s.max_active_orders}` : `${s.active_deliveries} / ∞`;
										const statusBadge = s.is_eligible
											? '<span class="omni-badge is-success">Sẵn sàng nhận đơn</span>'
											: `<span class="omni-badge is-danger">Không khả dụng</span><div class="small text-muted" style="margin-top:2px;">${esc(s.ineligible_reason || "")}</div>`;
										return `<tr>
											<td>
												<a href="/app/pos-shipper/${encodeURIComponent(s.name)}"><b>${esc(s.full_name)}</b></a>
												<div class="small text-muted">${esc(s.user)}${s.mobile_no ? " · " + esc(s.mobile_no) : ""}</div>
											</td>
											<td><b>${esc(s.retail_store || "")}</b></td>
											<td class="r"><b>${esc(cap)}</b></td>
											<td class="r">${format_vnd(s.held_cod || 0)}</td>
											<td>${statusBadge}</td>
											<td class="r" style="white-space:nowrap;">
												${
													dispatch.can_dispatch
														? `<button type="button" class="btn btn-xs btn-default" data-toggle-shipper-accept data-user="${esc(s.user)}" data-next="${s.can_accept_orders ? 0 : 1}">${s.can_accept_orders ? "Tạm ngưng nhận" : "Mở nhận đơn"}</button>
														   <button type="button" class="btn btn-xs btn-default" data-toggle-shipper-active data-user="${esc(s.user)}" data-next="${s.is_active ? 0 : 1}">${s.is_active ? "Tắt HĐ" : "Bật HĐ"}</button>`
														: ""
												}
											</td>
										</tr>`;
									})
									.join("")}
							</tbody>
						</table>
					</div>`
			}
		`);

		if (this.selectedDispatchOrder) {
			this.load_dispatch_detail(this.selectedDispatchOrder);
		}
	}

	load_dispatch_detail(orderName) {
		const $detail = this.$root.find("[data-dispatch-detail]");
		if (!$detail.length || !orderName) return;
		const order = ((this.revData.dispatch && this.revData.dispatch.pending_orders) || []).find(
			(o) => o.name === orderName
		);
		if (!order) return;

		const renderDetail = (suggestion, shippers) => {
			if (this.selectedDispatchOrder !== orderName) return;
			const stores = (suggestion && suggestion.stores) || [];
			const isHome = order.omni_delivery_method === "Giao tại nhà";

			const storeCardsHtml = stores
				.slice(0, 3)
				.map((st, idx) => {
					const isFull = st.stock_status === "full";
					const badgeHtml = isFull
						? '<span class="omni-badge is-success">Đủ hàng 100%</span>'
						: `<span class="omni-badge is-danger">${esc(st.stock_label || "Thiếu hàng")}</span>`;
					const itemsHtml = (st.items || [])
						.map(
							(it) => `<div class="omni-sku-row ${it.sufficient ? "is-ok" : "is-short"}">
								<span>${esc(it.item_code)}</span>
								<span>Cần <b>${format_num(it.required_qty)}</b> / Khả dụng <b>${format_num(it.available_qty)}</b></span>
							</div>`
						)
						.join("");
					return `<div class="omni-store-rank-card ${isFull ? "is-full" : "is-short"} ${st.is_recommended ? "is-best" : ""}">
						<div class="omni-store-rank-head">
							<div>
								<span class="omni-rank-num">#${idx + 1}</span>
								<b>${esc(st.display_name)}</b>
								${st.is_recommended ? '<span class="omni-badge is-info" style="margin-left:4px;">Đề xuất tối ưu</span>' : ""}
								${suggestion.current_store === st.store_name ? '<span class="omni-badge is-primary" style="margin-left:4px;">Đang gán</span>' : ""}
							</div>
							${badgeHtml}
						</div>
						<div class="omni-store-rank-meta">
							<span>📍 ${esc(st.geo_label || st.city || "Chưa rõ")}${st.distance_km != null ? ` · <b>${st.distance_km} km</b>` : ""}</span>
							<span>📦 Đang xử lý: <b>${format_num(st.active_orders)}</b> đơn</span>
						</div>
						<div class="omni-store-rank-items">${itemsHtml}</div>
						<div class="omni-store-rank-actions">
							<button type="button" class="btn btn-xs ${isFull ? "btn-primary" : "btn-default"}"
								data-split-assign-store
								data-order="${esc(orderName)}"
								data-store="${esc(st.store_name)}"
								data-reason="${esc(st.routing_reason || "")}">
								Chia về chi nhánh
							</button>
						</div>
					</div>`;
				})
				.join("");

			const shipperSectionHtml = isHome
				? `<div class="omni-shipper-assign-box">
					<div class="omni-shipper-assign-head">
						<b>Gán Shipper giao tận nhà</b>
						<span>1-click đẩy thẳng sang tab «Đang giao» của Shipper</span>
					</div>
					${
						!shippers || !shippers.length
							? '<div class="text-muted small">Chưa có tài khoản Shipper hoạt động.</div>'
							: `<div class="omni-shipper-list">
								${shippers
									.map(
										(sp) => `<div class="omni-shipper-row">
											<div>
												<b>${esc(sp.full_name)}</b>
												${sp.is_recommended ? ' <span class="omni-badge is-success">Rảnh nhất</span>' : ""}
												<div class="small text-muted">${esc(sp.user)} · Đang giao <b>${format_num(sp.active_deliveries)}</b> đơn</div>
											</div>
											<button type="button" class="btn btn-xs ${sp.is_recommended ? "btn-primary" : "btn-default"}"
												data-split-assign-shipper
												data-order="${esc(orderName)}"
												data-shipper="${esc(sp.user)}">
												Gán Shipper
											</button>
										</div>`
									)
									.join("")}
							</div>`
					}
				</div>`
				: "";

			$detail.html(`
				<div class="omni-detail-header">
					<div>
						<h4>
							<a href="/app/sales-order/${encodeURIComponent(order.name)}">${esc(order.name)}</a>
							· ${esc(order.customer_name || "")}
						</h4>
						<div class="small text-muted">
							📍 ${esc(suggestion.customer_address || order.city || "Chưa có địa chỉ giao hàng")}
						</div>
						${order.omni_routing_reason ? `<div class="small" style="margin-top:4px;color:${order.needs_manual ? "#C24141" : "#3B6B9B"};"><b>Lý do hiện tại:</b> ${esc(order.omni_routing_reason)}</div>` : ""}
					</div>
					<div class="omni-detail-total">
						<span>Tổng đơn</span>
						<strong>${format_vnd(order.grand_total)}</strong>
					</div>
				</div>
				<div class="omni-rank-section-title">Xếp hạng 3 chi nhánh tối ưu (Tồn khả dụng &rarr; GPS Haversine &rarr; Tải đơn)</div>
				<div class="omni-store-rank-grid">
					${storeCardsHtml || '<div class="omni-dashboard-empty">Chưa có chi nhánh hoạt động.</div>'}
				</div>
				${shipperSectionHtml}
			`);
		};

		const cached = this.dispatchDetailCache[orderName];
		if (cached) {
			renderDetail(cached.suggestion, cached.shippers);
			return;
		}

		$detail.html('<div class="omni-dashboard-empty">Đang phân tích tồn kho &amp; khoảng cách GPS chi nhánh...</div>');
		const calls = [
			frappe.call({
				method: "omni_retail.orders.dispatch.suggest_store_for_order",
				args: { sales_order_name: orderName },
			}),
		];
		if (order.omni_delivery_method === "Giao tại nhà") {
			calls.push(frappe.call({ method: "omni_retail.orders.dispatch.list_shippers_with_load" }));
		}
		Promise.all(calls)
			.then((results) => {
				const suggestion = (results[0] && results[0].message) || {};
				const shippers = results[1] ? results[1].message || [] : [];
				this.dispatchDetailCache[orderName] = { suggestion, shippers };
				renderDetail(suggestion, shippers);
			})
			.catch((err) => {
				$detail.html(`<div class="omni-dashboard-empty text-danger">Không tải được gợi ý điều phối: ${esc((err && err.message) || "Lỗi kết nối")}</div>`);
			});
	}

	open_stock_ledger_dialog(itemCode, warehouse) {
		frappe.call({
			method: "omni_retail.omni_retail.page.omni_dashboard.revenue_analytics.get_inventory_ledger_details",
			args: { item_code: itemCode, warehouse },
			freeze: true,
			freeze_message: "Đang tải sổ kho...",
		}).then((r) => {
			const rows = r.message || [];
			const html = !rows.length
				? '<div class="omni-dashboard-empty">Chưa có phát sinh nhập xuất kho cho mã hàng này.</div>'
				: `<div class="omni-table-wrap" style="max-height:420px;overflow-y:auto;">
					<table class="table table-bordered table-sm omni-table">
						<thead>
							<tr>
								<th>Ngày giờ</th>
								<th>Loại chứng từ</th>
								<th>Mã chứng từ</th>
								<th class="r">Biến động</th>
								<th class="r">Tồn sau GD</th>
								<th class="r">Giá vốn</th>
							</tr>
						</thead>
						<tbody>
							${rows
								.map(
									(l) => `<tr>
										<td style="white-space:nowrap;">${esc(l.posting_date)} ${esc(l.posting_time)}</td>
										<td>${esc(l.voucher_label)}</td>
										<td><b>${esc(l.voucher_no)}</b></td>
										<td class="r ${l.actual_qty >= 0 ? "is-pos" : "is-neg"}"><b>${l.actual_qty > 0 ? "+" : ""}${format_num(l.actual_qty)}</b></td>
										<td class="r">${format_num(l.qty_after_transaction)}</td>
										<td class="r">${format_vnd(l.valuation_rate)}</td>
									</tr>`
								)
								.join("")}
						</tbody>
					</table>
				</div>`;

			const d = new frappe.ui.Dialog({
				title: `Sổ nhập – xuất – chuyển kho: ${itemCode} (${warehouse})`,
				size: "large",
				fields: [{ fieldtype: "HTML", fieldname: "body", options: html }],
			});
			d.show();
		});
	}

	export_active_csv(section) {
		const target = section || (this.activeTab === "operations" ? "store_comparison" : this.activeTab);
		const params = new URLSearchParams({
			section: target,
			preset: this.filters.preset || "last_30",
			from_date: this.filters.from_date || "",
			to_date: this.filters.to_date || "",
			store: this.filters.store || "",
			item_group: this.filters.item_group || "",
			item_code: this.filters.item_code || "",
			payment_method: this.filters.payment_method || "",
			sort_by: this.filters.sort_by || "revenue",
			inventory_warehouse: this.filters.inventory_warehouse || "",
		});
		window.open(
			`/api/method/omni_retail.omni_retail.page.omni_dashboard.revenue_analytics.export_revenue_csv?${params.toString()}`,
			"_blank"
		);
	}

	draw_chart(key, elementId, labels, datasets, options) {
		if (this.charts[key]) {
			this.charts[key].destroy();
			delete this.charts[key];
		}
		const el = document.getElementById(elementId);
		if (!el) return;
		if (!labels.length || !datasets.length) {
			el.innerHTML = '<div class="omni-dashboard-empty">Chưa có dữ liệu biểu đồ.</div>';
			return;
		}
		el.innerHTML = "";
		this.charts[key] = new frappe.Chart(`#${elementId}`, {
			data: { labels, datasets },
			...options,
		});
	}
}
