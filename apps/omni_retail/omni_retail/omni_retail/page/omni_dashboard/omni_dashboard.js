frappe.pages["omni-dashboard"].on_page_load = function (wrapper) {
	wrapper.omni_dashboard = new OmniDashboard(wrapper);
};

frappe.pages["omni-dashboard"].on_page_show = function (wrapper) {
	wrapper.omni_dashboard.load();
};

const format_vnd = (value) =>
	`${new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 0 }).format(Math.round(Number(value) || 0))} đ`;

class OmniDashboard {
	constructor(wrapper) {
		this.page = frappe.ui.make_app_page({
			parent: wrapper,
			title: __("Bảng điều hành"),
			single_column: true,
		});
		this.$root = $(wrapper).find(".layout-main");
		this.charts = {};
		this.modes = { revenue: "channel", items: "quantity" };
		this.render_shell();
		this.bind_events();
		this.page.set_primary_action(__("Làm mới"), () => this.load(), "refresh");
	}

	render_shell() {
		this.$root.html(`
			<div class="omni-dashboard">
				<div class="omni-dashboard-heading">
					<div>
						<h2>${__("Bảng điều hành")}</h2>
						<p>${__("Tổng quan doanh thu, vận hành đơn hàng và tồn kho")}</p>
					</div>
				</div>
				<div class="omni-dashboard-kpis" data-kpis></div>
				<div class="omni-dashboard-grid">
					<section class="frappe-card omni-dashboard-panel omni-dashboard-panel-wide">
						<div class="omni-dashboard-panel-heading">
							<div>
								<h3>${__("Doanh thu 7 ngày gần nhất")}</h3>
								<p data-revenue-caption></p>
							</div>
							<div class="omni-dashboard-switch" data-dashboard-switch="revenue">
								<button type="button" data-mode="channel">${__("Theo kênh")}</button>
								<button type="button" data-mode="store">${__("Theo cửa hàng")}</button>
							</div>
						</div>
						<div id="omni-revenue-chart" class="omni-dashboard-chart"></div>
					</section>
					<section class="frappe-card omni-dashboard-panel">
						<div class="omni-dashboard-panel-heading">
							<div>
								<h3>${__("Đơn hàng theo trạng thái")}</h3>
								<p>${__("Đơn online đã submit")}</p>
							</div>
						</div>
						<div id="omni-status-chart" class="omni-dashboard-chart"></div>
					</section>
					<section class="frappe-card omni-dashboard-panel">
						<div class="omni-dashboard-panel-heading">
							<div>
								<h3>${__("Top 10 mã hàng bán chạy")}</h3>
								<p>${__("Trong 30 ngày gần nhất")}</p>
							</div>
							<div class="omni-dashboard-switch" data-dashboard-switch="items">
								<button type="button" data-mode="quantity">${__("Số lượng")}</button>
								<button type="button" data-mode="revenue">${__("Doanh thu")}</button>
							</div>
						</div>
						<div class="omni-dashboard-horizontal-chart" data-top-items></div>
					</section>
					<section class="frappe-card omni-dashboard-panel">
						<div class="omni-dashboard-panel-heading">
							<div>
								<h3>${__("Top 10 tồn kho")}</h3>
								<p>${__("Theo số lượng tồn hiện tại")}</p>
							</div>
						</div>
						<div id="omni-stock-chart" class="omni-dashboard-chart"></div>
					</section>
				</div>
			</div>
		`);
	}

	bind_events() {
		this.$root.on("click", "[data-dashboard-switch] button", (event) => {
			const $switch = $(event.currentTarget).closest("[data-dashboard-switch]");
			const group = $switch.attr("data-dashboard-switch");
			this.modes[group] = $(event.currentTarget).attr("data-mode");
			this.update_switch_states();
			if (group === "revenue") this.render_revenue_chart();
			if (group === "items") this.render_top_items();
		});
	}

	load() {
		return frappe.call({
			method: "omni_retail.omni_retail.page.omni_dashboard.omni_dashboard.get_dashboard_data",
			freeze: true,
			freeze_message: __("Đang tải dữ liệu điều hành..."),
		}).then((response) => {
			if (!response.message) {
				frappe.throw(__("Không nhận được dữ liệu Bảng điều hành."));
			}
			this.data = response.message;
			this.render();
		});
	}

