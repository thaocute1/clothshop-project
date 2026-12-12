function renderPurchasePlanVisuals(frm) {
	const items = frm.doc.items || [];
	const safeName = (frm.doc.name || "new").replace(/[^A-Za-z0-9_-]/g, "-");
	const containerId = `omni-purchase-plan-visuals-${safeName}`;
	const chartId = `${containerId}-chart`;
	const $items = $(frm.fields_dict.items.wrapper);
	$items.prev(".omni-purchase-plan-visuals").remove();
	$items.before(`
		<section class="omni-purchase-plan-visuals" id="${containerId}">
			<h4>So sánh tồn kho và dự báo AI</h4>
			<div class="omni-purchase-plan-chart" id="${chartId}"></div>
			<div class="omni-mape-previous" aria-live="polite">Đang tải kết quả MAPE kỳ trước...</div>
		</section>
	`);

	if (items.length) {
		new frappe.Chart(`#${chartId}`, {
			data: {
				labels: items.map((row) => row.item_code || row.item_name),
				datasets: [
					{ name: "Tồn hiện tại", values: items.map((row) => flt(row.current_stock)) },
					{ name: "Dự báo sau AI", values: items.map((row) => flt(row.ai_forecast)) },
				],
			},
			type: "bar",
			height: 260,
			colors: ["#8b98a5", "#2874b8"],
		});
	} else {
		$(`#${chartId}`).html('<div class="text-muted">Chưa có mặt hàng để so sánh.</div>');
	}

	const grid = frm.fields_dict.items.grid;
	(grid.grid_rows || []).forEach((row) => {
		const factor = flt(row.doc.ai_factor == null ? 1 : row.doc.ai_factor);
		if (row.wrapper) row.wrapper.toggleClass("ai-factor-adjusted", Math.abs(factor - 1) > 0.000001);
	});

	const beforeDate = frm.doc.forecast_from || frm.doc.run_date || frappe.datetime.get_today();
	frappe.db.get_list("Purchase Plan", {
		fields: ["name", "forecast_to", "baseline_mape", "ai_mape", "mape_improvement_text"],
		filters: [
			["forecast_to", "<", beforeDate],
			["name", "!=", frm.doc.name],
		],
		order_by: "forecast_to desc, modified desc",
		limit: 1,
	}).then((plans) => {
		const plan = plans && plans[0];
		const $result = $(`#${containerId} .omni-mape-previous`);
		if (!plan) {
			$result.text("Chưa có kết quả MAPE của kỳ trước.");
			return;
		}
		const baseline = plan.baseline_mape == null ? "—" : `${flt(plan.baseline_mape).toFixed(2)}%`;
		const ai = plan.ai_mape == null ? "—" : `${flt(plan.ai_mape).toFixed(2)}%`;
		const summary = plan.mape_improvement_text
			? frappe.utils.escape_html(plan.mape_improvement_text)
			: `MAPE nền: ${baseline} · AI: ${ai}`;
		$result.html(`
			<strong>MAPE kỳ trước (${frappe.utils.escape_html(plan.name)})</strong>
			<span>${summary}</span>
			<small>Nền ${baseline} · AI ${ai}</small>
		`);
	}).catch((error) => {
		$(`#${containerId} .omni-mape-previous`).text(
			`Không tải được MAPE kỳ trước: ${error.message || "lỗi truy vấn"}`
		);
	});
}

