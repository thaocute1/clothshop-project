frappe.ready(function () {
	const root = $("#purchase-plans");
	const list = $("#plans-list");
	const detail = $("#plans-detail");
	const boss = $("#admin-console-root").length > 0;
	const esc = (v) => frappe.utils.escape_html(String(v ?? ""));
	const number = (v) => Number(v || 0).toLocaleString("vi-VN");
	const date = (v) => v ? v.split("-").reverse().join("/") : "—";
	const call = async (method, args) => (await frappe.call({ method, args })).message;
	const size = 10;
	let page = 0, request = 0, timer, selected = "";
	const tones = { "Chờ duyệt": "warning", "Đã tạo PO": "success", "Đã gửi NCC": "success", "Lỗi": "danger" };

	async function showPlan(name) {
		selected = name;
		detail.text("Đang tải chi tiết…");
		try {
			const p = await call("frappe.client.get", { doctype: "Purchase Plan", name });
			if (selected !== name) return;
			const rows = p.items || [];
			detail.html(`
				<div class="flex flex-wrap justify-between items-center gap-2 mb-3">
					<strong>${esc(name)} · ${rows.length} dòng sản phẩm</strong>
					<div class="flex flex-wrap gap-2">
						${$("#admin-console-root").attr("data-is-admin") === "1" ? `<a class="md-btn md-btn-sm md-btn-secondary" href="/app/purchase-plan/${encodeURIComponent(name)}">Mở phiếu đầy đủ</a>` : ""}
						${boss && p.status === "Chờ duyệt" ? `
							<button class="adm-approve-plan md-btn md-btn-sm md-btn-success" data-plan="${esc(name)}">Duyệt và tạo đơn nháp</button>
							<button class="adm-reject-plan md-btn md-btn-sm md-btn-danger-outline" data-plan="${esc(name)}">Từ chối</button>` : ""}
						<button class="md-btn md-btn-sm md-btn-secondary" id="plans-close">Đóng chi tiết</button>
					</div>
				</div>
				${p.ai_summary ? `<p class="md-kpi-meta whitespace-pre-line mb-3">${esc(p.ai_summary)}</p>` : ""}
				${p.purchase_orders ? `<p>Đơn mua hàng: ${esc(p.purchase_orders)}</p>` : ""}
				<div class="md-table-wrap max-h-96"><table class="md-table">
					<thead><tr><th>Sản phẩm</th><th>Nhà cung cấp</th><th>Tồn kho</th><th>Dự báo AI</th><th>Đề xuất</th><th>Duyệt mua</th><th>Thành tiền</th></tr></thead>
					<tbody>${rows.map(r => `<tr><td>${esc(r.item_name)}<div class="md-kpi-meta">${esc(r.item_code)}</div></td>
						<td>${esc(r.supplier || "—")}</td><td>${number(r.current_stock)}</td><td>${number(r.ai_forecast)}</td>
						<td>${number(r.suggested_qty)}</td><td>${number(r.approved_qty)}</td><td class="whitespace-nowrap">${number(r.amount)} đ</td></tr>`).join("")}
					</tbody>
				</table></div>`);
		} catch {
			if (selected === name) detail.text("Không tải được chi tiết kế hoạch.");
		}
	}

	async function refresh(poll = false) {
		clearTimeout(timer);
		const id = ++request;
		const status = $("#plans-status").val();
		if (!poll) {
			selected = "";
			detail.empty();
			list.text("Đang tải kế hoạch…");
		}
		try {
			const rows = await call("frappe.client.get_list", {
				doctype: "Purchase Plan", fields: JSON.stringify(["name", "status", "forecast_from", "forecast_to", "total_amount", "triggered_by"]),
				filters: JSON.stringify(status ? { status } : {}), order_by: "creation desc", limit_start: page * size, limit_page_length: size + 1,
			});
			if (id !== request) return;
			const plans = rows.slice(0, size);
			list.html(`<div class="md-table-wrap"><table class="md-table">
				<thead><tr><th>Mã kế hoạch</th><th>Kỳ dự báo</th><th>Người lập</th><th>Trạng thái</th><th class="text-right">Tổng tiền</th></tr></thead>
				<tbody>${plans.map(p => `<tr>
					<td><button type="button" data-plan-open="${esc(p.name)}" class="font-bold underline underline-offset-4">${esc(p.name)}</button></td>
					<td class="whitespace-nowrap">${esc(date(p.forecast_from))} – ${esc(date(p.forecast_to))}</td>
					<td>${esc(p.triggered_by || "—")}</td>
					<td><span class="md-badge md-badge-${tones[p.status] || "neutral"}">${esc(p.status)}</span></td>
					<td class="text-right font-bold whitespace-nowrap">${number(p.total_amount)} đ</td>
				</tr>`).join("") || '<tr><td colspan="5" class="text-center">Không có kế hoạch phù hợp.</td></tr>'}</tbody>
			</table></div>
			${page || rows.length > size ? `<div class="mt-3 flex items-center justify-end gap-3">
				<button class="md-btn md-btn-sm md-btn-secondary" data-page="-1" ${page ? "" : "disabled"}>Trước</button>
				Trang ${page + 1}<button class="md-btn md-btn-sm md-btn-secondary" data-page="1" ${rows.length > size ? "" : "disabled"}>Sau</button></div>` : ""}`);
			if (plans.some(p => p.status === "Đang chạy")) {
				timer = setTimeout(() => { if (root.is(":visible")) refresh(true); }, 5000);
			}
		} catch {
			if (id === request) list.text("Không tải được kế hoạch. Nhấn Làm mới để thử lại.");
		}
	}

	root.on("plans:refresh", () => refresh());
	$("#plans-refresh").on("click", () => refresh());
	$("#plans-status").on("change", () => { page = 0; refresh(); });
	list.on("click", "[data-page]", function () { page += Number(this.dataset.page); refresh(); });
	list.on("click", "[data-plan-open]", function () { showPlan(this.dataset.planOpen); });
	detail.on("click", "#plans-close", () => { selected = ""; detail.empty(); });

	const form = $("#plans-period");
	$("#plans-run").on("click", async function () {
		if (form.hasClass("hidden") && !form.find("[name=forecast_from]").val()) {
			const cfg = await call("omni_retail.forecasting.tasks.get_forecast_dialog_defaults", {});
			form.find("[name=forecast_from]").val(cfg.default_forecast_from);
			form.find("[name=forecast_to]").val(cfg.default_forecast_to);
			form.find("[name=use_ai]").prop("checked", !!cfg.ai_enabled);
		}
		form.toggleClass("hidden");
		$(this).attr("aria-expanded", String(!form.hasClass("hidden")));
	});
	form.on("submit", async function (e) {
		e.preventDefault();
		const args = Object.fromEntries(new FormData(this));
		if (args.forecast_to <= args.forecast_from) return frappe.msgprint("Ngày kết thúc phải sau ngày bắt đầu.");
		args.use_ai = args.use_ai ? 1 : 0;
		form.find("button").prop("disabled", true);
		try {
			await call("omni_retail.forecasting.tasks.run_now", args);
			form.addClass("hidden");
			$("#plans-run").attr("aria-expanded", "false");
			$("#plans-status").val("").trigger("change");
		} finally {
			form.find("button").prop("disabled", false);
		}
	});

	if (!boss) {
		function syncHash() {
			const open = location.hash === "#replenishment";
			root.toggleClass("hidden", !open);
			if (open) refresh();
		}
		window.addEventListener("hashchange", syncHash);
		syncHash();
	}
});