	render() {
		this.render_kpis();
		this.update_switch_states();
		this.render_revenue_chart();
		this.render_store_revenue();
		this.render_status_chart();
		this.render_top_items();
		this.render_stock_chart();
	}

	render_kpis() {
		const kpis = this.data.kpis;
		const averageTime =
			kpis.average_processing_minutes === null
				? __("Chưa có dữ liệu")
				: this.format_duration(kpis.average_processing_minutes);
		this.$root.find("[data-kpis]").html(`
			<div class="omni-dashboard-kpi">
				<span>${__("Doanh thu")}</span>
				<div class="omni-dashboard-kpi-pair">
					<div><small>${__("Hôm nay")}</small><strong>${format_vnd(kpis.revenue_today)}</strong></div>
					<div><small>${__("Tuần này")}</small><strong>${format_vnd(kpis.revenue_week)}</strong></div>
				</div>
			</div>
			<div class="omni-dashboard-kpi">
				<span>${__("Giao thành công lần đầu")}</span>
				<strong class="omni-dashboard-kpi-value">${Number(kpis.first_delivery_rate).toFixed(1)}%</strong>
				<small>${__("Trong tổng đơn đã xuất giao")}</small>
			</div>
			<div class="omni-dashboard-kpi">
				<span>${__("Thời gian xử lý trung bình")}</span>
				<strong class="omni-dashboard-kpi-value">${frappe.utils.escape_html(averageTime)}</strong>
				<small>${__("Từ chờ xác nhận đến thành công")}</small>
			</div>
			<div class="omni-dashboard-kpi">
				<span>${__("Tiền COD shipper đang giữ")}</span>
				<strong class="omni-dashboard-kpi-value">${format_vnd(kpis.cod_held)}</strong>
				<small>${__("Đơn thành công chưa nộp đối soát")}</small>
			</div>
		`);
	}

	format_duration(value) {
		const minutes = Math.max(0, Math.round(Number(value)));
		const hours = Math.floor(minutes / 60);
		const remainingMinutes = minutes % 60;
		if (!hours) return `${remainingMinutes} ${__("phút")}`;
		return `${hours} ${__("giờ")} ${remainingMinutes} ${__("phút")}`;
	}

	update_switch_states() {
		this.$root.find("[data-dashboard-switch]").each((_, element) => {
			const group = $(element).attr("data-dashboard-switch");
			$(element)
				.find("button")
				.each((__, button) => {
					const active = $(button).attr("data-mode") === this.modes[group];
					$(button).toggleClass("active", active).attr("aria-pressed", active);
				});
		});
		this.$root
			.find("[data-revenue-caption]")
			.text(
				this.modes.revenue === "channel"
					? __("Theo kênh Web và POS")
					: __("Doanh thu POS và online theo kho xuất của từng cửa hàng")
			);
	}

	render_store_revenue() {
		this.$root.find("[data-store-revenue]").remove();
		const rows = this.data.charts.store_revenue_summary || [];
		const escape = frappe.utils.escape_html;
		const table = $(`<section class="frappe-card omni-dashboard-panel omni-dashboard-panel-wide" data-store-revenue>
			<h3>Doanh thu từng cửa hàng — 7 ngày gần nhất</h3>
			<p>Sau giảm giá, trước thuế; đã trừ trả hàng. Online phân theo kho xuất từng dòng hàng.</p>
			<div style="overflow-x:auto"><table class="table table-bordered">
			<thead><tr><th>Cửa hàng</th><th>Bán tại quầy</th><th>Online</th><th>Tổng doanh thu</th></tr></thead>
			<tbody>${rows.map(row => `<tr><td>${escape(row.store_name)}</td><td>${format_vnd(row.pos)}</td><td>${format_vnd(row.web)}</td><td>${format_vnd(row.total)}</td></tr>`).join("")}</tbody>
			<tfoot><tr><th>Tổng cộng</th>${["pos", "web", "total"].map(key => `<th>${format_vnd(rows.reduce((sum, row) => sum + row[key], 0))}</th>`).join("")}</tr></tfoot>
			</table></div></section>`);
		this.$root.find("#omni-revenue-chart").closest(".omni-dashboard-panel").after(table);
	}