frappe.ui.form.on("Purchase Plan", {
	refresh(frm) {
		const color = {
			"Đang chạy": "orange", "Chờ duyệt": "yellow", "Đã tạo PO": "blue",
			"Đã gửi NCC": "green", "Từ chối": "red", "Lỗi": "red",
		}[frm.doc.status];
		frm.page.set_indicator(frm.doc.status, color || "gray");
		frm.set_df_property("items", "read_only", frm.doc.status !== "Chờ duyệt");

		if (frm.is_new()) return;
		renderPurchasePlanVisuals(frm);

		if (frm.doc.forecast_to && frm.doc.forecast_to < frappe.datetime.get_today()) {
			frm.add_custom_button("Tính MAPE", () => {
				frappe.call({
					method: "omni_retail.forecasting.mape.calculate_plan_mape",
					args: { plan_name: frm.doc.name },
					freeze: true,
					freeze_message: "Đang đối chiếu số bán thực tế...",
				}).then((r) => {
					const result = r.message || {};
					frappe.show_alert({
						message: result.mape_improvement_text
							|| `MAPE nền: ${result.baseline_mape ?? "-"}%; AI: ${result.ai_mape ?? "-"}%`,
						indicator: "green",
					});
					frm.reload_doc();
				});
			});
		}

		if (frm.doc.status === "Chờ duyệt") {
			frm.add_custom_button("Duyệt & tạo đơn mua hàng", () => {
				const run = () =>
					frappe.confirm("Duyệt kế hoạch và tạo Purchase Order nháp cho từng nhà cung cấp?", () => {
						frm.call("approve_and_create_pos").then((r) => {
							frappe.show_alert({ message: `Đã tạo ${(r.message || []).length} đơn mua hàng`, indicator: "green" });
							frm.reload_doc();
						});
					});
				frm.is_dirty() ? frm.save().then(run) : run();
			}).addClass("btn-primary");
			frm.add_custom_button("Từ chối", () => frm.call("reject").then(() => frm.reload_doc()));
		}

		if (frm.doc.status === "Đã tạo PO") {
			frm.add_custom_button("Xác nhận PO & gửi email nhà cung cấp", () => {
				frappe.confirm("Xác nhận các đơn mua hàng và gửi email cho nhà cung cấp?", () => {
					frm.call({ method: "send_to_suppliers", doc: frm.doc, freeze: true, freeze_message: "Đang gửi..." }).then((r) => {
						const m = r.message || {};
						let msg = `Đã gửi ${(m.sent || []).length} đơn.`;
						if ((m.no_email || []).length) msg += `<br>Chưa có email đặt hàng: ${m.no_email.join(", ")}`;
						frappe.msgprint(msg);
						frm.reload_doc();
					});
				});
			}).addClass("btn-primary");
		}

		const pos = (frm.doc.purchase_orders || "").split("\n").filter(Boolean);
		if (pos.length) {
			frm.add_custom_button("Xem đơn mua hàng", () => {
				frappe.set_route("List", "Purchase Order", { omni_purchase_plan: frm.doc.name });
			});
		}

		if (["Chờ duyệt", "Đã tạo PO", "Đã gửi NCC"].includes(frm.doc.status)) {
			frm.add_custom_button("Tạo kế hoạch chuyển hàng đồng bộ", () => {
				frappe.call({
					method: "omni_retail.omni_retail.doctype.transfer_plan.transfer_plan.create_transfer_plan",
					args: { source_purchase_plan: frm.doc.name },
					freeze: true,
					freeze_message: "Đang đồng bộ kế hoạch chuyển hàng theo dự báo AI...",
				}).then((r) => {
					if (r.message) {
						frappe.show_alert({ message: `Đã tạo Transfer Plan ${r.message}`, indicator: "green" });
						frappe.set_route("Form", "Transfer Plan", r.message);
					}
				});
			});
		}
	},
	items_add(frm) {
		renderPurchasePlanVisuals(frm);
	},
	items_remove(frm) {
		renderPurchasePlanVisuals(frm);
	},
});

frappe.ui.form.on("Purchase Plan Item", {
	approved_qty(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		frappe.model.set_value(cdt, cdn, "amount", flt(row.approved_qty) * flt(row.rate));
	},
	rate(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		frappe.model.set_value(cdt, cdn, "amount", flt(row.approved_qty) * flt(row.rate));
	},
});
