/* Màn hình Kho & Chuỗi cung ứng (/warehouse-hub) */
frappe.ready(function () {
	const esc = (v) => frappe.utils.escape_html(v == null ? "" : String(v));
	const num = (v) => new Intl.NumberFormat("vi-VN").format(Math.round(Number(v) || 0));
	const money = (v) => `${num(v)} đ`;

	const state = {
		activeStep: "overview",
		badges: {},
		// Step 1: Đề xuất nhập hàng
		suggestions: [],
		s1Search: "",
		// Step 2: Nhập kho & Lô
		orders: [],
		suppliers: [],
		quickItems: [],
		recentReceipts: [],
		centralBatches: [],
		s2Search: "",
		s2Group: "",
		s2OnlyFilled: false,
		s2Quantities: {},
		s2HistoryTab: "receipts",
		s2BatchSearch: "",
		lastReceiptInfo: null,
		// Step 3: Điều chuyển & Yêu cầu chi nhánh
		matrix: { stores: [], rows: [] },
		materialRequests: [],
		transferPlans: [],
		recentTransfers: [],
		s3Search: "",
		s3OnlyShort: false,
		s3Page: 1,
		s3PageSize: 15,
		s3AllocEdits: {},
		// Step 4: Kiểm kê & Hàng hoàn
		returnsPending: [],
		returnsRecent: [],
		auditWarehouses: [],
		auditWarehouse: "",
		auditSearch: "",
		auditRows: [],
		recentAudits: [],
	};

	function showErr(err) {
		const msg = (err && err.message) || "Không thể hoàn tất thao tác. Vui lòng thử lại.";
		frappe.msgprint({ title: "Thông báo", indicator: "red", message: esc(msg) });
	}

	function setBadge(id, count) {
		const $el = $(id);
		const n = Number(count || 0);
		if (n > 0) $el.text(n).removeClass("hidden");
		else $el.text("").addClass("hidden");
	}

	function renderStepBadges() {
		const b = state.badges || {};
		setBadge("#badge-step-1", state.suggestions.length || b.pending_plans_count);
		setBadge("#badge-step-2", b.pending_po_count);
		setBadge("#badge-step-3", b.pending_mr_count);
		setBadge("#badge-step-4", b.pending_returns_count);
	}

	function switchStep(step) {
		const valid = ["overview", "step-1", "step-2", "step-3", "step-4"];
		const next = valid.includes(step) ? step : "overview";
		state.activeStep = next;
		$("#panel-overview, #panel-step-1, #panel-step-2, #panel-step-3, #panel-step-4").addClass("hidden");
		$(`#panel-${next}`).removeClass("hidden");

		$(".wh-step-btn").each(function () {
			$(this).toggleClass("is-active", $(this).data("wh-step") === next);
		});
		$("[data-portal-nav]").removeClass("is-active");
		$(`[data-portal-nav="${next}"]`).addClass("is-active");

		if (window.location.hash !== `#${next}`) {
			history.replaceState(null, "", `#${next}`);
		}

		if (next === "step-1") {
			$("#purchase-plans").removeClass("hidden").trigger("plans:refresh");
		} else if (next === "step-4" && !state.auditWarehouses.length) {
			loadStep4().catch(showErr);
		}
	}

	function jumpToStep(step, opts = {}) {
		if (step === "step-1" && opts.search != null) {
			state.s1Search = opts.search;
			$("#s1-search").val(opts.search);
			renderStep1();
		} else if (step === "step-4") {
			if (opts.warehouse != null) state.auditWarehouse = opts.warehouse;
			if (opts.search != null) {
				state.auditSearch = opts.search;
				$("#s4-audit-search").val(opts.search);
			}
			loadStep4().catch(showErr);
		}
		switchStep(step);
	}

	window.whSwitchStep = switchStep;
	window.whJumpToStep = jumpToStep;

	// -------------------------------------------------------------------------
	// LOADERS
	// -------------------------------------------------------------------------
	async function loadOverviewBadges() {
		const r = await frappe.call({ method: "omni_retail.warehouse_hub.get_warehouse_overview" });
		state.badges = (r.message && r.message.badges) || {};
		renderStepBadges();
	}

	async function loadStep1() {
		const r = await frappe.call({ method: "omni_retail.warehouse_hub.get_reorder_suggestions" });
		const res = r.message || {};
		state.suggestions = (res.suggestions || []).map((s) => ({ ...s, qty: s.suggested_qty }));
		renderStep1();
		renderStepBadges();
	}

	async function loadStep2() {
		const r = await frappe.call({ method: "omni_retail.warehouse_hub.get_receivable_orders" });
		const res = r.message || {};
		state.orders = res.orders || [];
		state.suppliers = res.suppliers || [];
		state.quickItems = res.quick_items || [];
		state.recentReceipts = res.recent_receipts || [];
		state.centralBatches = res.central_batches || [];

		const prevPo = $("#rcpt-po-select").val() || "";
		$("#rcpt-po-select").html(
			'<option value="">-- Nhập ngoài PO theo nhà cung cấp --</option>' +
			state.orders.map((po) => `<option value="${esc(po.name)}">${esc(po.name)} — ${esc(po.supplier_name)} (Hẹn ${esc(po.schedule_date)})</option>`).join("")
		);
		if (prevPo && state.orders.some((o) => o.name === prevPo)) $("#rcpt-po-select").val(prevPo);

		$("#rcpt-supplier-select").html(
			state.suppliers.map((s) => `<option value="${esc(s.name)}">${esc(s.supplier_name || s.name)}</option>`).join("")
		);
		const groups = [...new Set(state.quickItems.map((i) => i.item_group).filter(Boolean))].sort();
		$("#s2-group-filter").html(
			'<option value="">Tất cả nhóm hàng</option>' +
			groups.map((g) => `<option value="${esc(g)}">${esc(g)}</option>`).join("")
		).val(state.s2Group);

		renderStep2Table();
		renderStep2History();
	}

	async function loadStep3() {
		const r = await frappe.call({ method: "omni_retail.warehouse_hub.get_store_allocation_matrix" });
		const res = r.message || { stores: [], rows: [] };
		state.matrix = { stores: res.stores || [], rows: res.rows || [] };
		state.materialRequests = res.material_requests || [];
		state.transferPlans = res.transfer_plans || [];
		state.recentTransfers = res.recent_transfers || [];
		state.s3AllocEdits = {};
		(state.matrix.rows || []).forEach((row) => {
			(state.matrix.stores || []).forEach((st) => {
				const sug = (row.per_store && row.per_store[st.store_name] && row.per_store[st.store_name].suggested_qty) || 0;
				if (sug > 0) state.s3AllocEdits[`${row.item_code}::${st.store_name}`] = sug;
			});
		});
		renderStep3();
	}

	async function loadStep4() {
		const [retRes, auditRes] = await Promise.all([
			frappe.call({ method: "omni_retail.warehouse_hub.get_warehouse_returns" }),
			frappe.call({
				method: "omni_retail.warehouse_hub.get_stock_audit_items",
				args: { warehouse: state.auditWarehouse || undefined, search: state.auditSearch || "" },
			}),
		]);
		const rr = retRes.message || {};
		state.returnsPending = rr.pending || [];
		state.returnsRecent = rr.recent || [];

		const ar = auditRes.message || {};
		state.auditWarehouses = ar.warehouses || [];
		state.auditWarehouse = ar.selected_warehouse || state.auditWarehouse || "";
		state.auditRows = ar.rows || [];
		state.recentAudits = ar.recent_audits || [];

		renderStep4();
		renderStepBadges();
	}

	// -------------------------------------------------------------------------
	// STEP 1: KẾ HOẠCH NHẬP HÀNG & DỰ BÁO AI
	// -------------------------------------------------------------------------
	function renderStep1() {
		const q = (state.s1Search || "").trim().toLowerCase();
		const filtered = state.suggestions.filter((s) =>
			!q ||
			s.item_code.toLowerCase().includes(q) ||
			(s.item_name || "").toLowerCase().includes(q) ||
			(s.supplier || "").toLowerCase().includes(q)
		);
		const chosen = state.suggestions.filter((s) => Number(s.qty) > 0);
		const totalQty = chosen.reduce((acc, s) => acc + Number(s.qty || 0), 0);
		const totalAmt = chosen.reduce((acc, s) => acc + Number(s.qty || 0) * Number(s.rate || 0), 0);

		$("#s1-summary-bar").html(
			`Đã chọn <b>${chosen.length}</b>/${state.suggestions.length} SKU · Tổng <b class="cs-num">${num(totalQty)}</b> SP · Dự kiến <b class="cs-num text-[#1B2A4A]">${money(totalAmt)}</b>`
		);

		const $list = $("#step1-list");
		if (!state.suggestions.length) {
			$list.html('<div class="py-8 text-center text-[#2E7D5B] font-bold">Hiện tất cả sản phẩm đều còn đủ hàng, chưa cần đề xuất nhập bổ sung.</div>');
			return;
		}
		if (!filtered.length) {
			$list.html('<div class="py-6 text-center text-[#5A657C]">Không tìm thấy sản phẩm khớp bộ lọc.</div>');
			return;
		}
		$list.html(
			filtered
				.map((s) => {
					const idx = state.suggestions.indexOf(s);
					return `<div class="p-3.5 rounded-xl border border-[#E5DDD2] bg-white flex flex-wrap items-center justify-between gap-3">
						<div class="flex items-center gap-3 min-w-[240px] flex-1">
							<img src="${esc(s.image)}" alt="" class="w-14 h-14 rounded-xl object-cover border border-[#E5DDD2] shrink-0">
							<div class="min-w-0">
								<div class="text-sm sm:text-base font-extrabold text-[#1B2A4A] truncate">${esc(s.item_name)}</div>
								<div class="text-xs sm:text-sm text-[#5A657C]">Mã: <b>${esc(s.item_code)}</b> · NCC: <b>${esc(s.supplier)}</b></div>
								<div class="text-xs sm:text-sm text-[#C86446] font-semibold mt-0.5">${esc(s.reason)}</div>
							</div>
						</div>
						<div class="flex items-center gap-3">
							<div class="text-right">
								<div class="text-xs text-[#5A657C]">Tồn: <b class="text-[#1B2A4A] cs-num">${s.current_stock}</b> · Đang về: <b class="cs-num">${s.on_order}</b></div>
								<div class="text-xs text-[#5A657C]">Đơn giá: <b class="cs-num">${money(s.rate)}</b></div>
							</div>
							<div class="flex items-center gap-1.5">
								<button type="button" class="s1-dec w-10 h-10 rounded-xl border border-[#D4C8B8] bg-[#FAF7F2] font-extrabold text-lg" data-idx="${idx}" aria-label="Giảm">&minus;</button>
								<input type="number" min="0" step="${s.moq_step}" value="${s.qty}"
									class="s1-qty w-20 min-h-[40px] text-center text-base font-extrabold border border-[#D4C8B8] rounded-xl cs-num" data-idx="${idx}">
								<button type="button" class="s1-inc w-10 h-10 rounded-xl border border-[#D4C8B8] bg-[#FAF7F2] font-extrabold text-lg" data-idx="${idx}" aria-label="Tăng">+</button>
							</div>
						</div>
					</div>`;
				})
				.join("")
		);
	}

	// -------------------------------------------------------------------------
	// STEP 2: NHẬP KHO & QUẢN LÝ LÔ HÀNG
	// -------------------------------------------------------------------------
	function renderStep2Table() {
		const poName = $("#rcpt-po-select").val();
		const po = state.orders.find((o) => o.name === poName);

		if (po) {
			$("#rcpt-supplier-wrap").addClass("opacity-50 pointer-events-none");
			$("#s2-manual-filters").addClass("hidden");
			const rows = po.items.map((it) => ({
				item_code: it.item_code,
				item_name: it.item_name,
				expected: it.pending_qty,
				qty: state.s2Quantities[it.item_code] !== undefined ? state.s2Quantities[it.item_code] : it.pending_qty,
				rate: it.rate,
			}));
			renderStep2RowsHtml(rows, true);
			return;
		}

		$("#rcpt-supplier-wrap").removeClass("opacity-50 pointer-events-none");
		$("#s2-manual-filters").removeClass("hidden");

		const q = (state.s2Search || "").trim().toLowerCase();
		const grp = state.s2Group || "";
		const onlyFilled = state.s2OnlyFilled;

		const rows = state.quickItems
			.map((it) => ({
				item_code: it.item_code,
				item_name: it.item_name,
				item_group: it.item_group || "",
				expected: null,
				qty: Number(state.s2Quantities[it.item_code] || 0),
				rate: it.rate,
			}))
			.filter((r) => {
				if (onlyFilled && r.qty <= 0) return false;
				if (grp && r.item_group !== grp) return false;
				if (q && !r.item_code.toLowerCase().includes(q) && !(r.item_name || "").toLowerCase().includes(q)) return false;
				return true;
			});

		renderStep2RowsHtml(rows, false);
	}

	function renderStep2RowsHtml(rows, isPo) {
		const activeCount = rows.filter((r) => Number(r.qty) > 0).length;
		const totalQty = rows.reduce((s, r) => s + Number(r.qty || 0), 0);
		const totalAmt = rows.reduce((s, r) => s + Number(r.qty || 0) * Number(r.rate || 0), 0);
		$("#s2-summary-bar").html(
			isPo
				? `Đơn hàng có <b>${rows.length}</b> dòng chờ nhận · Thực nhận: <b class="cs-num">${num(totalQty)}</b> SP · Giá trị: <b class="cs-num">${money(totalAmt)}</b>`
				: `Hiển thị <b>${rows.length}</b>/${state.quickItems.length} SKU · Đang nhập: <b>${activeCount}</b> dòng (<b class="cs-num">${num(totalQty)}</b> SP · <b class="cs-num">${money(totalAmt)}</b>)`
		);

		if (state.lastReceiptInfo) {
			const inf = state.lastReceiptInfo;
			$("#s2-last-receipt-banner").removeClass("hidden").html(`
				<div class="flex flex-wrap items-center justify-between gap-2">
					<div>
						<div class="font-extrabold text-[#2E7D5B]">Đã ghi nhận phiếu nhập ${esc(inf.name)} (${num(inf.total_qty)} SP)</div>
						<div class="text-xs text-[#1B2A4A] mt-1 flex flex-wrap gap-1.5">
							${(inf.batches || []).map((b) => `<span class="px-2 py-0.5 rounded bg-white border border-[#B7DFC8] font-bold">${esc(b.item_code)}: ${esc(b.batch_no || "Không dùng lô")} (+${num(b.qty)})</span>`).join("")}
						</div>
					</div>
					<button type="button" id="s2-close-banner" class="cs-btn cs-btn-sm cs-btn-outline">Đóng</button>
				</div>
			`);
		} else {
			$("#s2-last-receipt-banner").addClass("hidden").empty();
		}

		if (!rows.length) {
			$("#step2-items-wrap").html('<div class="py-6 text-center text-[#5A657C]">Không có SKU nào khớp bộ lọc hiện tại.</div>');
			return;
		}

		$("#step2-items-wrap").html(`
			<div class="md-table-wrap max-h-[460px]"><table class="md-table text-sm sm:text-base">
				<thead>
					<tr>
						<th>Sản phẩm (Size / Màu)</th>
						${isPo ? '<th class="text-center">SL chờ nhận</th>' : '<th>Nhóm hàng</th>'}
						<th class="text-right">Đơn giá nhập</th>
						<th class="text-right">SL thực nhận</th>
					</tr>
				</thead>
				<tbody>
					${rows
						.map(
							(r) => `<tr class="${Number(r.qty) > 0 ? "bg-[#F4FAF6]" : ""}">
								<td class="font-bold text-[#1B2A4A]">${esc(r.item_name)}<div class="text-xs font-normal text-[#5A657C]">${esc(r.item_code)}</div></td>
								${isPo ? `<td class="text-center font-semibold md-num">${r.expected}</td>` : `<td class="text-xs text-[#5A657C]">${esc(r.item_group || "—")}</td>`}
								<td class="text-right md-num whitespace-nowrap">${money(r.rate)}</td>
								<td class="text-right">
									<input type="number" min="0" step="1" value="${r.qty}"
										class="rcpt-qty-input md-input w-24 text-right font-extrabold md-num"
										data-code="${esc(r.item_code)}" data-rate="${r.rate}">
								</td>
							</tr>`
						)
						.join("")}
				</tbody>
			</table></div>
		`);
	}

	function renderStep2History() {
		$(".s2-hist-tab").each(function () {
			const active = $(this).data("tab") === state.s2HistoryTab;
			$(this).toggleClass("cs-btn-primary", active).toggleClass("cs-btn-outline", !active);
		});

		if (state.s2HistoryTab === "batches") {
			$("#s2-batch-search-wrap").removeClass("hidden");
			const q = (state.s2BatchSearch || "").trim().toLowerCase();
			const batches = state.centralBatches.filter((b) =>
				!q || b.batch_no.toLowerCase().includes(q) || b.item_code.toLowerCase().includes(q) || (b.item_name || "").toLowerCase().includes(q)
			);
			$("#step2-history-body").html(
				!batches.length
					? '<div class="py-6 text-center text-[#5A657C]">Chưa có lô hàng tồn tại kho tổng khớp từ khóa.</div>'
					: `<div class="md-table-wrap max-h-[360px]"><table class="md-table text-sm">
						<thead><tr><th>Mã lô (Batch)</th><th>Sản phẩm</th><th>Ngày nhập (FIFO)</th><th class="text-right">Tồn khả dụng</th></tr></thead>
						<tbody>${batches.slice(0, 100).map((b) => `<tr>
							<td class="font-bold text-[#1B2A4A]">${esc(b.batch_no)}</td>
							<td><b>${esc(b.item_name)}</b><div class="text-xs text-[#5A657C]">${esc(b.item_code)}</div></td>
							<td class="whitespace-nowrap">${esc(b.received_on || "—")}</td>
							<td class="text-right font-extrabold text-[#2E7D5B] md-num">${num(b.qty)}</td>
						</tr>`).join("")}</tbody>
					</table></div>`
			);
			return;
		}

		$("#s2-batch-search-wrap").addClass("hidden");
		$("#step2-history-body").html(
			!state.recentReceipts.length
				? '<div class="text-[#5A657C]">Chưa có phiếu nhập kho nào.</div>'
				: `<div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3">${state.recentReceipts
						.map(
							(rc) => `<div class="p-3.5 rounded-xl border border-[#E5DDD2] bg-[#FAF7F2]">
								<div class="flex items-center justify-between gap-2">
									<span class="font-bold text-[#1B2A4A] truncate">${esc(rc.supplier_name)}</span>
									<span class="px-2 py-0.5 rounded-full text-xs font-bold shrink-0 ${rc.docstatus === 1 ? "bg-[#EBF5F0] text-[#2E7D5B]" : "bg-[#FDF6E9] text-[#9A6418]"}">${esc(rc.status)}</span>
								</div>
								<div class="text-xs text-[#5A657C] mt-1">${esc(rc.name)} · ${esc(rc.posting_date)} · SL: <b class="cs-num">${rc.total_qty}</b></div>
								<div class="text-base font-extrabold text-[#1B2A4A] cs-num mt-1">${money(rc.grand_total)}</div>
							</div>`
						)
						.join("")}</div>`
		);
	}

	// -------------------------------------------------------------------------
	// STEP 3: YÊU CẦU CHI NHÁNH & MA TRẬN PHÂN BỔ
	// -------------------------------------------------------------------------
	function renderStep3() {
		// 1. Yêu cầu bổ sung từ chi nhánh (Material Request)
		const mrs = state.materialRequests || [];
		if (!mrs.length) {
			$("#s3-mr-wrap").html('<div class="text-sm text-[#2E7D5B] font-semibold">Không có yêu cầu bổ sung hàng nào từ các chi nhánh đang chờ xuất.</div>');
		} else {
			$("#s3-mr-wrap").html(`
				<div class="grid grid-cols-1 lg:grid-cols-2 gap-3">
					${mrs.map((mr) => `
						<div class="p-4 rounded-xl border border-[#E8CFA0] bg-[#FFFBF2] space-y-2.5">
							<div class="flex flex-wrap items-center justify-between gap-2">
								<div>
									<div class="font-extrabold text-[#1B2A4A]">${esc(mr.store_label)} · <span class="text-xs font-semibold text-[#5A657C]">${esc(mr.name)}</span></div>
									<div class="text-xs text-[#5A657C]">${esc(mr.reason)} · Hạn giao: <b>${esc(mr.schedule_date)}</b></div>
								</div>
								<button type="button" class="s3-fulfill-mr cs-btn cs-btn-sm ${mr.can_fulfill ? "cs-btn-success" : "cs-btn-outline"}" data-mr="${esc(mr.name)}">
									Xuất chuyển (${num(mr.total_pending_qty)} SP)
								</button>
							</div>
							<div class="text-xs space-y-1 border-t border-[#E5DDD2] pt-2">
								${mr.items.map((it) => `
									<div class="flex justify-between gap-2">
										<span class="truncate"><b>${esc(it.item_code)}</b> — ${esc(it.item_name)}</span>
										<span class="shrink-0 cs-num ${it.central_avail < it.pending_qty ? "text-[#C24141] font-bold" : "text-[#1B2A4A]"}">
											Yêu cầu <b>${num(it.pending_qty)}</b> / Kho tổng còn ${num(it.central_avail)}
										</span>
									</div>
								`).join("")}
							</div>
						</div>
					`).join("")}
				</div>
			`);
		}

		// 2. Ma trận phân bổ Kho tổng -> 3 Chi nhánh (tìm kiếm + phân trang, giữ nguyên edits)
		const stores = state.matrix.stores || [];
		const q = (state.s3Search || "").trim().toLowerCase();
		const filtered = (state.matrix.rows || []).filter((r) => {
			if (state.s3OnlyShort && Number(r.urgency || 0) <= 0) return false;
			if (q && !r.item_code.toLowerCase().includes(q) && !(r.item_name || "").toLowerCase().includes(q)) return false;
			return true;
		});
		const totalPages = Math.max(1, Math.ceil(filtered.length / state.s3PageSize));
		state.s3Page = Math.min(Math.max(1, state.s3Page), totalPages);
		const slice = filtered.slice((state.s3Page - 1) * state.s3PageSize, state.s3Page * state.s3PageSize);

		const totalTransferQty = Object.values(state.s3AllocEdits).reduce((s, v) => s + Number(v || 0), 0);
		$("#s3-summary-bar").html(
			`Hiển thị <b>${slice.length}</b>/${filtered.length} SKU có tồn tại Kho tổng · Tổng dự kiến xuất chuyển: <b class="cs-num text-[#1B2A4A]">${num(totalTransferQty)}</b> SP`
		);

		if (!state.matrix.rows.length) {
			$("#step3-matrix-wrap").html('<div class="py-8 text-center text-[#5A657C]">Kho tổng hiện chưa có hàng để chia về chi nhánh.</div>');
		} else if (!slice.length) {
			$("#step3-matrix-wrap").html('<div class="py-6 text-center text-[#5A657C]">Không có sản phẩm nào khớp bộ lọc.</div>');
		} else {
			$("#step3-matrix-wrap").html(`
				<div class="md-table-wrap"><table class="md-table text-sm sm:text-base">
					<thead>
						<tr>
							<th>Sản phẩm &amp; Lý do ưu tiên</th>
							<th class="text-center">Tồn kho tổng</th>
							${stores.map((st) => `<th class="text-center">${esc(st.short_name)}${st.distance_km != null ? `<div class="text-[11px] font-normal normal-case">${st.distance_km} km</div>` : ""}</th>`).join("")}
						</tr>
					</thead>
					<tbody>
						${slice.map((r) => {
							const cols = stores.map((st) => {
								const cell = (r.per_store && r.per_store[st.store_name]) || { current_qty: 0, suggested_qty: 0 };
								const key = `${r.item_code}::${st.store_name}`;
								const val = state.s3AllocEdits[key] !== undefined ? state.s3AllocEdits[key] : cell.suggested_qty;
								const lowCls = cell.current_qty <= 5 ? "text-[#C24141]" : "text-[#5A657C]";
								return `<td class="px-2 text-center">
									<div class="text-xs font-semibold ${lowCls} mb-1">Còn: ${cell.current_qty}</div>
									<input type="number" min="0" max="${r.central_qty}" step="1" value="${val}"
										class="s3-alloc-input md-input w-20 text-center font-extrabold md-num"
										data-code="${esc(r.item_code)}" data-store="${esc(st.store_name)}">
								</td>`;
							}).join("");
							return `<tr>
								<td>
									<div class="font-bold text-[#1B2A4A]">${esc(r.item_name)}</div>
									<div class="text-xs text-[#5A657C]">${esc(r.item_code)}</div>
									<div class="text-xs font-semibold text-[#C86446] mt-0.5">${esc(r.reason)}</div>
								</td>
								<td class="text-center font-extrabold text-[#1B2A4A] md-num">${r.central_qty}</td>
								${cols}
							</tr>`;
						}).join("")}
					</tbody>
				</table></div>
				<div class="flex items-center justify-between pt-3 text-sm">
					<span class="text-[#5A657C]">Trang <b>${state.s3Page}</b> / <b>${totalPages}</b></span>
					<div class="flex gap-2">
						<button type="button" class="s3-page cs-btn cs-btn-sm cs-btn-outline" data-p="${state.s3Page - 1}" ${state.s3Page <= 1 ? "disabled" : ""}>← Trước</button>
						<button type="button" class="s3-page cs-btn cs-btn-sm cs-btn-outline" data-p="${state.s3Page + 1}" ${state.s3Page >= totalPages ? "disabled" : ""}>Sau →</button>
					</div>
				</div>
			`);
		}

		// 3. Lịch sử Transfer Plan & Stock Entry
		const histCards = [
			...state.transferPlans.map(
				(tp) => `<div class="p-3.5 rounded-xl border border-[#E5DDD2] bg-[#FAF7F2]">
					<div class="flex items-center justify-between gap-2">
						<span class="font-bold text-[#1B2A4A]">${esc(tp.name)}</span>
						<span class="px-2 py-0.5 rounded-full text-xs font-bold ${tp.docstatus === 1 ? "bg-[#EBF5F0] text-[#2E7D5B]" : "bg-[#E5DDD2] text-[#5A657C]"}">${esc(tp.status)}</span>
					</div>
					<div class="text-xs text-[#5A657C] mt-1">${esc(tp.posting_date)} · ${tp.item_count} dòng · Tổng <b class="cs-num">${tp.total_qty}</b> SP${tp.stock_entry ? ` · ${esc(tp.stock_entry)}` : ""}</div>
				</div>`
			),
			...state.recentTransfers.slice(0, 6).map(
				(se) => `<div class="p-3.5 rounded-xl border border-[#E5DDD2] bg-white">
					<div class="font-bold text-[#1B2A4A]">${esc(se.name)} (${esc(se.posting_date)})</div>
					<div class="text-xs text-[#5A657C] mt-1 truncate">${esc(se.remarks || "Điều chuyển từ kho tổng")}</div>
				</div>`
			),
		];
		$("#step3-transfer-history").html(
			histCards.length ? histCards.join("") : '<div class="text-[#5A657C]">Chưa có kế hoạch chia hàng nào.</div>'
		);
	}

	// -------------------------------------------------------------------------
	// STEP 4: KIỂM KÊ & NHẬN HÀNG HOÀN
	// -------------------------------------------------------------------------
	function renderStep4() {
		// 1. Hàng hoàn chờ nhận về kho tổng
		const pending = state.returnsPending || [];
		if (!pending.length) {
			$("#s4-returns-pending").html('<div class="py-5 text-center text-[#2E7D5B] font-semibold">Hiện không có kiện hàng hoàn nào đang chờ Kho tổng xác nhận nhận hàng.</div>');
		} else {
			$("#s4-returns-pending").html(`
				<div class="grid grid-cols-1 lg:grid-cols-2 gap-3">
					${pending.map((rr) => `
						<div class="p-4 rounded-xl border border-[#E8CFA0] bg-[#FFFBF2] space-y-2.5">
							<div class="flex flex-wrap items-start justify-between gap-2">
								<div>
									<div class="font-extrabold text-[#1B2A4A]">${esc(rr.sales_order)} · <span class="text-xs font-semibold text-[#5A657C]">${esc(rr.name)}</span></div>
									<div class="text-xs text-[#5A657C] mt-0.5">Khách: <b>${esc(rr.customer_name)}</b>${rr.shipper_name ? ` · Shipper bàn giao: <b>${esc(rr.shipper_name)}</b> (${esc(rr.shipper_picked_on)})` : ""}</div>
								</div>
								<button type="button" class="s4-confirm-return cs-btn cs-btn-sm cs-btn-success" data-rr="${esc(rr.name)}">
									Xác nhận đã nhận hàng hoàn
								</button>
							</div>
							<div class="text-xs text-[#5A657C]">Lý do: ${esc(rr.reason)}</div>
							<div class="text-xs space-y-1 border-t border-[#E5DDD2] pt-2">
								${rr.items.map((it) => `<div class="flex justify-between"><span><b>${esc(it.item_code)}</b> — ${esc(it.item_name)}</span><span class="font-bold cs-num">SL trả: ${num(it.qty)}</span></div>`).join("")}
							</div>
						</div>
					`).join("")}
				</div>
			`);
		}

		const recent = state.returnsRecent || [];
		$("#s4-returns-recent").html(
			!recent.length
				? '<div class="text-sm text-[#5A657C]">Chưa có lịch sử nhận hàng hoàn gần đây.</div>'
				: `<div class="grid grid-cols-1 md:grid-cols-3 gap-3">${recent.slice(0, 6).map((rr) => `
					<div class="p-3 rounded-xl border border-[#E5DDD2] bg-[#FAF7F2] text-sm">
						<div class="flex justify-between font-bold"><span>${esc(rr.sales_order)}</span><span class="text-xs px-2 py-0.5 rounded-full bg-[#EBF5F0] text-[#2E7D5B]">${esc(rr.status)}</span></div>
						<div class="text-xs text-[#5A657C] mt-1">Nhận lúc ${esc(rr.received_on || "—")} · ${esc(rr.received_by || "")}</div>
					</div>`).join("")}</div>`
		);

		// 2. Kiểm kê & Điều chỉnh tồn kho
		$("#s4-audit-wh").html(
			state.auditWarehouses.map((w) => `<option value="${esc(w.value)}">${esc(w.label)}</option>`).join("")
		).val(state.auditWarehouse);

		const rows = state.auditRows || [];
		$("#s4-audit-table").html(
			!rows.length
				? '<div class="py-6 text-center text-[#5A657C]">Không có sản phẩm nào khớp từ khóa.</div>'
				: `<div class="md-table-wrap max-h-[420px]"><table class="md-table text-sm">
					<thead>
						<tr>
							<th>Sản phẩm</th>
							<th class="text-right">Tồn hệ thống</th>
							<th>Lô hàng (nếu có)</th>
							<th class="text-right">SL thực đếm</th>
							<th>Lý do</th>
							<th class="text-right">Thao tác</th>
						</tr>
					</thead>
					<tbody>
						${rows.slice(0, 60).map((r) => `
							<tr>
								<td class="font-bold text-[#1B2A4A]">${esc(r.item_name)}<div class="text-xs font-normal text-[#5A657C]">${esc(r.item_code)}</div></td>
								<td class="text-right font-extrabold md-num">${num(r.actual_qty)}${r.reserved_qty > 0 ? `<div class="text-[11px] font-normal text-[#9A6418]">Giữ chỗ: ${num(r.reserved_qty)}</div>` : ""}</td>
								<td>
									${r.has_batch_no && r.batches.length
										? `<select class="s4-audit-batch md-select text-xs max-w-[200px]" data-code="${esc(r.item_code)}">
											<option value="">Tự động theo lô FIFO</option>
											${r.batches.map((b) => `<option value="${esc(b.batch_no)}">${esc(b.batch_no)} (còn ${num(b.qty)})</option>`).join("")}
										</select>`
										: `<span class="text-xs text-[#5A657C]">${r.has_batch_no ? "Tự tạo lô mới" : "Không theo lô"}</span>`}
								</td>
								<td class="text-right">
									<input type="number" min="0" step="1" value="${r.actual_qty}"
										class="s4-audit-qty md-input w-24 text-right font-extrabold md-num" data-code="${esc(r.item_code)}">
								</td>
								<td>
									<input type="text" placeholder="Kiểm kê định kỳ" value=""
										class="s4-audit-reason md-input w-40 text-xs" data-code="${esc(r.item_code)}">
								</td>
								<td class="text-right">
									<button type="button" class="s4-audit-save cs-btn cs-btn-sm cs-btn-outline" data-code="${esc(r.item_code)}">Cập nhật</button>
								</td>
							</tr>
						`).join("")}
					</tbody>
				</table></div>`
		);

		$("#s4-audit-history").html(
			!state.recentAudits.length
				? '<div class="text-sm text-[#5A657C]">Chưa có phiếu điều chỉnh kiểm kê gần đây.</div>'
				: `<div class="grid grid-cols-1 md:grid-cols-3 gap-3">${state.recentAudits.map((a) => `
					<div class="p-3 rounded-xl border border-[#E5DDD2] bg-[#FAF7F2] text-sm">
						<div class="flex justify-between font-bold">
							<span>${esc(a.warehouse)}</span>
							<span class="cs-num ${a.variance_qty < 0 ? "text-[#C24141]" : "text-[#2E7D5B]"}">${a.variance_qty >= 0 ? "+" : ""}${num(a.variance_qty)} SP</span>
						</div>
						<div class="text-xs text-[#5A657C] mt-1">${esc(a.item_codes)} · ${esc(a.posting_date)}</div>
						<div class="text-xs text-[#5A657C] truncate">${esc(a.remarks)}</div>
					</div>`).join("")}</div>`
		);
	}

	async function loadAll() {
		await Promise.all([loadOverviewBadges(), loadStep1(), loadStep2(), loadStep3(), loadStep4()]);
		if (window.whReloadDashboard) window.whReloadDashboard();
		if (state.activeStep === "step-1") $("#purchase-plans").trigger("plans:refresh");
	}

	// -------------------------------------------------------------------------
	// EVENTS
	// -------------------------------------------------------------------------
	$(".wh-step-btn").on("click", function () {
		switchStep($(this).data("wh-step"));
	});
	$("[data-portal-nav]").on("click", function (e) {
		const k = $(this).data("portal-nav");
		if (["overview", "step-1", "step-2", "step-3", "step-4"].includes(k)) {
			e.preventDefault();
			switchStep(k);
		}
	});
	$("#wh-refresh-btn").on("click", () => loadAll().catch(showErr));

	// Step 1 events
	$("#s1-search").on("input", function () {
		state.s1Search = $(this).val() || "";
		renderStep1();
	});
	$("#s1-select-all").on("click", function () {
		state.suggestions.forEach((s) => { s.qty = s.suggested_qty; });
		renderStep1();
	});
	$("#s1-clear-all").on("click", function () {
		state.suggestions.forEach((s) => { s.qty = 0; });
		renderStep1();
	});
	$("#step1-list").on("click", ".s1-inc", function () {
		const item = state.suggestions[Number($(this).data("idx"))];
		if (!item) return;
		item.qty += item.moq_step || 5;
		renderStep1();
	});
	$("#step1-list").on("click", ".s1-dec", function () {
		const item = state.suggestions[Number($(this).data("idx"))];
		if (!item) return;
		item.qty = Math.max(0, item.qty - (item.moq_step || 5));
		renderStep1();
	});
	$("#step1-list").on("change", ".s1-qty", function () {
		const item = state.suggestions[Number($(this).data("idx"))];
		if (item) {
			item.qty = Math.max(0, Number($(this).val() || 0));
			renderStep1();
		}
	});
	$("#btn-submit-proposal").on("click", function () {
		const chosen = state.suggestions.filter((s) => s.qty > 0).map((s) => ({ item_code: s.item_code, qty: s.qty }));
		if (!chosen.length) return frappe.msgprint("Vui lòng chọn ít nhất 1 sản phẩm có số lượng lớn hơn 0.");
		frappe.confirm(`Gửi đề xuất nhập <b>${chosen.length}</b> SKU để Quản lý phê duyệt?`, () => {
			frappe.call({
				method: "omni_retail.warehouse_hub.submit_purchase_proposal",
				args: { items: JSON.stringify(chosen) },
				freeze: true,
				freeze_message: "Đang tạo phiếu đề xuất nhập hàng...",
			}).then((r) => {
				const res = r.message || {};
				frappe.show_alert({ message: `Đã tạo kế hoạch ${res.name} (${res.title}).`, indicator: "green" });
				loadAll();
			}).catch(showErr);
		});
	});

	// Step 2 events
	$("#rcpt-po-select").on("change", function () {
		state.s2Quantities = {};
		renderStep2Table();
	});
	$("#s2-search").on("input", function () {
		state.s2Search = $(this).val() || "";
		renderStep2Table();
	});
	$("#s2-group-filter").on("change", function () {
		state.s2Group = $(this).val() || "";
		renderStep2Table();
	});
	$("#s2-only-filled").on("change", function () {
		state.s2OnlyFilled = $(this).is(":checked");
		renderStep2Table();
	});
	$("#step2-items-wrap").on("input change", ".rcpt-qty-input", function () {
		const code = $(this).data("code");
		state.s2Quantities[code] = Math.max(0, Number($(this).val() || 0));
	});
	$("#s2-last-receipt-banner").on("click", "#s2-close-banner", function () {
		state.lastReceiptInfo = null;
		renderStep2Table();
	});
	$(".s2-hist-tab").on("click", function () {
		state.s2HistoryTab = $(this).data("tab") || "receipts";
		renderStep2History();
	});
	$("#s2-batch-search").on("input", function () {
		state.s2BatchSearch = $(this).val() || "";
		renderStep2History();
	});
	$("#btn-confirm-receipt").on("click", function () {
		const poName = $("#rcpt-po-select").val() || null;
		const supplier = $("#rcpt-supplier-select").val() || null;
		const supplierLot = ($("#rcpt-supplier-lot").val() || "").trim();
		const po = state.orders.find((o) => o.name === poName);
		const items = [];
		if (po) {
			po.items.forEach((it) => {
				const qty = state.s2Quantities[it.item_code] !== undefined ? Number(state.s2Quantities[it.item_code]) : Number(it.pending_qty);
				if (qty > 0) items.push({ item_code: it.item_code, qty, rate: Number(it.rate || 0) });
			});
		} else {
			Object.entries(state.s2Quantities).forEach(([code, qty]) => {
				if (Number(qty) > 0) {
					const meta = state.quickItems.find((i) => i.item_code === code);
					items.push({ item_code: code, qty: Number(qty), rate: Number((meta && meta.rate) || 0) });
				}
			});
		}
		if (!items.length) return frappe.msgprint("Vui lòng nhập số lượng thực nhận cho ít nhất 1 SKU.");
		frappe.confirm(`Ghi nhận nhập kho <b>${items.length}</b> dòng hàng vào kho tổng?`, () => {
			frappe.call({
				method: "omni_retail.warehouse_hub.confirm_warehouse_receipt",
				args: { purchase_order: poName, supplier, supplier_lot: supplierLot, items: JSON.stringify(items) },
				freeze: true,
				freeze_message: "Đang ghi nhận phiếu nhập và tạo lô hàng...",
			}).then((r) => {
				const res = r.message || {};
				state.lastReceiptInfo = res;
				state.s2Quantities = {};
				$("#rcpt-supplier-lot").val("");
				frappe.show_alert({ message: `Đã ghi nhận nhập kho ${res.name} (${res.total_qty} SP).`, indicator: "green" });
				loadAll();
			}).catch(showErr);
		});
	});

	// Step 3 events
	$("#s3-search").on("input", function () {
		state.s3Search = $(this).val() || "";
		state.s3Page = 1;
		renderStep3();
	});
	$("#s3-only-short").on("change", function () {
		state.s3OnlyShort = $(this).is(":checked");
		state.s3Page = 1;
		renderStep3();
	});
	$("#step3-matrix-wrap").on("input change", ".s3-alloc-input", function () {
		const code = $(this).data("code");
		const store = $(this).data("store");
		const qty = Math.max(0, Number($(this).val() || 0));
		state.s3AllocEdits[`${code}::${store}`] = qty;
	});
	$("#step3-matrix-wrap").on("click", ".s3-page", function () {
		const p = Number($(this).data("p") || 1);
		if (p >= 1) {
			state.s3Page = p;
			renderStep3();
		}
	});
	$("#s3-mr-wrap").on("click", ".s3-fulfill-mr", function () {
		const mr = $(this).data("mr");
		frappe.confirm(`Xuất chuyển kho ngay theo yêu cầu <b>${esc(mr)}</b>?`, () => {
			frappe.call({
				method: "omni_retail.warehouse_hub.fulfill_material_request",
				args: { mr_name: mr },
				freeze: true,
				freeze_message: "Đang xuất chuyển theo lô FIFO...",
			}).then((r) => {
				const res = r.message || {};
				frappe.show_alert({ message: `Đã xuất chuyển ${res.total_qty} SP (${res.name}) cho ${mr}.`, indicator: "green" });
				loadAll();
			}).catch(showErr);
		});
	});
	$("#btn-create-transfer-plan").on("click", function () {
		frappe.confirm("Tạo bản nháp Kế hoạch chia hàng (Transfer Plan) tự động theo nhu cầu AI, tốc độ bán & khoảng cách GPS?", () => {
			frappe.call({
				method: "omni_retail.omni_retail.doctype.transfer_plan.transfer_plan.create_transfer_plan",
				freeze: true,
				freeze_message: "Đang lập kế hoạch chia hàng...",
			}).then((r) => {
				frappe.show_alert({ message: `Đã tạo kế hoạch chia hàng ${r.message} (đồng bộ lên Quản lý).`, indicator: "green" });
				loadAll();
			}).catch(showErr);
		});
	});
	$("#btn-execute-transfer").on("click", function () {
		const allocations = [];
		Object.entries(state.s3AllocEdits).forEach(([key, qty]) => {
			if (Number(qty) > 0) {
				const sep = key.indexOf("::");
				allocations.push({
					item_code: key.slice(0, sep),
					store_name: key.slice(sep + 2),
					qty: Number(qty),
				});
			}
		});
		if (!allocations.length) return frappe.msgprint("Vui lòng nhập số lượng điều chuyển cho ít nhất 1 chi nhánh.");
		frappe.confirm(`Ghi sổ Transfer Plan & xuất chuyển kho cho <b>${allocations.length}</b> dòng phân bổ?`, () => {
			frappe.call({
				method: "omni_retail.warehouse_hub.execute_store_transfer",
				args: { allocations: JSON.stringify(allocations) },
				freeze: true,
				freeze_message: "Đang phân bổ lô FIFO & ghi sổ điều chuyển...",
			}).then((r) => {
				const res = r.message || {};
				frappe.show_alert({
					message: `Đã xuất chuyển ${res.total_qty} SP (${res.transfer_plan || res.name}).`,
					indicator: "green",
				});
				loadAll();
			}).catch(showErr);
		});
	});

	// Step 4 events
	$("#s4-returns-pending").on("click", ".s4-confirm-return", function () {
		const rrName = $(this).data("rr");
		frappe.prompt(
			[{ fieldname: "note", label: "Ghi chú kiểm tra hàng hoàn", fieldtype: "Data", default: "Kho tổng đã kiểm tra & nhập lại tồn" }],
			(vals) => {
				frappe.call({
					method: "omni_retail.omni_retail.doctype.return_request.return_request.confirm_goods_received",
					args: { name: rrName, note: vals.note },
					freeze: true,
					freeze_message: "Đang nhập lại kho & tạo Credit Note...",
				}).then(() => {
					frappe.show_alert({ message: `Đã nhận hàng hoàn ${rrName} và chuyển chờ hoàn tiền.`, indicator: "green" });
					loadAll();
				}).catch(showErr);
			},
			`Xác nhận nhận hàng hoàn ${rrName}`
		);
	});
	$("#s4-audit-wh").on("change", function () {
		state.auditWarehouse = $(this).val() || "";
		loadStep4().catch(showErr);
	});
	$("#s4-audit-filter-btn").on("click", function () {
		state.auditSearch = $("#s4-audit-search").val() || "";
		loadStep4().catch(showErr);
	});
	$("#s4-audit-search").on("keydown", function (e) {
		if (e.key === "Enter") {
			e.preventDefault();
			state.auditSearch = $(this).val() || "";
			loadStep4().catch(showErr);
		}
	});
	$("#s4-audit-table").on("click", ".s4-audit-save", function () {
		const code = $(this).data("code");
		const $tr = $(this).closest("tr");
		const countedQty = Number($tr.find(".s4-audit-qty").val() || 0);
		const batchNo = $tr.find(".s4-audit-batch").val() || "";
		const reason = ($tr.find(".s4-audit-reason").val() || "").trim() || "Kiểm kê định kỳ";
		frappe.call({
			method: "omni_retail.warehouse_hub.warehouse_quick_stock_audit",
			args: {
				warehouse: state.auditWarehouse,
				item_code: code,
				counted_qty: countedQty,
				batch_no: batchNo || undefined,
				reason,
			},
			freeze: true,
			freeze_message: "Đang cập nhật tồn kho kiểm kê...",
		}).then((r) => {
			const res = r.message || {};
			frappe.show_alert({
				message: res.changed ? `Đã điều chỉnh ${code}: ${res.previous_qty} → ${res.actual_qty} (${res.stock_entry})` : res.message,
				indicator: res.changed ? "green" : "blue",
			});
			loadAll();
		}).catch(showErr);
	});

	const hashStep = (window.location.hash || "").replace("#", "");
	switchStep(["overview", "step-1", "step-2", "step-3", "step-4"].includes(hashStep) ? hashStep : "overview");
	loadAll().catch(showErr);
});