	render_revenue_chart() {
		const by = this.modes.revenue === "channel" ? "revenue_by_channel" : "revenue_by_store";
		const data = this.data.charts[by];
		const datasets = data.datasets.map((dataset) => ({
			name: dataset.name,
			values: dataset.values,
		}));
		const labels = data.labels.map((label) => frappe.datetime.str_to_user(label));
		this.draw_chart("revenue", "omni-revenue-chart", labels, datasets, {
			type: this.modes.revenue === "channel" ? "line" : "bar",
			height: 280,
			colors: ["#2563eb", "#10b981", "#f59e0b", "#8b5cf6", "#ef4444"],
			axisOptions: { xAxisMode: "tick", yAxisMode: "span", xIsSeries: 1 },
			lineOptions: { regionFill: 1 },
			barOptions: { spaceRatio: 0.45 },
			tooltipOptions: {
				formatTooltipY: (value) => format_vnd(value),
			},
		});
	}

	render_status_chart() {
		const data = this.data.charts.orders_by_status;
		const status_colors = {
			"Chờ xác nhận": "#737b84",
			"Đang xử lý": "#2874b8",
			"Sẵn sàng giao hàng": "#2874b8",
			"Sẵn sàng nhận tại điểm bán": "#2874b8",
			"Đang giao hàng": "#2874b8",
			"Thành công": "#24844f",
			"Giao thất bại": "#c87719",
			"Đã trả hàng": "#c87719",
			"Đã hủy": "#c33b36",
		};
		this.draw_chart(
			"status",
			"omni-status-chart",
			data.labels,
			[{ name: __("Số đơn"), values: data.values }],
			{
				type: "donut",
				height: 280,
				colors: data.labels.map((status) => status_colors[status] || "#737b84"),
				tooltipOptions: {
					formatTooltipY: (value) => `${Number(value).toLocaleString("vi-VN")} ${__("đơn")}`,
				},
			}
		);
	}

	render_top_items() {
		const data =
			this.modes.items === "quantity"
				? this.data.charts.top_items.by_quantity
				: this.data.charts.top_items.by_revenue;
		const container = this.$root.find("[data-top-items]").get(0);
		if (!data.labels.length) {
			container.innerHTML = `<div class="omni-dashboard-empty">${__("Chưa có dữ liệu bán hàng")}</div>`;
			return;
		}

		const maximum = Math.max(...data.values, 0);
		container.innerHTML = data.labels
			.map((label, index) => {
				const value = Number(data.values[index]);
				const width = maximum > 0 ? Math.max(0, (value / maximum) * 100) : 0;
				const display =
					this.modes.items === "revenue"
						? format_vnd(value)
						: Number(value).toLocaleString("vi-VN");
				return `
					<div class="omni-dashboard-bar-row">
						<span class="omni-dashboard-bar-label">${frappe.utils.escape_html(label)}</span>
						<div class="omni-dashboard-bar-track"><div style="width:${width}%"></div></div>
						<strong>${display}</strong>
					</div>`;
			})
			.join("");
	}

	render_stock_chart() {
		const data = this.data.charts.top_stock;
		this.draw_chart(
			"stock",
			"omni-stock-chart",
			data.labels,
			[{ name: __("Số lượng tồn"), values: data.values }],
			{
				type: "bar",
				height: 280,
				colors: ["#0f766e"],
				axisOptions: { xAxisMode: "tick", yAxisMode: "span" },
				barOptions: { spaceRatio: 0.4 },
				tooltipOptions: {
					formatTooltipY: (value) => Number(value).toLocaleString("vi-VN"),
				},
			}
		);
	}

	draw_chart(key, elementId, labels, datasets, options) {
		if (this.charts[key]) {
			this.charts[key].destroy();
			delete this.charts[key];
		}
		const element = document.getElementById(elementId);
		if (!labels.length || !datasets.length) {
			element.innerHTML = `<div class="omni-dashboard-empty">${__("Chưa có dữ liệu")}</div>`;
			return;
		}
		element.innerHTML = "";
		this.charts[key] = new frappe.Chart(`#${elementId}`, {
			data: { labels, datasets },
			...options,
		});
	}
}
