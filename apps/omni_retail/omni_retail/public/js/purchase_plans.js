frappe.ready(function () {
	const root = $("#purchase-plans");
	const list = $("#plans-list");
	const detail = $("#plans-detail");
	const boss = $("#admin-console-root").length > 0;
	const inWarehouseHub = $("#panel-step-1").length > 0;
	const isAdminUser = Boolean(window.frappe && frappe.boot && frappe.boot.user && frappe.boot.user.roles && frappe.boot.user.roles.includes("System Manager"));
	const esc = (v) => frappe.utils.escape_html(String(v ?? ""));
	const number = (v) => Number(v || 0).toLocaleString("vi-VN");
	const pct = (v) => (v == null || v === "" ? "—" : `${Number(v).toFixed(2)}%`);
	const date = (v) => (v ? v.split("-").reverse().join("/") : "—");
	const todayIso = () => new Date().toISOString().slice(0, 10);
	const call = async (method, args, opts = {}) =>
		(await frappe.call(Object.assign({ method, args }, opts))).message;
	const size = 10;
	let page = 0, request = 0, timer, selected = "", currentPlan = null;
	const tones = {
		"Đang chạy": "info",
		"Chờ duyệt": "warning",
		"Đã tạo PO": "info",
		"Đã gửi NCC": "success",
		"Từ chối": "danger",
		"Lỗi": "danger",
	};

	function collectEditedQty() {
		const edits = {};
		detail.find(".plan-qty-inp").each(function () {
			edits[this.dataset.row] = Math.max(0, Number(this.value || 0));
		});
		return edits;
	}

	function recomputeDetailTotal() {
		let total = 0;
		detail.find(".plan-qty-inp").each(function () {
			const qty = Math.max(0, Number(this.value || 0));
			const rate = Number(this.dataset.rate || 0);
			const amt = qty * rate;
			total += amt;
			$(this).closest("tr").find(".plan-row-amt").text(`${number(Math.round(amt))} đ`);
		});
		detail.find("#plan-detail-total").text(`${number(Math.round(total))} đ`);
	}

	function renderComparisonChart(rows) {
		if (!rows.length) return '<div class="md-kpi-meta">Chưa có mặt hàng để so sánh.</div>';
		const top = rows.slice().sort((a, b) => Number(b.ai_forecast || 0) - Number(a.ai_forecast || 0)).slice(0, 10);
		const maxVal = Math.max(1, ...top.flatMap((r) => [Number(r.current_stock || 0), Number(r.ai_forecast || 0)]));
		return `
			<div class="space-y-2">
				<div class="flex flex-wrap items-center justify-between gap-2 text-xs">
					<strong class="text-[#1B2A4A]">So sánh Tồn kho và Dự báo AI (Top ${top.length} SKU)</strong>
					<div class="flex items-center gap-3 text-[#5A657C]">
						<span class="inline-flex items-center gap-1"><span class="inline-block w-2.5 h-2.5 rounded-sm bg-[#8B98A5]"></span>Tồn hiện tại</span>
						<span class="inline-flex items-center gap-1"><span class="inline-block w-2.5 h-2.5 rounded-sm bg-[#1B2A4A]"></span>Dự báo sau AI</span>
					</div>
				</div>
				<div class="grid gap-2">
					${top.map((r) => {
						const st = Number(r.current_stock || 0);
						const fc = Number(r.ai_forecast || 0);
						const stW = Math.min(100, Math.round((st / maxVal) * 100));
						const fcW = Math.min(100, Math.round((fc / maxVal) * 100));
						return `<div class="grid grid-cols-12 items-center gap-2 text-xs">
							<div class="col-span-4 sm:col-span-3 truncate font-semibold text-[#1B2A4A]" title="${esc(r.item_name || r.item_code)}">${esc(r.item_code)}</div>
							<div class="col-span-8 sm:col-span-9 space-y-1">
								<div class="flex items-center gap-2">
									<div class="flex-1 h-2 rounded bg-[#F2ECE3] overflow-hidden"><div class="h-full bg-[#8B98A5]" style="width:${stW}%"></div></div>
									<span class="w-12 text-right tabular-nums text-[#5A657C]">${number(st)}</span>
								</div>
								<div class="flex items-center gap-2">
									<div class="flex-1 h-2 rounded bg-[#F2ECE3] overflow-hidden"><div class="h-full bg-[#1B2A4A]" style="width:${fcW}%"></div></div>
									<span class="w-12 text-right tabular-nums font-bold text-[#1B2A4A]">${number(fc)}</span>
								</div>
							</div>
						</div>`;
					}).join("")}
				</div>
			</div>`;
	}

	async function loadPreviousMape(plan) {
		const $box = detail.find("#plan-prev-mape");
		if (!$box.length) return;
		try {
			const beforeDate = plan.forecast_from || plan.run_date || todayIso();
			const rows = await call("frappe.client.get_list", {
				doctype: "Purchase Plan",
				fields: JSON.stringify(["name", "forecast_to", "baseline_mape", "ai_mape", "mape_improvement_text"]),
				filters: JSON.stringify([["forecast_to", "<", beforeDate], ["name", "!=", plan.name]]),
				order_by: "forecast_to desc, modified desc",
				limit_page_length: 1,
			});
			const prev = rows && rows[0];
			if (!prev) {
				$box.html('<span class="text-[#5A657C]">Chưa có kết quả MAPE của kỳ trước.</span>');
				return;
			}
			const summary = prev.mape_improvement_text
				? esc(prev.mape_improvement_text)
				: `MAPE nền: ${pct(prev.baseline_mape)} · AI: ${pct(prev.ai_mape)}`;
			$box.html(`
				<strong class="text-[#1B2A4A]">MAPE kỳ trước (${esc(prev.name)}):</strong>
				<span>${summary}</span>
				<span class="text-[#5A657C]">(Nền ${pct(prev.baseline_mape)} · AI ${pct(prev.ai_mape)})</span>
			`);
		} catch {
			$box.text("Không tải được MAPE kỳ trước.");
		}
	}

	async function showPlan(name) {
		selected = name;
		detail.html('<div class="md-card-subtle p-4 text-sm text-[#5A657C]">Đang tải chi tiết kế hoạch…</div>');
		try {
			const p = await call("frappe.client.get", { doctype: "Purchase Plan", name });
			if (selected !== name) return;
			currentPlan = p;
			const rows = p.items || [];
			const editable = (boss || inWarehouseHub) && p.status === "Chờ duyệt";
			const canApproveReject = boss && p.status === "Chờ duyệt";
			const canCalcMape = Boolean(p.forecast_to && p.forecast_to < todayIso());
			const poList = (p.purchase_orders || "").split("\n").map((s) => s.trim()).filter(Boolean);

			detail.html(`
				<div class="md-card-subtle p-4 space-y-4">
					<div class="flex flex-wrap justify-between items-start gap-3 pb-3 border-b border-[#E5DDD2]">
						<div class="space-y-1">
							<div class="flex flex-wrap items-center gap-2">
								<strong class="text-base text-[#1B2A4A]">${esc(name)}</strong>
								<span class="md-badge md-badge-${tones[p.status] || "neutral"}">${esc(p.status)}</span>
								<span class="text-xs text-[#5A657C]">${rows.length} dòng sản phẩm</span>
							</div>
							<div class="text-xs text-[#5A657C] flex flex-wrap gap-x-4 gap-y-1">
								<span>Kỳ dự báo: <b>${esc(date(p.forecast_from))} – ${esc(date(p.forecast_to))}</b></span>
								<span>Người lập: <b>${esc(p.triggered_by || "—")}</b></span>
								${p.approved_by ? `<span>Người duyệt: <b>${esc(p.approved_by)}</b></span>` : ""}
								<span>Tổng tiền: <b id="plan-detail-total" class="text-[#1B2A4A]">${number(p.total_amount)} đ</b></span>
							</div>
						</div>
						<div class="flex flex-wrap gap-2">
							${editable ? `
								<button type="button" id="plan-save-qty" class="md-btn md-btn-sm md-btn-secondary" data-plan="${esc(name)}">Lưu số lượng</button>
							` : ""}
							${canApproveReject ? `
								<button type="button" id="plan-approve" class="md-btn md-btn-sm md-btn-success" data-plan="${esc(name)}">Duyệt &amp; tạo đơn nháp</button>
								<button type="button" id="plan-reject" class="md-btn md-btn-sm md-btn-danger-outline" data-plan="${esc(name)}">Từ chối</button>
							` : ""}
							${p.status === "Đã tạo PO" ? `
								<button type="button" id="plan-send-suppliers" class="md-btn md-btn-sm md-btn-primary" data-plan="${esc(name)}">Xác nhận đơn và gửi nhà cung cấp</button>
							` : ""}
							${canCalcMape ? `
								<button type="button" id="plan-calc-mape" class="md-btn md-btn-sm md-btn-secondary" data-plan="${esc(name)}">Tính MAPE</button>
							` : ""}
							<button type="button" class="md-btn md-btn-sm md-btn-secondary" id="plans-close">Đóng chi tiết</button>
						</div>
					</div>

					${p.ai_summary ? `<div class="p-3 rounded-lg bg-white border border-[#E5DDD2] text-xs text-[#1B2A4A] whitespace-pre-line">${esc(p.ai_summary)}</div>` : ""}

					${poList.length ? `<div class="flex flex-wrap items-center gap-2 text-xs">
						<span class="font-bold text-[#1B2A4A]">Đơn đặt hàng đã tạo</span>
						${poList.map((po) => inWarehouseHub && p.status === "Đã gửi NCC"
							? `<button type="button" class="md-btn md-btn-sm md-btn-secondary" data-plan-receive="${esc(po)}">Nhận hàng theo đơn ${esc(po)}</button>`
							: (boss || isAdminUser)
							? `<a href="/app/purchase-order/${encodeURIComponent(po)}" target="_blank" rel="noopener" class="px-2 py-0.5 rounded bg-white border border-[#D4C8B8] font-bold text-[#1B2A4A] hover:bg-[#F2ECE3] no-underline">${esc(po)} ↗</a>`
							: `<span class="px-2 py-0.5 rounded bg-white border border-[#D4C8B8] font-bold text-[#1B2A4A]">${esc(po)}</span>`
						).join("")}
					</div>` : ""}

					${(p.baseline_mape != null || p.ai_mape != null) ? `<div class="p-2.5 rounded-lg bg-white border border-[#E5DDD2] text-xs">
						<strong class="text-[#1B2A4A]">MAPE kỳ này:</strong>
						${p.mape_improvement_text ? esc(p.mape_improvement_text) : `Nền ${pct(p.baseline_mape)} · AI ${pct(p.ai_mape)}`}
					</div>` : ""}

					<div class="p-3 rounded-lg bg-white border border-[#E5DDD2] space-y-2.5">
						${renderComparisonChart(rows)}
						<div id="plan-prev-mape" class="pt-2 border-t border-[#F0E9DF] text-xs" aria-live="polite">Đang tải kết quả MAPE kỳ trước…</div>
					</div>

					<div class="md-table-wrap max-h-[420px]">
						<table class="md-table">
							<thead>
								<tr>
									<th>Sản phẩm</th>
									<th>Nhà cung cấp</th>
									<th class="text-right">Tồn kho</th>
									<th class="text-right">Dự báo AI</th>
									<th class="text-right">Đề xuất</th>
									<th class="text-right">Duyệt mua</th>
									<th class="text-right">Thành tiền</th>
								</tr>
							</thead>
							<tbody>
								${rows.map((r) => {
									const factor = Number(r.ai_factor == null ? 1 : r.ai_factor);
									const adjusted = Math.abs(factor - 1) > 0.0001;
									return `<tr class="${adjusted ? "bg-[#FFFBF2]" : ""}">
										<td>
											<div class="font-bold text-[#1B2A4A]">${esc(r.item_name || r.item_code)}</div>
											<div class="md-kpi-meta">${esc(r.item_code)}${r.reason ? ` · ${esc(r.reason)}` : ""}</div>
										</td>
										<td>${esc(r.supplier || "—")}</td>
										<td class="text-right tabular-nums">${number(r.current_stock)}</td>
										<td class="text-right tabular-nums">
											<div>${number(r.ai_forecast)}</div>
											${adjusted ? `<div class="text-[11px] font-bold text-[#9A6418]">AI x${factor.toFixed(2)}</div>` : ""}
										</td>
										<td class="text-right tabular-nums">${number(r.suggested_qty)}</td>
										<td class="text-right tabular-nums">
											${editable
												? `<input type="number" min="0" step="1" class="plan-qty-inp md-input w-20 text-right tabular-nums" data-row="${esc(r.name)}" data-rate="${Number(r.rate || 0)}" value="${Number(r.approved_qty || 0)}" aria-label="Duyệt mua ${esc(r.item_code)}">`
												: number(r.approved_qty)}
										</td>
										<td class="plan-row-amt text-right whitespace-nowrap tabular-nums font-semibold">${number(r.amount)} đ</td>
									</tr>`;
								}).join("")}
							</tbody>
						</table>
					</div>
				</div>
			`);
			loadPreviousMape(p);
		} catch {
			if (selected === name) detail.text("Không tải được chi tiết kế hoạch.");
		}
	}

	async function refresh(poll = false, keepSelected = false) {
		clearTimeout(timer);
		const id = ++request;
		const status = $("#plans-status").val();
		if (!poll && !keepSelected) {
			selected = "";
			currentPlan = null;
			detail.empty();
			list.text("Đang tải kế hoạch…");
		}
		try {
			const rows = await call("frappe.client.get_list", {
				doctype: "Purchase Plan",
				fields: JSON.stringify(["name", "status", "forecast_from", "forecast_to", "total_amount", "triggered_by"]),
				filters: JSON.stringify(status ? { status } : {}),
				order_by: "creation desc",
				limit_start: page * size,
				limit_page_length: size + 1,
			});
			if (id !== request) return;
			const plans = rows.slice(0, size);
			list.html(`<div class="md-table-wrap"><table class="md-table">
				<thead><tr><th>Mã kế hoạch</th><th>Kỳ dự báo</th><th>Người lập</th><th>Trạng thái</th><th class="text-right">Tổng tiền</th></tr></thead>
				<tbody>${plans.map((p) => `<tr class="${selected === p.name ? "bg-[#FAF7F2]" : ""}">
					<td><button type="button" data-plan-open="${esc(p.name)}" class="font-bold underline underline-offset-4 text-[#1B2A4A]">${esc(p.name)}</button></td>
					<td class="whitespace-nowrap">${esc(date(p.forecast_from))} – ${esc(date(p.forecast_to))}</td>
					<td>${esc(p.triggered_by || "—")}</td>
					<td><span class="md-badge md-badge-${tones[p.status] || "neutral"}">${esc(p.status)}</span></td>
					<td class="text-right font-bold whitespace-nowrap">${number(p.total_amount)} đ</td>
				</tr>`).join("") || '<tr><td colspan="5" class="text-center">Không có kế hoạch phù hợp.</td></tr>'}</tbody>
			</table></div>
			${page || rows.length > size ? `<div class="mt-3 flex items-center justify-end gap-3">
				<button class="md-btn md-btn-sm md-btn-secondary" data-page="-1" ${page ? "" : "disabled"}>Trước</button>
				Trang ${page + 1}<button class="md-btn md-btn-sm md-btn-secondary" data-page="1" ${rows.length > size ? "" : "disabled"}>Sau</button></div>` : ""}`);
			if (plans.some((p) => p.status === "Đang chạy")) {
				timer = setTimeout(() => { if (root.is(":visible")) refresh(true); }, 5000);
			}
		} catch {
			if (id === request) list.text("Không tải được kế hoạch. Nhấn Làm mới để thử lại.");
		}
	}

	root.on("plans:refresh", () => refresh(false, true));
	$("#plans-refresh").on("click", () => refresh());
	$("#plans-status").on("change", () => { page = 0; refresh(); });
	list.on("click", "[data-page]", function () { page += Number(this.dataset.page); refresh(); });
	list.on("click", "[data-plan-open]", function () { showPlan(this.dataset.planOpen); });
	detail.on("click", "#plans-close", () => { selected = ""; currentPlan = null; detail.empty(); });
	detail.on("click", "[data-plan-receive]", function () {
		window.whOpenReceiptOrder?.(this.dataset.planReceive);
	});
	detail.on("input", ".plan-qty-inp", recomputeDetailTotal);

	detail.on("click", "#plan-save-qty", async function () {
		const planName = this.dataset.plan;
		try {
			await call(
				"omni_retail.omni_retail.doctype.purchase_plan.purchase_plan.save_plan_items",
				{ plan_name: planName, items_json: JSON.stringify(collectEditedQty()) },
				{ freeze: true, freeze_message: "Đang lưu số lượng duyệt mua…" }
			);
			frappe.show_alert({ message: "Đã lưu số lượng duyệt mua (tự làm tròn theo MOQ)", indicator: "green" });
			await refresh(false, true);
			await showPlan(planName);
		} catch (e) {
			frappe.msgprint({ title: "Không lưu được", indicator: "red", message: (e && e.message) || "Lỗi khi lưu số lượng." });
		}
	});

	detail.on("click", "#plan-approve", function () {
		const planName = this.dataset.plan;
		const edits = collectEditedQty();
		frappe.confirm("Duyệt kế hoạch và tạo Purchase Order nháp cho từng nhà cung cấp?", async () => {
			try {
				const res = await call(
					"omni_retail.boss_hub.boss_approve_purchase_plan",
					{ plan_name: planName, items_json: JSON.stringify(edits) },
					{ freeze: true, freeze_message: "Đang tạo đơn mua hàng…" }
				);
				const created = (res && res.created_orders) || [];
				frappe.show_alert({ message: `Đã duyệt kế hoạch và tạo ${created.length} đơn mua hàng nháp`, indicator: "green" });
				await refresh(false, true);
				await showPlan(planName);
			} catch (e) {
				frappe.msgprint({ title: "Lỗi duyệt kế hoạch", indicator: "red", message: (e && e.message) || "Không thể duyệt kế hoạch." });
			}
		});
	});

	detail.on("click", "#plan-reject", function () {
		const planName = this.dataset.plan;
		frappe.confirm("Từ chối kế hoạch nhập hàng này?", async () => {
			try {
				await call("omni_retail.boss_hub.boss_reject_purchase_plan", { plan_name: planName }, { freeze: true });
				frappe.show_alert({ message: "Đã từ chối kế hoạch", indicator: "orange" });
				await refresh(false, true);
				await showPlan(planName);
			} catch (e) {
				frappe.msgprint({ title: "Lỗi", indicator: "red", message: (e && e.message) || "Không thể từ chối kế hoạch." });
			}
		});
	});

	detail.on("click", "#plan-send-suppliers", function () {
		const planName = this.dataset.plan;
		frappe.confirm("Xác nhận các đơn mua hàng và gửi email cho nhà cung cấp?", async () => {
			try {
				const res = await call(
					"omni_retail.omni_retail.doctype.purchase_plan.purchase_plan.send_plan_to_suppliers",
					{ plan_name: planName },
					{ freeze: true, freeze_message: "Đang xác nhận PO & gửi email NCC…" }
				);
				const sent = (res && res.sent) || [];
				const noEmail = (res && res.no_email) || [];
				const msg = `Đã gửi ${sent.length} đơn mua hàng` + (noEmail.length ? `. Thiếu email NCC: ${noEmail.join(", ")}` : ".");
				frappe.show_alert({ message: msg, indicator: noEmail.length ? "orange" : "green" });
				await refresh(false, true);
				await showPlan(planName);
			} catch (e) {
				frappe.msgprint({ title: "Lỗi gửi NCC", indicator: "red", message: (e && e.message) || "Không thể gửi đơn cho nhà cung cấp." });
			}
		});
	});

	detail.on("click", "#plan-calc-mape", async function () {
		const planName = this.dataset.plan;
		try {
			const res = await call(
				"omni_retail.forecasting.mape.calculate_plan_mape",
				{ plan_name: planName },
				{ freeze: true, freeze_message: "Đang đối chiếu số bán thực tế…" }
			);
			const msg = (res && res.mape_improvement_text) || `MAPE nền: ${pct(res && res.baseline_mape)} · AI: ${pct(res && res.ai_mape)}`;
			frappe.show_alert({ message: msg, indicator: "green" });
			await showPlan(planName);
		} catch (e) {
			frappe.msgprint({ title: "Lỗi tính MAPE", indicator: "red", message: (e && e.message) || "Không thể tính MAPE." });
		}
	});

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

	if (!boss && !inWarehouseHub) {
		function syncHash() {
			const open = location.hash === "#replenishment";
			root.toggleClass("hidden", !open);
			if (open) refresh();
		}
		window.addEventListener("hashchange", syncHash);
		syncHash();
	}
});
