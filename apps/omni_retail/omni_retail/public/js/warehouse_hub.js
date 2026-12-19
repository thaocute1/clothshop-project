/* Màn hình Kho & Chuỗi cung ứng (/warehouse-hub) */
frappe.ready(function () {
	const esc = (v) => frappe.utils.escape_html(v == null ? "" : String(v));
	const num = (v) => new Intl.NumberFormat("vi-VN").format(Math.round(Number(v) || 0));
	const money = (v) => `${num(v)} đ`;
	const whIcon = (name, size = 16) => {
		const paths = {
			box: '<path d="m12 3 9 5-9 5-9-5 9-5Z"/><path d="M3 8v8l9 5 9-5V8M12 13v8"/>',
			clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
			check: '<path d="m5 12 4 4L19 6"/>',
			store: '<path d="m3 10 2-6h14l2 6"/><path d="M5 10v10h14V10M3 10a3 3 0 0 0 6 0 3 3 0 0 0 6 0 3 3 0 0 0 6 0M9 20v-6h6v6"/>',
			package: '<path d="m12 3 9 5-9 5-9-5 9-5Z"/><path d="M3 8v8l9 5 9-5V8M12 13v8"/>',
			truck: '<path d="M3 6h11v12H3zM14 10h4l3 3v5h-7z"/><circle cx="7.5" cy="18" r="1.5"/><circle cx="17.5" cy="18" r="1.5"/>',
			calendar: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M16 3v4M8 3v4M3 10h18"/>',
			inbox: '<path d="M4 4h16l2 12h-6l-2 3h-4l-2-3H2L4 4Z"/><path d="M2 16h6l2 3h4l2-3h6"/>',
			arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>',
		};
		return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths[name] || paths.box}</svg>`;
	};
	const whKpi = (label, value, icon, tone = "") => `<div class="wh-ops-kpi"><span class="wh-ops-kpi-icon ${tone ? `is-${tone}` : ""}">${whIcon(icon, 18)}</span><span class="min-w-0"><span class="wh-ops-kpi-label block">${esc(label)}</span><span class="wh-ops-kpi-value block">${num(value)}</span></span></div>`;
	const whStatusTone = (status) => {
		const value = String(status || "").toLowerCase();
		if (value.includes("hoàn tất") || value.includes("đã hoàn tiền")) return "success";
		if (value.includes("đã nhận") || value.includes("chờ hoàn tiền")) return "info";
		if (value.includes("vận chuyển") || value.includes("shipper")) return "info";
		if (value.includes("chờ")) return "warning";
		return "neutral";
	};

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
		s2Mode: "po",
		s2RequestedOrder: null,
		s2OrderNotice: "",
		s2Loading: true,
		s2LoadError: false,
		s2Quantities: Object.create(null),
		s2PoQuantities: Object.create(null),
		s2Rates: Object.create(null),
		s2Page: 1,
		s2HistoryPage: 1,
		s2Submitting: false,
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
		auditPage: 1,
		recentAudits: [],
		// Step 5: Hóa đơn mua hàng (Purchase Invoice)
		s5Data: null,
		s5StatusFilter: "all",
		s5Supplier: "",
		s5Search: "",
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
		setBadge("#badge-step-2", b.pending_po_count);
		setBadge("#badge-step-3", b.pending_mr_count);
		setBadge("#badge-step-4", b.pending_returns_count);
		const s5Sum = state.s5Data && state.s5Data.summary;
		const s5Badge = s5Sum ? (Number(s5Sum.unbilled_pr_count || 0) + Number(s5Sum.unpaid_count || 0)) : b.pending_invoices_count;
		setBadge("#badge-step-5", s5Badge);
	}

	function switchStep(step) {
		const valid = ["overview", "step-1", "step-2", "nhap-theo-lo", "step-3", "step-4", "step-5"];
		const destination = valid.includes(step) ? step : "overview";
		const manual = destination === "nhap-theo-lo";
		const next = manual ? "step-2" : destination;
		const inReceiving = next === "step-1" || next === "step-2";
		state.activeStep = next;
		if (next === "step-2") switchReceiptMode(manual ? "manual" : "po");
		$("#panel-overview, #panel-step-1, #panel-step-2, #panel-step-3, #panel-step-4, #panel-step-5").addClass("hidden");
		$(`#panel-${next}`).removeClass("hidden");
		$("#receipt-flow-nav").toggleClass("hidden", !inReceiving);
		$("#receipt-flow-nav .s2-modes button").each(function () {
			$(this).attr("aria-pressed", $(this).data("wh-step") === destination);
		});
		$("#receipt-open-order").attr("aria-pressed", destination === "step-2")
			.toggleClass("cs-btn-primary", destination === "step-2")
			.toggleClass("cs-btn-outline", destination !== "step-2");

		const activeNav = inReceiving ? "step-1" : next;
		$(".md-stepper .wh-step-btn").each(function () {
			$(this).toggleClass("is-active", $(this).data("wh-step") === activeNav);
		});
		$("[data-portal-nav]").removeClass("is-active");
		$(`[data-portal-nav="${activeNav}"]`).addClass("is-active");

		if (window.location.hash !== `#${destination}`) {
			history.replaceState(null, "", `#${destination}`);
		}

		if (next === "step-1") {
			$("#purchase-plans").removeClass("hidden").trigger("plans:refresh");
		} else if (next === "step-4" && !state.auditWarehouses.length) {
			loadStep4().catch(showErr);
		} else if (next === "step-5" && !state.s5Data) {
			loadStep5().catch(showErr);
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
	window.whOpenReceiptOrder = order => {
		state.s2RequestedOrder = order;
		switchStep("step-2");
		loadStep2().catch(showErr);
	};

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

	let receiptLoadNumber = 0;
	async function loadStep2(historyOnly = false) {
		historyOnly = historyOnly && Boolean(state.s2Warehouse) && !state.s2Loading && !state.s2LoadError;
		const loadNumber = ++receiptLoadNumber;
		if (!historyOnly) {
			state.s2Loading = true;
			state.s2LoadError = false;
			renderStep2Table();
		}
		const args = state.s2HistoryTab === "receipts" ? {
			receipt_search: state.s2BatchSearch,
			receipt_start: (state.s2HistoryPage - 1) * 20,
		} : {};
		let res;
		try {
			const r = await frappe.call({ method: "omni_retail.warehouse_hub.get_receivable_orders", args });
			if (loadNumber !== receiptLoadNumber) return;
			res = r.message || {};
			if (!Array.isArray(res.central_batches)) throw new Error("API Nhập kho & Lô chưa đồng bộ với giao diện.");
		} catch {
			if (loadNumber !== receiptLoadNumber) return;
			$("#step2-history-body").text("Không tải được lịch sử. Vui lòng làm mới dữ liệu.");
			if (!historyOnly) {
				state.s2Loading = false;
				state.s2LoadError = true;
				renderStep2Table();
			}
			return;
		}
		state.recentReceipts = res.recent_receipts || [];
		state.centralBatches = res.central_batches;
		state.s2MoreReceipts = res.has_more_receipts;
		if (historyOnly) return renderStep2History();
		state.s2Warehouse = res.warehouse;
		state.s2Currency = res.currency;
		$("#s2-warehouse").text(res.warehouse).toggleClass("hidden", !res.warehouse);
		state.orders = res.orders || [];
		state.suppliers = res.suppliers || [];
		state.quickItems = res.quick_items || [];

		const prevPo = $("#rcpt-po-select").val() || "";
		const prevSupplier = $("#rcpt-supplier-select").val() || "";
		$("#rcpt-po-select").html(
			'<option value="">Chọn đơn đặt hàng</option>' +
			state.orders.map((po) => `<option value="${esc(po.name)}">${esc(po.name)} · ${esc(po.supplier_name)}</option>`).join("")
		);
		if (prevPo && state.orders.some((o) => o.name === prevPo)) $("#rcpt-po-select").val(prevPo);
		else if (prevPo) {
			state.s2PoQuantities = Object.create(null);
			$("#rcpt-po-lot").val("").closest("details").prop("open", false);
		}
		if (state.s2RequestedOrder) {
			const order = state.s2RequestedOrder;
			state.s2RequestedOrder = null;
			const available = state.orders.some(po => po.name === order);
			const selected = available ? order : "";
			if ($("#rcpt-po-select").val() !== selected) $("#rcpt-po-select").val(selected).trigger("change");
			state.s2OrderNotice = available ? "" : `Đơn ${order} chưa được xác nhận, đã nhận đủ hoặc không nhận tại kho này.`;
		}

		$("#rcpt-supplier-select").html(
			'<option value="">Chọn nhà cung cấp</option>' +
			state.suppliers.map((s) => `<option value="${esc(s.name)}">${esc(s.supplier_name || s.name)}</option>`).join("")
		).val(prevSupplier);
		const groups = [...new Set(state.quickItems.map((i) => i.item_group).filter(Boolean))].sort();
		$("#s2-group-filter").html(
			'<option value="">Tất cả nhóm hàng</option>' +
			groups.map((g) => `<option value="${esc(g)}">${esc(g)}</option>`).join("")
		).val(state.s2Group);

		state.s2Loading = false;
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
	const qtyText = value => new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 9 }).format(value);
	const price = (value, currency) => new Intl.NumberFormat("vi-VN", {
		style: "currency", currency: currency || state.s2Currency || "VND",
	}).format(value);
	const receiptUnit = unit => unit === "Nos" ? "cái" : unit;
	const chosenPO = () => state.s2Mode === "po"
		? state.orders.find(po => po.name === $("#rcpt-po-select").val()) : undefined;

	function receiptRows(po) {
		if (state.s2Mode === "po" && !po) return [];
		const items = po ? [...po.items, ...(po.completed_items || [])].sort((a, b) => a.idx - b.idx) : state.quickItems;
		const quantities = po ? state.s2PoQuantities : state.s2Quantities;
		return items.map(row => {
			const key = row.purchase_order_item || row.item_code;
			return { ...row, key, uom: row.uom || row.stock_uom,
				qty: po && row.pending_qty <= 0 ? 0 : (quantities[key] ?? 0),
				rate: po ? row.rate : (state.s2Rates[key] ?? row.rate) };
		});
	}

	function receiptFormError(message = "") {
		$("#s2-form-error").text(message).toggleClass("hidden", !message);
	}

	function renderReceiptSummary() {
		const po = chosenPO();
		const filled = receiptRows(po).filter(row => row.qty > 0);
		const units = new Map();
		for (const row of filled) units.set(row.uom, (units.get(row.uom) || 0) + row.qty);
		const totals = Array.from(units, ([uom, qty]) => `${qtyText(qty)} ${receiptUnit(uom)}`).join(" · ");
		const amount = filled.reduce((sum, row) => sum + row.qty * Number(row.rate), 0);
		$("#s2-total-items").text(qtyText(new Set(filled.map(row => row.item_code)).size));
		$("#s2-total-qty").text(totals || "0");
		$("#s2-total-price").text(price(amount, po?.currency));
		$("#btn-confirm-receipt").prop("disabled", state.s2Submitting || state.s2Loading || state.s2LoadError || !filled.length);
		$("#btn-confirm-receipt span").text(state.s2Submitting ? "Đang nhập hàng…" : "Nhập hàng vào kho");
	}

	function receiptPager(id, page, more) {
		$(id).html(page > 1 || more ? `<div class="flex justify-end items-center gap-3 text-sm pt-2">
			<button type="button" class="cs-btn cs-btn-sm cs-btn-outline s2-page" data-delta="-1" ${page === 1 ? "disabled" : ""}>Trước</button>
			<span>Trang ${page}</span>
			<button type="button" class="cs-btn cs-btn-sm cs-btn-outline s2-page" data-delta="1" ${more ? "" : "disabled"}>Sau</button>
		</div>` : "");
	}

	function receiptLink(name) {
		return `<button type="button" class="cs-btn cs-btn-sm cs-btn-outline s2-detail" data-name="${esc(name)}">${esc(name)}</button>`;
	}

	function renderStep2Table() {
		const ready = !state.s2Loading && !state.s2LoadError;
		const manual = state.s2Mode === "manual";
		const po = chosenPO();
		const showEntry = ready && (manual || Boolean(po));
		$("#s2-receipt-title").text(manual ? "Nhập thủ công theo lô" : "Nhận theo đơn đã có");
		$("#s2-order-notice").text(state.s2OrderNotice || "")
			.toggleClass("hidden", manual || !state.s2OrderNotice);
		$("#s2-loading").toggleClass("hidden", !state.s2Loading);
		$("#s2-load-error").toggleClass("hidden", !state.s2LoadError);
		$("#s2-receipt-fields").toggleClass("hidden", !ready);
		$("#s2-po-fields").toggleClass("hidden", manual);
		$("#s2-manual-fields").toggleClass("hidden", !manual);
		$("#s2-po-empty").toggleClass("hidden", Boolean(state.orders.length));
		$("#s2-po-select-wrap").toggleClass("hidden", !state.orders.length);
		$("#s2-po-details").toggleClass("hidden", !po);
		$("#s2-entry-area, #s2-action-bar").toggleClass("hidden", !showEntry);

		const recent = state.lastReceiptInfo;
		$("#s2-last-receipt-banner").toggleClass("hidden", !recent).html(recent ? `<div class="flex flex-wrap justify-between gap-2">
			<div><strong>${recent.docstatus === 2 ? "Phiếu đã hủy" : "Phiếu đã ghi nhận"} ${esc(recent.name)}</strong>
			<div class="text-sm">${recent.batches.map(row => `${esc(row.item_code)} · ${qtyText(row.qty)} ${esc(receiptUnit(row.uom))} · ${esc(row.batch_nos.join(", ") || "Không theo lô")}`).join("<br>")}</div></div>
			<div class="flex flex-wrap items-center gap-2">
				${receiptLink(recent.name)}
				${recent.docstatus === 1 ? `<button type="button" id="s2-go-step-5" data-pr="${esc(recent.name)}" class="cs-btn cs-btn-sm cs-btn-primary">Lập hóa đơn mua hàng</button>` : ""}
				<button type="button" id="s2-close-banner" class="cs-btn cs-btn-sm cs-btn-outline">Đóng</button></div>
		</div>` : "");
		if (!showEntry) return;

		const q = state.s2Search.trim().toLowerCase();
		const allRows = receiptRows(po);
		if (po) {
			$("#s2-po-supplier").text(po.supplier_name || po.supplier);
			$("#s2-po-date").text(po.transaction_date || "—");
			$("#s2-po-warehouse").text(state.s2Warehouse);
			const partial = po.per_received > 0 || allRows.some(row => row.received_qty > 0);
			$("#s2-po-status").text(partial ? "Đã nhận một phần" : "Chờ nhận");
		}
		const rows = manual ? allRows.filter(row =>
			(!state.s2OnlyFilled || row.qty > 0) && (!state.s2Group || row.item_group === state.s2Group)
			&& (!q || [row.item_code, row.item_name].some(value => (value || "").toLowerCase().includes(q)))
		) : allRows;
		const pageSize = 30;
		state.s2Page = Math.min(state.s2Page, Math.max(1, Math.ceil(rows.length / pageSize)));
		const start = (state.s2Page - 1) * pageSize;
		const headings = manual
			? ["Sản phẩm", "Mã hàng", "Đơn vị", "Nhóm hàng", `Đơn giá (${state.s2Currency})`, "Số lượng nhận", "Thành tiền"]
			: ["Sản phẩm", "Mã hàng", "Đơn vị", "Đã đặt", "Đã nhận", "Còn phải nhận", "Số lượng nhận"];
		const cell = (label, html, className = "") => `<td class="${className}" data-label="${esc(label)}">${html}</td>`;
		$("#step2-items-wrap").html(rows.length ? `<div class="md-table-wrap"><table class="md-table s2-entry-table text-sm">
			<thead><tr>${headings.map(heading => `<th scope="col">${esc(heading)}</th>`).join("")}</tr></thead>
			<tbody>${rows.slice(start, start + pageSize).map(row => {
				const label = esc(row.item_code + (po ? ` · dòng ${row.idx}` : ""));
				const over = po && row.qty > row.pending_qty;
				const qtyInput = `<input type="number" min="0" step="any"
					${po ? `max="${row.pending_qty}"` : ""} ${po && row.pending_qty === 0 ? "disabled" : ""}
					class="rcpt-qty-input md-input w-24" aria-invalid="${Boolean(over)}" aria-label="Số lượng nhận ${label}" value="${row.qty}">`;
				return `<tr data-line="${esc(row.key)}">
					<td><b>${esc(row.item_name)}</b></td>
					${cell("Mã hàng", `${esc(row.item_code)}${po ? `<div class="text-xs text-[#5A657C]">Dòng ${row.idx}</div>` : ""}`)}
					${cell("Đơn vị", esc(receiptUnit(row.uom)))}
					${manual
						? cell("Nhóm hàng", esc(row.item_group || "—")) +
							cell(headings[4], `<input type="number" min="0" step="any" class="rcpt-rate-input md-input w-28"
								aria-label="Đơn giá ${label}" value="${Number(row.rate) > 0 ? row.rate : ""}">`) +
							cell("Số lượng nhận", qtyInput) + cell("Thành tiền", price(row.qty * Number(row.rate)), "s2-amount")
						: cell("Đã đặt", qtyText(row.ordered_qty)) + cell("Đã nhận", qtyText(row.received_qty)) +
							cell("Còn phải nhận", qtyText(row.pending_qty), "s2-remaining") + cell("Số lượng nhận", qtyInput)}
				</tr>`;
			}).join("")}</tbody></table></div>` : '<p class="s2-notice">Không tìm thấy sản phẩm phù hợp.</p>');
		receiptPager("#s2-items-pages", state.s2Page, start + pageSize < rows.length);
		renderReceiptSummary();
	}

	function renderStep2History() {
		const batches = state.s2HistoryTab === "batches";
		const page = state.s2HistoryPage;
		$(".s2-hist-tab").each(function () {
			const active = $(this).data("tab") === state.s2HistoryTab;
			$(this).toggleClass("cs-btn-primary", active).toggleClass("cs-btn-outline", !active).attr("aria-pressed", active);
		});
		$("#s2-batch-search").attr("placeholder", batches ? "Mã lô, mã hàng hoặc số phiếu nhập" : "Số phiếu, nhà cung cấp hoặc mã lô");
		if (batches) {
			const q = state.s2BatchSearch.trim().toLowerCase();
			const rows = state.centralBatches.filter(row => [row.batch_no, row.item_code, row.item_name, row.supplier_lot, row.purchase_receipt]
				.some(value => (value || "").toLowerCase().includes(q)));
			const start = (page - 1) * 25;
			$("#step2-history-body").html(rows.length ? `<div class="md-table-wrap"><table class="md-table text-sm">
				<thead><tr><th>Mã lô trong kho</th><th>Mã hàng</th><th>Mã lô trên phiếu giao</th><th>Phiếu nhập</th><th>Ngày nhập đầu</th><th>Tồn thực tế</th></tr></thead>
				<tbody>${rows.slice(start, start + 25).map(row => `<tr><td>${esc(row.batch_no)}</td><td><b>${esc(row.item_name)}</b><br>${esc(row.item_code)}</td>
					<td>${esc(row.supplier_lot || "—")}</td><td>${row.purchase_receipt ? receiptLink(row.purchase_receipt) : "—"}</td>
					<td>${esc(row.received_on || "—")}</td><td>${qtyText(row.qty)} ${esc(receiptUnit(row.uom))}</td></tr>`).join("")}</tbody></table></div>`
				: "<p>Không có lô còn tồn khớp từ khóa.</p>");
			receiptPager("#s2-history-pages", page, start + 25 < rows.length);
			return;
		}
		$("#step2-history-body").html(state.recentReceipts.length ? `<div class="md-table-wrap"><table class="md-table text-sm">
			<thead><tr><th>Phiếu nhập</th><th>Nhà cung cấp</th><th>Ngày</th><th>Trạng thái</th><th>Mã lô trên phiếu giao</th><th>Giá trị</th></tr></thead>
			<tbody>${state.recentReceipts.map(rc => `<tr><td>${receiptLink(rc.name)}</td><td>${esc(rc.supplier_name)}</td><td>${esc(rc.posting_date)}</td>
				<td>${esc(rc.status)}</td><td>${esc(rc.omni_supplier_lot || "—")}</td><td>${price(rc.grand_total, rc.currency)}</td></tr>`).join("")}
			</tbody></table></div>` : "<p>Không có phiếu nhập khớp từ khóa.</p>");
		receiptPager("#s2-history-pages", page, state.s2MoreReceipts);
	}

	// -------------------------------------------------------------------------
	// STEP 3: YÊU CẦU CHI NHÁNH & MA TRẬN PHÂN BỔ
	// -------------------------------------------------------------------------
	function renderStep3() {
		// 1. Yêu cầu bổ sung từ chi nhánh (Material Request)
		const mrs = state.materialRequests || [];
		const mrLines = mrs.reduce((sum, mr) => sum + (mr.items || []).length, 0);
		const mrQty = mrs.reduce((sum, mr) => sum + Number(mr.total_pending_qty || 0), 0);
		const mrCards = mrs.length ? `
			<div class="wh-ops-list">
				${mrs.map((mr) => {
					const ready = Boolean(mr.can_fulfill);
					const items = mr.items || [];
					return `<article class="wh-ops-card ${ready ? "is-ready" : "is-priority"}">
						<div class="wh-ops-top">
							<div class="wh-ops-identity">
								<div class="wh-ops-title">${whIcon("store", 14)} <span>${esc(mr.store_label || mr.to_warehouse || "Chi nhánh")}</span></div>
								<div class="wh-ops-subtitle">${esc(mr.name)} · ${esc(mr.reason || "Yêu cầu bổ sung tồn kho")}</div>
							</div>
							<span class="wh-ops-badge ${ready ? "is-success" : "is-warning"}">${whIcon(ready ? "check" : "clock", 12)} ${ready ? "Sẵn sàng xuất" : "Thiếu tồn trung tâm"}</span>
						</div>
						<div class="wh-ops-meta">
							<span>${whIcon("calendar", 13)} Tạo ${esc(mr.transaction_date || "—")}</span>
							<span>${whIcon("clock", 13)} Cần trước ${esc(mr.schedule_date || "—")}</span>
							<span>${whIcon("package", 13)} ${num(items.length)} mặt hàng · ${num(mr.total_pending_qty)} sản phẩm</span>
						</div>
						<div class="wh-ops-items">
							${items.map((it) => {
								const requested = Number(it.pending_qty || 0);
								const available = Number(it.central_avail || 0);
								const ratio = requested > 0 ? Math.min(100, Math.max(0, available / requested * 100)) : 0;
								const enough = available >= requested;
								return `<div class="wh-ops-item">
									<div class="wh-ops-item-name"><b>${esc(it.item_name || it.item_code)}</b><div class="wh-ops-item-code">${esc(it.item_code)}</div></div>
									<div class="wh-ops-item-metrics"><span>YC <b class="cs-num">${num(requested)}</b></span><span>Tồn tổng <b class="cs-num ${enough ? "text-[#2E7D5B]" : "text-[#C24141]"}">${num(available)}</b></span><span class="wh-ops-stock" title="Đáp ứng ${Math.round(ratio)}% yêu cầu"><span class="${enough ? "" : "is-low"}" style="width:${ratio}%"></span></span></div>
								</div>`;
							}).join("")}
						</div>
						<div class="wh-ops-card-footer">
							<button type="button" class="s3-fulfill-mr cs-btn cs-btn-sm ${ready ? "cs-btn-success" : "cs-btn-outline"}" data-mr="${esc(mr.name)}" ${ready ? "" : "disabled title=\"Kho tổng chưa đủ tồn khả dụng\""}>
								${whIcon("arrow", 15)} ${ready ? `Xuất chuyển ${num(mr.total_pending_qty)} SP` : "Chờ bổ sung tồn"}
							</button>
						</div>
					</article>`;
				}).join("")}
			</div>` : `
			<div class="wh-ops-empty">
				<span class="wh-ops-empty-icon">${whIcon("check", 22)}</span>
				<h3>Không có yêu cầu nào cần xử lý</h3>
			</div>`;
		$("#s3-mr-wrap").html(`
			<div class="wh-ops-kpis mb-3">
				${whKpi("Yêu cầu chờ xử lý", mrs.length, "inbox", mrs.length ? "warning" : "success")}
				${whKpi("Dòng sản phẩm", mrLines, "package")}
				${whKpi("Tổng SL cần cấp", mrQty, "arrow")}
			</div>${mrCards}`);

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
							const priorityCells = stores
								.map((st) => ({ st, cell: (r.per_store && r.per_store[st.store_name]) || {} }))
								.filter(({ cell }) => Number(cell.shortage || 0) > 0)
								.sort((a, b) => Number(b.cell.priority_score || 0) - Number(a.cell.priority_score || 0));
							const priorityMeta = priorityCells.length
								? priorityCells
										.slice(0, 2)
										.map(({ st, cell }) => `${esc(st.short_name)}: thiếu ${num(cell.shortage)} · velocity ${Number(cell.velocity || 0).toFixed(2)}/ngày · điểm ${Number(cell.priority_score || 0).toFixed(3)}`)
										.join(" | ")
								: "Các cửa hàng đang đủ tồn";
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
									<div class="text-[11px] text-[#5A657C] mt-0.5">${priorityMeta}</div>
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
		// 1. Hàng hoàn chờ xác nhận tại Warehouse nhận
		const pending = state.returnsPending || [];
		const returnLines = pending.reduce((sum, rr) => sum + ((rr.items || []).length), 0);
		const returnQty = pending.reduce((sum, rr) => sum + (rr.items || []).reduce((n, it) => n + Number(it.qty || 0), 0), 0);
		const pendingCards = pending.length ? `
			<div class="wh-ops-list">
				${pending.map((rr) => {
					const failedDelivery = rr.kind === "failed_delivery";
					const items = rr.items || [];
					const handoffTime = rr.shipper_picked_on || rr.received_on || "Chưa có thời điểm bàn giao";
					const status = failedDelivery ? "Chờ kho nhận" : (rr.status || "Chờ xử lý");
					return `<article class="wh-ops-card is-priority">
						<div class="wh-ops-top">
							<div class="wh-ops-identity">
								<div class="wh-ops-title">${whIcon(failedDelivery ? "truck" : "inbox", 14)} <span>${esc(rr.sales_order)}</span></div>
								<div class="wh-ops-subtitle">${failedDelivery ? `Phiếu giao ${esc(rr.source_delivery_note || "")}` : `Mã hoàn ${esc(rr.name)}`}</div>
							</div>
							<span class="wh-ops-badge is-${whStatusTone(status)}">${whIcon(status.includes("nhận") ? "inbox" : "clock", 12)} ${esc(status)}</span>
						</div>
						<div class="wh-ops-meta">
							<span>Khách <b>${esc(rr.customer_name || "—")}</b></span>
							<span>${whIcon("truck", 13)} ${failedDelivery ? "GHN · Shipper chưa đồng bộ" : `Shipper ${esc(rr.shipper_name || "chưa phân công")}`}</span>
							<span>${whIcon("clock", 13)} ${esc(handoffTime)}</span>
							<span>${whIcon("store", 13)} Kho nhận <b>${esc(rr.return_warehouse || "Kho tổng")}</b></span>
						</div>
						<div class="wh-ops-items">
							${items.map((it) => `<div class="wh-ops-item"><div class="wh-ops-item-name"><b>${esc(it.item_name || it.item_code)}</b><div class="wh-ops-item-code">${esc(it.item_code)}</div></div><div class="wh-ops-item-metrics"><span>Số lượng hoàn <b class="cs-num">${num(it.qty)}</b></span></div></div>`).join("")}
						</div>
						<div class="wh-ops-card-footer">
							<button type="button" class="s4-confirm-return cs-btn cs-btn-sm cs-btn-success" data-kind="${esc(rr.kind || "return_request")}" data-rr="${esc(rr.name)}" data-sales-order="${esc(rr.sales_order)}" data-source-dn="${esc(rr.source_delivery_note || "")}">
								${whIcon("check", 15)} Xác nhận đã nhận
							</button>
						</div>
					</article>`;
				}).join("")}
			</div>` : `
			<div class="wh-ops-empty">
				<span class="wh-ops-empty-icon">${whIcon("inbox", 22)}</span>
				<h3>Không có kiện hàng chờ nhận</h3>
			</div>`;
		$("#s4-returns-pending").html(`
			<div class="wh-ops-kpis mb-3">
				${whKpi("Kiện chờ nhận", pending.length, "inbox", pending.length ? "warning" : "success")}
				${whKpi("Dòng sản phẩm", returnLines, "package")}
				${whKpi("Tổng SL hoàn", returnQty, "arrow")}
			</div>${pendingCards}`);

		const recent = state.returnsRecent || [];
		$("#s4-returns-recent").html(
			!recent.length
				? '<div class="wh-ops-empty"><span class="wh-ops-empty-icon">' + whIcon("clock", 20) + '</span><h3>Chưa có lịch sử nhận gần đây</h3></div>'
				: `<div class="wh-ops-recent">${recent.slice(0, 6).map((rr) => {
					const tone = whStatusTone(rr.status);
					return `<article class="wh-ops-recent-item">
						<div class="wh-ops-top"><div class="wh-ops-title">${esc(rr.sales_order)}</div><span class="wh-ops-badge is-${tone}">${tone === "success" ? whIcon("check", 12) : whIcon("clock", 12)} ${esc(rr.status)}</span></div>
						<div class="wh-ops-meta"><span>Mã hoàn ${esc(rr.name)}</span><span>${whIcon("clock", 13)} ${esc(rr.received_on || "—")}</span><span>Nhận bởi <b>${esc(rr.received_by || "—")}</b></span></div>
					</article>`;
				}).join("")}</div>`
		);

		// 2. Kiểm kê & Điều chỉnh tồn kho
		$("#s4-audit-wh").html(
			state.auditWarehouses.map((w) => `<option value="${esc(w.value)}">${esc(w.label)}</option>`).join("")
		).val(state.auditWarehouse);

		const rows = state.auditRows || [];
		const pageSize = 30;
		state.auditPage = Math.min(state.auditPage, Math.max(1, Math.ceil(rows.length / pageSize)));
		const start = (state.auditPage - 1) * pageSize;
		receiptPager("#s4-audit-pages", state.auditPage, start + pageSize < rows.length);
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
						${rows.slice(start, start + pageSize).map((r) => `
							<tr data-system-qty="${r.actual_qty}">
								<td class="font-bold text-[#1B2A4A]">${esc(r.item_name)}<div class="text-xs font-normal text-[#5A657C]">${esc(r.item_code)}</div></td>
								<td class="text-right font-extrabold md-num">${qtyText(r.actual_qty)} ${esc(r.uom)}${r.reserved_qty > 0 ? `<div class="text-[11px] font-normal text-[#9A6418]">Giữ chỗ: ${qtyText(r.reserved_qty)}</div>` : ""}</td>
								<td>
									${r.has_batch_no && r.batches.length
										? `<select class="s4-audit-batch md-select text-xs max-w-[200px]" data-code="${esc(r.item_code)}">
											<option value="" data-qty="${r.actual_qty}">Kiểm kê toàn SKU (FIFO)</option>
											${r.batches.map((b) => `<option value="${esc(b.batch_no)}" data-qty="${b.qty}">${esc(b.batch_no)} (còn ${qtyText(b.qty)})</option>`).join("")}
										</select>`
										: `<span class="text-xs text-[#5A657C]">${r.has_batch_no ? "Tự tạo lô mới" : "Không theo lô"}</span>`}
								</td>
								<td class="text-right">
									<input type="number" min="0" step="any" value="${r.actual_qty}"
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

	async function loadStep5() {
		const r = await frappe.call({
			method: "omni_retail.warehouse_hub.get_purchase_invoices_hub",
			args: {
				status_filter: state.s5StatusFilter || "all",
				supplier: state.s5Supplier || undefined,
				search: state.s5Search || "",
			},
		});
		state.s5Data = r.message || {};
		renderStep5();
		renderStepBadges();
	}

	function s5StatusBadge(inv) {
		const map = {
			paid: "bg-[#EBF5F0] text-[#216145] border-[#B4DFCA]",
			unpaid: "bg-[#FEF7E8] text-[#9A6716] border-[#F0D59E]",
			overdue: "bg-[#FDECEC] text-[#B42318] border-[#F5B8B8]",
			draft: "bg-[#F3EFE8] text-[#5A657C] border-[#D4C8B8]",
			return_cancel: "bg-[#F2F4F7] text-[#475467] border-[#D0D5DD]",
		};
		const cls = map[inv.bucket] || map.draft;
		return `<span class="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-bold border ${cls}">${esc(inv.status_vi || inv.status)}</span>`;
	}

	function renderStep5() {
		const d = state.s5Data || {};
		const s = d.summary || {};
		const unbilledPrs = d.unbilled_prs || [];
		const invoices = d.invoices || [];
		const suppliers = d.suppliers || [];

		// 1. 4 KPI cards
		$("#s5-kpi-grid").html(`
			<div class="md-kpi-card">
				<div class="md-kpi-label">Phiếu nhập chờ lập HĐ</div>
				<div class="md-kpi-value text-[#C86446]">${num(s.unbilled_pr_count)}</div>
				<div class="text-xs text-[#5A657C] mt-1 cs-num">Tạm treo: <b>${money(s.unbilled_pr_amount)}</b></div>
			</div>
			<div class="md-kpi-card">
				<div class="md-kpi-label">Công nợ chưa thanh toán</div>
				<div class="md-kpi-value text-[#C24141] cs-num">${money(s.unpaid_amount)}</div>
				<div class="text-xs text-[#5A657C] mt-1">${num(s.unpaid_count)} hóa đơn${s.overdue_count ? ` · <b class="text-[#C24141]">${num(s.overdue_count)} quá hạn</b>` : ""}</div>
			</div>
			<div class="md-kpi-card">
				<div class="md-kpi-label">Hóa đơn nháp (Draft)</div>
				<div class="md-kpi-value text-[#C98A2E]">${num(s.draft_count)}</div>
				<div class="text-xs text-[#5A657C] mt-1">Chờ kiểm tra &amp; xác nhận</div>
			</div>
			<div class="md-kpi-card">
				<div class="md-kpi-label">Đã thanh toán NCC</div>
				<div class="md-kpi-value text-[#2E7D5B] cs-num">${money(s.paid_amount)}</div>
				<div class="text-xs text-[#5A657C] mt-1">${num(s.paid_count)} hóa đơn đã tất toán</div>
			</div>
		`);

		// 2. Phiếu nhập kho (PR) chưa lập hóa đơn
		if (!unbilledPrs.length) {
			$("#s5-unbilled-prs").html('<div class="p-4 rounded-xl bg-[#EBF5F0] border border-[#B7DFC8] text-sm font-semibold text-[#216145]">Tất cả phiếu nhập kho (PR) đã được lập Hóa đơn mua hàng đầy đủ.</div>');
		} else {
			$("#s5-unbilled-prs").html(`
				<div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
					${unbilledPrs.map((pr) => `
						<div class="p-3.5 rounded-xl border border-[#E5DDD2] bg-[#FAF7F2] flex flex-col justify-between gap-2.5">
							<div>
								<div class="flex items-start justify-between gap-2">
									<div>
										<div class="font-extrabold text-[#1B2A4A] cs-num">${esc(pr.name)}</div>
										<div class="text-xs text-[#5A657C] mt-0.5">${esc(pr.supplier)} · ${esc(pr.posting_date)}</div>
									</div>
									<div class="text-right shrink-0">
										<div class="font-extrabold text-[#C86446] cs-num">${money(pr.unbilled_amount)}</div>
										<div class="text-[11px] text-[#5A657C]">${pr.items.length} SKU</div>
									</div>
								</div>
							</div>
							<div class="flex items-center justify-between gap-2 pt-2 border-t border-[#E5DDD2]">
								<span class="text-[11px] text-[#5A657C]">Đã xuất HĐ: <b>${pr.per_billed}%</b></span>
								<button type="button" class="s5-bill-pr cs-btn cs-btn-sm cs-btn-success" data-pr="${esc(pr.name)}">Lập Hóa đơn</button>
							</div>
						</div>
					`).join("")}
				</div>
			`);
		}

		// 3. Thanh lọc Pill & NCC
		const pills = [
			{ k: "all", label: "Tất cả", cnt: s.total_count || 0 },
			{ k: "unpaid", label: "Chờ thanh toán", cnt: s.unpaid_count || 0 },
			{ k: "overdue", label: "Quá hạn", cnt: s.overdue_count || 0 },
			{ k: "draft", label: "Nháp", cnt: s.draft_count || 0 },
			{ k: "paid", label: "Đã thanh toán", cnt: s.paid_count || 0 },
			{ k: "return_cancel", label: "Trả hàng / Hủy", cnt: s.return_cancel_count || 0 },
		];
		$("#s5-status-pills").html(
			pills.map((p) => {
				const act = (state.s5StatusFilter || "all") === p.k;
				return `<button type="button" data-filter="${p.k}" class="s5-filter-pill px-3 py-1.5 rounded-lg border text-xs font-bold transition-all ${act ? "bg-[#1B2A4A] text-white border-[#1B2A4A]" : "bg-white text-[#1B2A4A] border-[#D4C8B8] hover:bg-[#F3EFE8]"}">${p.label} <span class="opacity-80">(${num(p.cnt)})</span></button>`;
			}).join("")
		);

		const $supSel = $("#s5-supplier-filter");
		const curSup = state.s5Supplier || "";
		$supSel.html(`<option value="">Tất cả nhà cung cấp</option>${suppliers.map((sp) => `<option value="${esc(sp)}" ${sp === curSup ? "selected" : ""}>${esc(sp)}</option>`).join("")}`);

		// 4. Bảng danh sách Hóa đơn mua hàng
		if (!invoices.length) {
			$("#s5-invoice-table").html('<div class="py-8 text-center text-sm text-[#5A657C] rounded-xl border border-dashed border-[#D4C8B8]">Không có hóa đơn mua hàng nào khớp bộ lọc hiện tại.</div>');
			return;
		}
		$("#s5-invoice-table").html(`
			<div class="overflow-x-auto">
				<table class="w-full text-sm">
					<thead>
						<tr class="border-b border-[#E5DDD2] text-left text-xs uppercase text-[#5A657C]">
							<th class="py-2.5 pr-3">Mã Hóa đơn</th>
							<th class="py-2.5 pr-3">Nhà cung cấp</th>
							<th class="py-2.5 pr-3">Số HĐ NCC</th>
							<th class="py-2.5 pr-3">Ngày lập / Hạn TT</th>
							<th class="py-2.5 pr-3 text-right">Tổng tiền</th>
							<th class="py-2.5 pr-3 text-right">Còn nợ</th>
							<th class="py-2.5 pr-3">Trạng thái</th>
							<th class="py-2.5 text-right">Thao tác</th>
						</tr>
					</thead>
					<tbody>
						${invoices.map((inv) => {
							const actions = [];
							if (inv.docstatus === 0) {
								actions.push(`<button type="button" class="s5-submit-pi cs-btn cs-btn-sm cs-btn-success" data-pi="${esc(inv.name)}">Xác nhận</button>`);
								actions.push(`<button type="button" class="s5-cancel-pi cs-btn cs-btn-sm cs-btn-outline text-[#C24141] border-[#E7BEBE]" data-pi="${esc(inv.name)}" data-docstatus="0">Xóa</button>`);
							} else if (inv.docstatus === 1 && !inv.is_return) {
								if (inv.outstanding_amount > 0) {
									actions.push(`<button type="button" class="s5-pay-pi cs-btn cs-btn-sm cs-btn-primary" data-pi="${esc(inv.name)}" data-supplier="${esc(inv.supplier)}" data-outstanding="${inv.outstanding_amount}">Thanh toán</button>`);
								}
								actions.push(`<button type="button" class="s5-return-pi cs-btn cs-btn-sm cs-btn-outline" data-pi="${esc(inv.name)}">Trả hàng</button>`);
								if (inv.paid_amount === 0) {
									actions.push(`<button type="button" class="s5-cancel-pi cs-btn cs-btn-sm cs-btn-outline text-[#C24141] border-[#E7BEBE]" data-pi="${esc(inv.name)}" data-docstatus="1">Hủy</button>`);
								}
							}
							actions.push(`<button type="button" class="s5-view-pi cs-btn cs-btn-sm cs-btn-outline" data-pi="${esc(inv.name)}">Chi tiết</button>`);

							return `<tr class="border-b border-[#E5DDD2] hover:bg-[#FAF7F2]">
								<td class="py-2.5 pr-3">
									<button type="button" class="s5-view-pi font-extrabold text-[#1B2A4A] hover:underline cs-num text-left" data-pi="${esc(inv.name)}">${esc(inv.name)}</button>
									<div class="text-[11px] text-[#5A657C]">${inv.item_count} dòng hàng${inv.return_against ? ` · Trả cho ${esc(inv.return_against)}` : ""}</div>
								</td>
								<td class="py-2.5 pr-3 font-semibold text-[#1B2A4A]">${esc(inv.supplier)}</td>
								<td class="py-2.5 pr-3 text-xs cs-num text-[#5A657C]">${esc(inv.bill_no || "—")}</td>
								<td class="py-2.5 pr-3 text-xs cs-num">
									<div>${esc(inv.posting_date)}</div>
									<div class="text-[#5A657C]">Hạn: ${esc(inv.due_date || "—")}</div>
								</td>
								<td class="py-2.5 pr-3 text-right font-extrabold cs-num text-[#1B2A4A]">${money(inv.grand_total)}</td>
								<td class="py-2.5 pr-3 text-right font-extrabold cs-num ${inv.outstanding_amount > 0 && inv.docstatus === 1 ? "text-[#C24141]" : "text-[#2E7D5B]"}">${inv.docstatus === 2 ? "—" : money(inv.outstanding_amount)}</td>
								<td class="py-2.5 pr-3">${s5StatusBadge(inv)}</td>
								<td class="py-2.5 text-right"><div class="inline-flex flex-wrap justify-end gap-1.5">${actions.join("")}</div></td>
							</tr>`;
						}).join("")}
					</tbody>
				</table>
			</div>
		`);
	}

	function isoToday() {
		const dt = new Date();
		return `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, "0")}-${String(dt.getDate()).padStart(2, "0")}`;
	}

	function isoAddDays(isoStr, days) {
		const dt = new Date(`${isoStr || isoToday()}T00:00:00`);
		dt.setDate(dt.getDate() + Number(days || 0));
		return `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, "0")}-${String(dt.getDate()).padStart(2, "0")}`;
	}

	function closeS5Modal() {
		$("#s5-modal-backdrop").remove();
	}

	function openS5Modal({ title, bodyHtml, footerHtml = "", maxWidth = "max-w-3xl", onMount = null }) {
		closeS5Modal();
		const $overlay = $(`
			<div id="s5-modal-backdrop" class="fixed inset-0 z-[9999] bg-[#1B2A4A]/50 backdrop-blur-[2px] flex items-center justify-center p-4">
				<div class="bg-white rounded-2xl border border-[#E5DDD2] shadow-2xl w-full ${maxWidth} max-h-[90vh] flex flex-col overflow-hidden">
					<div class="px-5 py-3.5 border-b border-[#E5DDD2] bg-[#FAF7F2] flex items-center justify-between gap-3">
						<h3 class="text-base font-extrabold text-[#1B2A4A] m-0">${esc(title)}</h3>
						<button type="button" class="s5-modal-close w-8 h-8 rounded-lg border border-[#D4C8B8] bg-white text-[#5A657C] hover:text-[#1B2A4A] font-bold">✕</button>
					</div>
					<div class="p-5 overflow-y-auto flex-1 space-y-4 text-sm">${bodyHtml}</div>
					${footerHtml ? `<div class="px-5 py-3.5 border-t border-[#E5DDD2] bg-[#FAF7F2] flex flex-wrap items-center justify-end gap-2">${footerHtml}</div>` : ""}
				</div>
			</div>
		`);
		$("body").append($overlay);
		$overlay.on("click", ".s5-modal-close", closeS5Modal);
		$overlay.on("click", function (e) {
			if (e.target === this) closeS5Modal();
		});
		if (typeof onMount === "function") onMount($overlay);
		return $overlay;
	}

	function openCreateInvoiceFromPrDialog(prName) {
		const d = state.s5Data || {};
		const pr = (d.unbilled_prs || []).find((x) => x.name === prName);
		if (!pr) return frappe.msgprint("Phiếu nhập này không còn trong danh sách chờ lập hóa đơn. Kiểm tra trạng thái phiếu rồi thử lại.");
		const todayIso = d.today || isoToday();
		const dueIso = isoAddDays(todayIso, 15);
		openS5Modal({
			title: `Lập Hóa đơn mua hàng từ ${pr.name}`,
			bodyHtml: `
				<div class="p-3 rounded-xl bg-[#FAF7F2] border border-[#E5DDD2] text-sm">
					Nhà cung cấp: <b>${esc(pr.supplier)}</b> · Phiếu nhập: <b>${esc(pr.name)}</b> · Giá trị: <b class="text-[#C86446]">${money(pr.unbilled_amount)}</b>
				</div>
				<div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
					<div>
						<label class="block text-xs font-bold text-[#5A657C] mb-1">Số hóa đơn nhà cung cấp (tùy chọn)</label>
						<input type="text" id="s5m-bill-no" placeholder="VD: HD-NCC-00125" class="w-full min-h-[38px] px-3 border border-[#D4C8B8] rounded-xl bg-white">
					</div>
					<div>
						<label class="block text-xs font-bold text-[#5A657C] mb-1">Ngày trên hóa đơn NCC</label>
						<input type="date" id="s5m-bill-date" value="${esc(pr.posting_date_iso || todayIso)}" class="w-full min-h-[38px] px-3 border border-[#D4C8B8] rounded-xl bg-white">
					</div>
					<div>
						<label class="block text-xs font-bold text-[#5A657C] mb-1">Ngày ghi sổ</label>
						<input type="date" id="s5m-posting-date" value="${esc(todayIso)}" class="w-full min-h-[38px] px-3 border border-[#D4C8B8] rounded-xl bg-white">
					</div>
					<div>
						<label class="block text-xs font-bold text-[#5A657C] mb-1">Hạn thanh toán</label>
						<input type="date" id="s5m-due-date" value="${esc(dueIso)}" class="w-full min-h-[38px] px-3 border border-[#D4C8B8] rounded-xl bg-white">
					</div>
				</div>
				<label class="inline-flex items-center gap-2 text-xs font-bold text-[#1B2A4A] cursor-pointer">
					<input type="checkbox" id="s5m-submit-now" checked class="w-4 h-4">
					<span>Xác nhận (Submit) hóa đơn ngay để ghi công nợ NCC</span>
				</label>
				<div>
					<label class="block text-xs font-bold text-[#5A657C] mb-1">Ghi chú</label>
					<input type="text" id="s5m-remarks" value="Hóa đơn cho phiếu nhập ${esc(pr.name)}" class="w-full min-h-[38px] px-3 border border-[#D4C8B8] rounded-xl bg-white">
				</div>
				<div class="max-h-52 overflow-y-auto border border-[#E5DDD2] rounded-xl">
					<table class="w-full text-xs">
						<thead><tr class="bg-[#FAF7F2] border-b border-[#E5DDD2] text-left"><th class="p-2">SKU</th><th class="p-2 text-right">SL</th><th class="p-2 text-right">Đơn giá</th><th class="p-2 text-right">Thành tiền</th></tr></thead>
						<tbody>${pr.items.map((it) => `<tr class="border-b border-[#E5DDD2]"><td class="p-2"><b>${esc(it.item_code)}</b> · ${esc(it.item_name)}</td><td class="p-2 text-right">${num(it.qty)}</td><td class="p-2 text-right">${money(it.rate)}</td><td class="p-2 text-right font-bold">${money(it.amount)}</td></tr>`).join("")}</tbody>
					</table>
				</div>
			`,
			footerHtml: `
				<button type="button" class="s5-modal-close cs-btn cs-btn-sm cs-btn-outline">Đóng</button>
				<button type="button" id="s5m-pr-save" class="cs-btn cs-btn-sm cs-btn-success">Tạo Hóa đơn mua hàng</button>
			`,
			onMount($m) {
				$m.on("click", "#s5m-pr-save", function () {
					const $btn = $(this).prop("disabled", true).text("Đang tạo...");
					frappe.call({
						method: "omni_retail.warehouse_hub.create_purchase_invoice",
						args: {
							source_type: "pr",
							source_name: pr.name,
							bill_no: ($m.find("#s5m-bill-no").val() || "").trim(),
							bill_date: $m.find("#s5m-bill-date").val(),
							posting_date: $m.find("#s5m-posting-date").val(),
							due_date: $m.find("#s5m-due-date").val(),
							submit_now: $m.find("#s5m-submit-now").is(":checked") ? 1 : 0,
							remarks: ($m.find("#s5m-remarks").val() || "").trim(),
						},
						freeze: true,
					}).then((r) => {
						const res = r.message || {};
						closeS5Modal();
						frappe.show_alert({ message: `Đã tạo hóa đơn ${res.name} (${money(res.grand_total)})`, indicator: "green" });
						loadAll();
					}).catch((err) => {
						$btn.prop("disabled", false).text("Tạo Hóa đơn mua hàng");
						showErr(err);
					});
				});
			},
		});
	}

	function openNewPurchaseInvoiceDialog() {
		const d = state.s5Data || {};
		const todayIso = d.today || isoToday();
		const dueIso = isoAddDays(todayIso, 15);
		const unbilledPos = d.unbilled_pos || [];
		const suppliers = d.suppliers || [];
		const catalog = d.items_catalog || [];

		const itemOptionsHtml = catalog.map((c) => `<option value="${esc(c.item_code)}" data-rate="${Number(c.default_rate || 0)}">${esc(c.item_code)} — ${esc(c.item_name)}</option>`).join("");
		const makeRowHtml = () => {
			const firstRate = catalog.length ? Number(catalog[0].default_rate || 0) : 0;
			return `<tr class="s5m-item-row border-b border-[#E5DDD2]">
				<td class="p-1.5"><select class="s5m-row-item w-full min-h-[34px] px-2 text-xs border border-[#D4C8B8] rounded-lg bg-white">${itemOptionsHtml}</select></td>
				<td class="p-1.5 w-24"><input type="number" min="1" step="1" value="5" class="s5m-row-qty w-full min-h-[34px] px-2 text-xs text-right border border-[#D4C8B8] rounded-lg bg-white"></td>
				<td class="p-1.5 w-32"><input type="number" min="0" step="1000" value="${firstRate}" class="s5m-row-rate w-full min-h-[34px] px-2 text-xs text-right border border-[#D4C8B8] rounded-lg bg-white"></td>
				<td class="p-1.5 w-10 text-center"><button type="button" class="s5m-row-del text-[#C24141] font-bold px-1.5">✕</button></td>
			</tr>`;
		};

		openS5Modal({
			title: "Tạo Hóa đơn mua hàng mới",
			bodyHtml: `
				<div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
					<div>
						<label class="block text-xs font-bold text-[#5A657C] mb-1">Nguồn tạo hóa đơn</label>
						<select id="s5m-source-mode" class="w-full min-h-[38px] px-3 border border-[#D4C8B8] rounded-xl bg-white font-semibold">
							<option value="manual">Tạo tự do (chọn NCC &amp; sản phẩm)</option>
							${unbilledPos.length ? '<option value="po">Lập từ Đơn đặt hàng (PO)</option>' : ""}
						</select>
					</div>
					<div>
						<label class="block text-xs font-bold text-[#5A657C] mb-1">Số hóa đơn NCC (tùy chọn)</label>
						<input type="text" id="s5m-bill-no" placeholder="VD: HD-NCC-00126" class="w-full min-h-[38px] px-3 border border-[#D4C8B8] rounded-xl bg-white">
					</div>
					<div>
						<label class="block text-xs font-bold text-[#5A657C] mb-1">Ngày ghi sổ</label>
						<input type="date" id="s5m-posting-date" value="${esc(todayIso)}" class="w-full min-h-[38px] px-3 border border-[#D4C8B8] rounded-xl bg-white">
					</div>
					<div>
						<label class="block text-xs font-bold text-[#5A657C] mb-1">Hạn thanh toán</label>
						<input type="date" id="s5m-due-date" value="${esc(dueIso)}" class="w-full min-h-[38px] px-3 border border-[#D4C8B8] rounded-xl bg-white">
					</div>
				</div>

				<div id="s5m-po-section" class="hidden space-y-2">
					<label class="block text-xs font-bold text-[#5A657C]">Chọn Đơn đặt hàng (PO) chưa lập HĐ</label>
					<select id="s5m-po-select" class="w-full min-h-[38px] px-3 border border-[#D4C8B8] rounded-xl bg-white">
						${unbilledPos.map((p) => `<option value="${esc(p.name)}">${esc(p.name)} — ${esc(p.supplier)} (${money(p.grand_total)})</option>`).join("")}
					</select>
				</div>

				<div id="s5m-manual-section" class="space-y-3">
					<div class="grid grid-cols-1 sm:grid-cols-2 gap-3 items-end">
						<div>
							<label class="block text-xs font-bold text-[#5A657C] mb-1">Nhà cung cấp</label>
							<select id="s5m-supplier" class="w-full min-h-[38px] px-3 border border-[#D4C8B8] rounded-xl bg-white font-semibold">
								${suppliers.map((sp) => `<option value="${esc(sp)}">${esc(sp)}</option>`).join("")}
							</select>
						</div>
						<label class="inline-flex items-center gap-2 text-xs font-bold text-[#1B2A4A] pb-2 cursor-pointer">
							<input type="checkbox" id="s5m-update-stock" class="w-4 h-4">
							<span>Cập nhật tồn kho thẳng vào Kho trung tâm</span>
						</label>
					</div>
					<div class="border border-[#E5DDD2] rounded-xl overflow-hidden">
						<table class="w-full text-xs">
							<thead><tr class="bg-[#FAF7F2] border-b border-[#E5DDD2] text-left"><th class="p-2">Sản phẩm (SKU)</th><th class="p-2 text-right">SL</th><th class="p-2 text-right">Đơn giá (đ)</th><th class="p-2"></th></tr></thead>
							<tbody id="s5m-items-tbody">${makeRowHtml()}</tbody>
						</table>
					</div>
					<button type="button" id="s5m-add-row" class="cs-btn cs-btn-sm cs-btn-outline text-xs">+ Thêm dòng sản phẩm</button>
				</div>

				<div class="flex flex-wrap items-center justify-between gap-3 pt-2 border-t border-[#E5DDD2]">
					<label class="inline-flex items-center gap-2 text-xs font-bold text-[#1B2A4A] cursor-pointer">
						<input type="checkbox" id="s5m-submit-now" checked class="w-4 h-4">
						<span>Xác nhận (Submit) hóa đơn ngay</span>
					</label>
					<input type="text" id="s5m-remarks" placeholder="Ghi chú (tùy chọn)..." class="flex-1 min-w-[200px] min-h-[36px] px-3 text-xs border border-[#D4C8B8] rounded-xl bg-white">
				</div>
			`,
			footerHtml: `
				<button type="button" class="s5-modal-close cs-btn cs-btn-sm cs-btn-outline">Đóng</button>
				<button type="button" id="s5m-new-save" class="cs-btn cs-btn-sm cs-btn-success">Lưu Hóa đơn</button>
			`,
			onMount($m) {
				$m.on("change", "#s5m-source-mode", function () {
					const isPo = $(this).val() === "po";
					$m.find("#s5m-po-section").toggleClass("hidden", !isPo);
					$m.find("#s5m-manual-section").toggleClass("hidden", isPo);
				});
				$m.on("click", "#s5m-add-row", function () {
					$m.find("#s5m-items-tbody").append(makeRowHtml());
				});
				$m.on("click", ".s5m-row-del", function () {
					if ($m.find(".s5m-item-row").length > 1) $(this).closest("tr").remove();
				});
				$m.on("change", ".s5m-row-item", function () {
					const rate = Number($(this).find("option:selected").data("rate") || 0);
					$(this).closest("tr").find(".s5m-row-rate").val(rate);
				});
				$m.on("click", "#s5m-new-save", function () {
					const isPo = $m.find("#s5m-source-mode").val() === "po";
					const poCode = isPo ? $m.find("#s5m-po-select").val() : null;
					const rows = [];
					if (!isPo) {
						$m.find(".s5m-item-row").each(function () {
							const item_code = $(this).find(".s5m-row-item").val();
							const qty = Number($(this).find(".s5m-row-qty").val() || 0);
							const rate = Number($(this).find(".s5m-row-rate").val() || 0);
							if (item_code && qty > 0) rows.push({ item_code, qty, rate });
						});
						if (!rows.length) return frappe.msgprint("Vui lòng thêm ít nhất 1 sản phẩm có số lượng > 0.");
					}
					const $btn = $(this).prop("disabled", true).text("Đang lưu...");
					frappe.call({
						method: "omni_retail.warehouse_hub.create_purchase_invoice",
						args: {
							source_type: isPo ? "po" : "manual",
							source_name: poCode,
							supplier: $m.find("#s5m-supplier").val(),
							bill_no: ($m.find("#s5m-bill-no").val() || "").trim(),
							posting_date: $m.find("#s5m-posting-date").val(),
							due_date: $m.find("#s5m-due-date").val(),
							update_stock: $m.find("#s5m-update-stock").is(":checked") ? 1 : 0,
							submit_now: $m.find("#s5m-submit-now").is(":checked") ? 1 : 0,
							items: JSON.stringify(rows),
							remarks: ($m.find("#s5m-remarks").val() || "").trim(),
						},
						freeze: true,
					}).then((r) => {
						const res = r.message || {};
						closeS5Modal();
						frappe.show_alert({ message: `Đã tạo hóa đơn ${res.name} (${money(res.grand_total)})`, indicator: "green" });
						loadAll();
					}).catch((err) => {
						$btn.prop("disabled", false).text("Lưu Hóa đơn");
						showErr(err);
					});
				});
			},
		});
	}

	function openPayInvoiceDialog(piName, supplier, outstanding) {
		const todayIso = (state.s5Data && state.s5Data.today) || isoToday();
		openS5Modal({
			title: `Thanh toán NCC · ${piName}`,
			maxWidth: "max-w-lg",
			bodyHtml: `
				<div class="p-3 rounded-xl bg-[#FAF7F2] border border-[#E5DDD2] text-sm">
					Nhà cung cấp: <b>${esc(supplier)}</b> · Còn nợ: <b class="text-[#C24141]">${money(outstanding)}</b>
				</div>
				<div class="space-y-3">
					<div>
						<label class="block text-xs font-bold text-[#5A657C] mb-1">Số tiền thanh toán (đ)</label>
						<input type="number" id="s5m-pay-amt" min="1" max="${outstanding}" value="${outstanding}" class="w-full min-h-[40px] px-3 border border-[#D4C8B8] rounded-xl bg-white font-bold">
					</div>
					<div>
						<label class="block text-xs font-bold text-[#5A657C] mb-1">Phương thức thanh toán</label>
						<select id="s5m-pay-mop" class="w-full min-h-[40px] px-3 border border-[#D4C8B8] rounded-xl bg-white font-semibold">
							<option value="Chuyển khoản">Chuyển khoản</option>
							<option value="Tiền mặt">Tiền mặt</option>
						</select>
					</div>
					<div>
						<label class="block text-xs font-bold text-[#5A657C] mb-1">Ngày thanh toán</label>
						<input type="date" id="s5m-pay-date" value="${esc(todayIso)}" class="w-full min-h-[40px] px-3 border border-[#D4C8B8] rounded-xl bg-white">
					</div>
					<div>
						<label class="block text-xs font-bold text-[#5A657C] mb-1">Mã giao dịch / Số ủy nhiệm chi</label>
						<input type="text" id="s5m-pay-ref" value="TT-${esc(piName)}" class="w-full min-h-[40px] px-3 border border-[#D4C8B8] rounded-xl bg-white">
					</div>
				</div>
			`,
			footerHtml: `
				<button type="button" class="s5-modal-close cs-btn cs-btn-sm cs-btn-outline">Đóng</button>
				<button type="button" id="s5m-pay-save" class="cs-btn cs-btn-sm cs-btn-primary">Xác nhận thanh toán</button>
			`,
			onMount($m) {
				$m.on("click", "#s5m-pay-save", function () {
					const amt = Number($m.find("#s5m-pay-amt").val() || 0);
					if (amt <= 0) return frappe.msgprint("Số tiền thanh toán phải lớn hơn 0.");
					const $btn = $(this).prop("disabled", true).text("Đang thanh toán...");
					frappe.call({
						method: "omni_retail.warehouse_hub.pay_purchase_invoice",
						args: {
							invoice_name: piName,
							amount: amt,
							mode_of_payment: $m.find("#s5m-pay-mop").val(),
							posting_date: $m.find("#s5m-pay-date").val(),
							reference_no: ($m.find("#s5m-pay-ref").val() || "").trim(),
						},
						freeze: true,
					}).then((r) => {
						const res = r.message || {};
						closeS5Modal();
						frappe.show_alert({ message: `Đã thanh toán ${money(res.paid_amount)} (${res.payment_entry})`, indicator: "green" });
						loadAll();
					}).catch((err) => {
						$btn.prop("disabled", false).text("Xác nhận thanh toán");
						showErr(err);
					});
				});
			},
		});
	}

	function openInvoiceDetailModal(piName) {
		frappe.call({
			method: "omni_retail.warehouse_hub.get_purchase_invoice_detail",
			args: { invoice_name: piName },
			freeze: true,
		}).then((r) => {
			const d = r.message || {};
			openS5Modal({
				title: `Chi tiết Hóa đơn · ${d.name} (${d.status})`,
				bodyHtml: `
					<div class="grid grid-cols-2 sm:grid-cols-4 gap-3 p-3 rounded-xl bg-[#FAF7F2] border border-[#E5DDD2]">
						<div><div class="text-xs text-[#5A657C]">Nhà cung cấp</div><div class="font-bold text-[#1B2A4A]">${esc(d.supplier)}</div></div>
						<div><div class="text-xs text-[#5A657C]">Số HĐ NCC</div><div class="font-bold">${esc(d.bill_no || "—")}</div></div>
						<div><div class="text-xs text-[#5A657C]">Tổng tiền</div><div class="font-extrabold text-[#1B2A4A]">${money(d.grand_total)}</div></div>
						<div><div class="text-xs text-[#5A657C]">Còn nợ</div><div class="font-extrabold ${d.outstanding_amount > 0 ? "text-[#C24141]" : "text-[#2E7D5B]"}">${money(d.outstanding_amount)}</div></div>
					</div>
					<div>
						<div class="text-xs font-bold uppercase text-[#5A657C] mb-1.5">Chi tiết sản phẩm (${(d.items || []).length})</div>
						<div class="max-h-48 overflow-y-auto border border-[#E5DDD2] rounded-xl">
							<table class="w-full text-xs">
								<thead><tr class="bg-[#FAF7F2] border-b border-[#E5DDD2] text-left"><th class="p-2">SKU / Tên</th><th class="p-2">Chứng từ gốc</th><th class="p-2 text-right">SL</th><th class="p-2 text-right">Đơn giá</th><th class="p-2 text-right">Thành tiền</th></tr></thead>
								<tbody>${(d.items || []).map((it) => `<tr class="border-b border-[#E5DDD2]">
									<td class="p-2"><b>${esc(it.item_code)}</b><div class="text-[#5A657C]">${esc(it.item_name)}</div></td>
									<td class="p-2 text-[#5A657C]">${esc([it.purchase_order, it.purchase_receipt].filter(Boolean).join(" / ") || "—")}</td>
									<td class="p-2 text-right">${num(it.qty)}</td>
									<td class="p-2 text-right">${money(it.rate)}</td>
									<td class="p-2 text-right font-bold">${money(it.amount)}</td>
								</tr>`).join("")}</tbody>
							</table>
						</div>
					</div>
					<div>
						<div class="text-xs font-bold uppercase text-[#5A657C] mb-1.5">Lịch sử thanh toán NCC (${(d.payments || []).length})</div>
						${!(d.payments || []).length ? '<div class="text-xs text-[#5A657C] italic">Chưa có phiếu thanh toán nào.</div>' : `
							<div class="space-y-1.5">${d.payments.map((pm) => `<div class="flex justify-between items-center p-2 rounded-lg bg-[#EBF5F0] border border-[#B7DFC8] text-xs">
								<div><b>${esc(pm.name)}</b> · ${esc(pm.mode_of_payment)} · ${esc(pm.posting_date)} (${esc(pm.reference_no || "—")})</div>
								<b class="text-[#216145]">${money(pm.allocated_amount)}</b>
							</div>`).join("")}</div>`}
					</div>
					<div>
						<div class="text-xs font-bold uppercase text-[#5A657C] mb-1.5">Bút toán Sổ cái GL (${(d.gl_entries || []).length})</div>
						${!(d.gl_entries || []).length ? '<div class="text-xs text-[#5A657C] italic">Hóa đơn nháp chưa ghi sổ cái.</div>' : `
							<table class="w-full text-xs border border-[#E5DDD2] rounded-lg overflow-hidden">
								<thead><tr class="bg-[#FAF7F2] border-b border-[#E5DDD2] text-left"><th class="p-2">Tài khoản</th><th class="p-2 text-right">Nợ (Debit)</th><th class="p-2 text-right">Có (Credit)</th></tr></thead>
								<tbody>${d.gl_entries.map((g) => `<tr class="border-b border-[#E5DDD2]">
									<td class="p-2 font-semibold">${esc(g.account)}</td>
									<td class="p-2 text-right">${g.debit ? money(g.debit) : "—"}</td>
									<td class="p-2 text-right">${g.credit ? money(g.credit) : "—"}</td>
								</tr>`).join("")}</tbody>
							</table>`}
					</div>
				`,
				footerHtml: `
					<a href="/app/purchase-invoice/${encodeURIComponent(d.name)}" target="_blank" class="cs-btn cs-btn-sm cs-btn-outline text-xs">Mở chứng từ gốc ERPNext ↗</a>
					<button type="button" class="s5-modal-close cs-btn cs-btn-sm cs-btn-primary">Đóng</button>
				`,
			});
		}).catch(showErr);
	}

	function openReturnInvoiceDialog(piName) {
		frappe.call({
			method: "omni_retail.warehouse_hub.get_purchase_invoice_detail",
			args: { invoice_name: piName },
			freeze: true,
		}).then((r) => {
			const d = r.message || {};
			openS5Modal({
				title: `Trả hàng NCC (Debit Note) · ${piName}`,
				bodyHtml: `
					<div class="p-3 rounded-xl bg-[#FDF1EC] border border-[#EFC7B8] text-xs text-[#A84A2F]">
						Nhập số lượng trả lại cho <b>${esc(d.supplier)}</b> (để 0 nếu không trả dòng đó). Hệ thống sẽ tạo Debit Note giảm công nợ NCC.
					</div>
					<div class="max-h-60 overflow-y-auto border border-[#E5DDD2] rounded-xl">
						<table class="w-full text-xs">
							<thead><tr class="bg-[#FAF7F2] border-b border-[#E5DDD2] text-left"><th class="p-2">SKU / Tên SP</th><th class="p-2 text-right">SL đã mua</th><th class="p-2 text-right w-28">SL trả lại</th></tr></thead>
							<tbody>${(d.items || []).map((it) => `<tr class="s5m-ret-row border-b border-[#E5DDD2]">
								<td class="p-2"><b>${esc(it.item_code)}</b><div class="text-[#5A657C]">${esc(it.item_name)}</div></td>
								<td class="p-2 text-right font-bold">${num(it.qty)}</td>
								<td class="p-2 text-right"><input type="number" min="0" max="${it.qty}" step="any" value="0" data-line="${esc(it.name)}" data-code="${esc(it.item_code)}" class="s5m-ret-qty w-24 min-h-[32px] px-2 text-right border border-[#D4C8B8] rounded-lg bg-white"></td>
							</tr>`).join("")}</tbody>
						</table>
					</div>
					<div>
						<label class="block text-xs font-bold text-[#5A657C] mb-1">Lý do trả hàng NCC</label>
						<input type="text" id="s5m-ret-remarks" value="Hàng lỗi / không đạt kiểm tra chất lượng" class="w-full min-h-[38px] px-3 border border-[#D4C8B8] rounded-xl bg-white">
					</div>
				`,
				footerHtml: `
					<button type="button" class="s5-modal-close cs-btn cs-btn-sm cs-btn-outline">Đóng</button>
					<button type="button" id="s5m-ret-save" class="cs-btn cs-btn-sm cs-btn-accent">Tạo phiếu trả hàng (Debit Note)</button>
				`,
				onMount($m) {
					$m.on("click", "#s5m-ret-save", function () {
						const chosen = [];
						$m.find(".s5m-ret-qty").each(function () {
							const q = Number($(this).val() || 0);
							if (q > 0) chosen.push({ purchase_invoice_item: this.dataset.line, item_code: this.dataset.code, qty: q });
						});
						if (!chosen.length) return frappe.msgprint("Vui lòng nhập số lượng trả lớn hơn 0 cho ít nhất 1 sản phẩm.");
						const $btn = $(this).prop("disabled", true).text("Đang tạo...");
						frappe.call({
							method: "omni_retail.warehouse_hub.create_purchase_invoice_return",
							args: {
								invoice_name: piName,
								items: JSON.stringify(chosen),
								remarks: ($m.find("#s5m-ret-remarks").val() || "").trim(),
							},
							freeze: true,
						}).then((res) => {
							const out = res.message || {};
							closeS5Modal();
							frappe.show_alert({ message: `Đã tạo phiếu trả hàng NCC ${out.name} (${money(out.grand_total)})`, indicator: "green" });
							loadAll();
						}).catch((err) => {
							$btn.prop("disabled", false).text("Tạo phiếu trả hàng (Debit Note)");
							showErr(err);
						});
					});
				},
			});
		}).catch(showErr);
	}

	async function loadAll() {
		await Promise.all([loadOverviewBadges(), loadStep1(), loadStep2(), loadStep3(), loadStep4(), loadStep5()]);
		if (window.whReloadDashboard) window.whReloadDashboard();
		if (state.activeStep === "step-1") $("#purchase-plans").trigger("plans:refresh");
	}

	// -------------------------------------------------------------------------
	// EVENTS
	// -------------------------------------------------------------------------
	$(".wh-step-btn, #receipt-flow-nav [data-wh-step]").on("click", function () {
		switchStep($(this).data("wh-step"));
	});
	$("[data-portal-nav]").on("click", function (e) {
		const k = $(this).data("portal-nav");
		if (["overview", "step-1", "step-2", "step-3", "step-4", "step-5"].includes(k)) {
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
	function switchReceiptMode(mode) {
		if (state.s2Mode === mode || state.s2Submitting) return;
		state.s2Mode = mode;
		state.s2Page = 1;
		receiptFormError();
		renderStep2Table();
	}

	$("#s2-go-manual").on("click", () => {
		switchStep("nhap-theo-lo");
		$("#rcpt-supplier-select").trigger("focus");
	});
	$("#s2-retry").on("click", () => loadStep2());
	$("#rcpt-po-select").on("change", () => {
		state.s2OrderNotice = "";
		state.s2PoQuantities = Object.create(null);
		state.s2Page = 1;
		$("#rcpt-po-lot").val("").closest("details").prop("open", false);
		receiptFormError();
		renderStep2Table();
	});
	$("#rcpt-supplier-select").on("change", () => receiptFormError());
	$("#s2-fill-po").on("click", () => {
		for (const row of chosenPO()?.items || []) state.s2PoQuantities[row.purchase_order_item] = row.pending_qty;
		receiptFormError();
		renderStep2Table();
	});
	$("#s2-search, #s2-group-filter, #s2-only-filled").on("input", () => {
		state.s2Search = $("#s2-search").val() || "";
		state.s2Group = $("#s2-group-filter").val() || "";
		state.s2OnlyFilled = $("#s2-only-filled").is(":checked");
		state.s2Page = 1;
		renderStep2Table();
	});
	$("#step2-items-wrap").on("input", ".rcpt-qty-input, .rcpt-rate-input", function () {
		const input = $(this);
		const row = input.closest("[data-line]");
		const key = row.attr("data-line");
		const po = chosenPO();
		if (input.is(".rcpt-qty-input")) {
			const quantities = po ? state.s2PoQuantities : state.s2Quantities;
			quantities[key] = Number(input.val());
			input.attr("aria-invalid", !this.validity.valid);
		}
		else state.s2Rates[key] = Number($(this).val());
		if (!po) {
			const qty = Number(row.find(".rcpt-qty-input").val());
			const rate = Number(row.find(".rcpt-rate-input").val());
			row.find(".s2-amount").text(price(qty * rate));
		}
		const over = po?.items.some(item => (state.s2PoQuantities[item.purchase_order_item] || 0) > item.pending_qty);
		receiptFormError(over ? "Bạn nhập nhiều hơn số lượng còn lại trên đơn." : "");
		renderReceiptSummary();
	});
	$("#s2-last-receipt-banner").on("click", "#s2-close-banner", () => {
		state.lastReceiptInfo = null;
		renderStep2Table();
	});
	$("#s2-last-receipt-banner").on("click", "#s2-go-step-5", function () {
		const prName = $(this).data("pr");
		switchStep("step-5");
		loadStep5().then(() => {
			if (prName) openCreateInvoiceFromPrDialog(prName);
		}).catch(showErr);
	});
	let historyTimer;
	$(".s2-hist-tab").on("click", function () {
		clearTimeout(historyTimer);
		state.s2HistoryTab = $(this).data("tab");
		state.s2BatchSearch = "";
		state.s2HistoryPage = 1;
		$("#s2-batch-search").val("");
		loadStep2(true).catch(showErr);
	});
	$("#s2-batch-search").on("input", function () {
		state.s2BatchSearch = $(this).val() || "";
		state.s2HistoryPage = 1;
		clearTimeout(historyTimer);
		if (state.s2HistoryTab === "batches") renderStep2History();
		else historyTimer = setTimeout(() => loadStep2(true).catch(showErr), 300);
	});
	$("#s2-items-pages").on("click", ".s2-page", function () {
		state.s2Page += Number($(this).data("delta"));
		renderStep2Table();
	});
	$("#s2-history-pages").on("click", ".s2-page", function () {
		state.s2HistoryPage += Number($(this).data("delta"));
		if (state.s2HistoryTab === "batches") renderStep2History();
		else loadStep2(true).catch(showErr);
	});

	async function refreshReceiptViews() {
		state.s2HistoryPage = 1;
		await Promise.all([loadStep2(), loadOverviewBadges(), loadStep3(), loadStep4(), loadStep5()]);
	}

	function warehouseNoteDialog({ title, label, button, required = false, value = "", onSubmit }) {
		const dialog = new frappe.ui.Dialog({ title });
		const input = $("<textarea>", { class: "md-input w-full", required, rows: 3 }).val(value);
		$("<label>", { class: "block", text: label }).append(input).appendTo(dialog.$body);
		dialog.set_primary_action(button, () => {
			if (!input[0].reportValidity() || (required && !input.val().trim())) return;
			dialog.hide();
			onSubmit(input.val().trim());
		});
		dialog.show();
	}

	$("#panel-step-2").on("click", ".s2-detail", async function () {
		try {
			const { message: receipt } = await frappe.call({
				method: "omni_retail.warehouse_hub.get_warehouse_receipt", args: { name: $(this).attr("data-name") },
			});
			const dialog = new frappe.ui.Dialog({ title: esc(receipt.name), size: "large" });
			const remarks = (receipt.remarks || "").split(" · ").map(part => part.trim()).filter(part =>
				part && part !== "Nhập kho từ màn hình Kho & Chuỗi cung ứng"
				&& part !== `Mã lô NCC: ${receipt.supplier_lot || ""}`
			).join(" · ");
			dialog.$body.html(`<p>${esc(receipt.status)} · ${esc(receipt.supplier)} · ${esc(receipt.warehouse)}</p>
				${receipt.supplier_lot ? `<p>Mã lô của nhà cung cấp: ${esc(receipt.supplier_lot)}</p>` : ""}
				<div class="md-table-wrap"><table class="md-table"><thead><tr><th>Mã hàng</th><th>Số lượng</th><th>Đơn đặt hàng</th><th>Mã lô trong kho</th></tr></thead>
				<tbody>${receipt.batches.map(row => `<tr><td>${esc(row.item_code)}</td><td>${qtyText(row.qty)} ${esc(receiptUnit(row.uom))}
					${row.uom !== row.stock_uom ? `<br>${qtyText(row.stock_qty)} ${esc(receiptUnit(row.stock_uom))}` : ""}</td>
					<td>${esc(row.purchase_order || "—")}</td><td>${esc(row.batch_nos.join(", ") || "—")}</td></tr>`).join("")}</tbody></table></div>
				${remarks ? `<details class="s2-optional"><summary>Ghi chú trên phiếu</summary><p>${esc(remarks)}</p></details>` : ""}`);
			if (receipt.can_cancel) {
				dialog.set_secondary_action_label("Hủy phiếu");
				dialog.set_secondary_action(() => {
					dialog.hide();
					warehouseNoteDialog({
						title: "Hủy phiếu và hoàn tồn", label: "Lý do hủy", button: "Xác nhận hủy", required: true,
						onSubmit: async reason => {
						try {
							const { message } = await frappe.call({ method: "omni_retail.warehouse_hub.cancel_warehouse_receipt",
								args: { name: receipt.name, reason }, freeze: true });
							state.lastReceiptInfo = message;
							await refreshReceiptViews();
						} catch (error) { showErr(error); }
						},
					});
				});
			}
			dialog.show();
		} catch (error) { showErr(error); }
	});

	$("#btn-confirm-receipt").on("click", () => {
		if (state.s2Submitting || state.s2Loading || state.s2LoadError || !state.s2Warehouse) return;
		const po = chosenPO();
		if (state.s2Mode === "po" && !po) return;
		const supplier = po?.supplier || $("#rcpt-supplier-select").val();
		const lotInput = po ? "#rcpt-po-lot" : "#rcpt-supplier-lot";
		const supplierLot = ($(lotInput).val() || "").trim();
		const rows = receiptRows(po);
		if (!supplier) {
			receiptFormError("Vui lòng chọn nhà cung cấp.");
			$("#rcpt-supplier-select").trigger("focus");
			return;
		}
		if (rows.some(row => !Number.isFinite(row.qty) || row.qty < 0 || (po && row.qty > row.pending_qty))) {
			return receiptFormError(po
				? "Kiểm tra số lượng nhận. Số này phải từ 0 đến số lượng còn trên đơn."
				: "Số lượng nhận phải từ 0 trở lên.");
		}
		const filled = rows.filter(row => row.qty > 0);
		if (!filled.length) return receiptFormError("Hãy điền số lượng nhận cho ít nhất một mặt hàng.");
		if (!po && filled.some(row => !Number.isFinite(Number(row.rate)) || Number(row.rate) <= 0)) {
			return receiptFormError("Hãy điền giá mua lớn hơn 0 cho từng mặt hàng nhận.");
		}
		receiptFormError();
		const args = {
			purchase_order: po?.name || null, supplier, supplier_lot: supplierLot,
			items: filled.map(row => ({
				item_code: row.item_code, purchase_order_item: row.purchase_order_item,
				qty: row.qty, rate: po ? undefined : Number(row.rate),
			})),
		};
		const signature = JSON.stringify(args);
		const memoKey = `modaura.receipt.${frappe.session.user}`;
		const preview = filled.map(row => `<tr><td>${esc(row.item_name)}<br><small>${esc(row.item_code)}${po ? ` · dòng ${row.idx}` : ""}</small></td>
			<td>${qtyText(row.qty)} ${esc(receiptUnit(row.uom))}</td><td>${price(row.qty * Number(row.rate), po?.currency)}</td></tr>`).join("");
		const amount = filled.reduce((sum, row) => sum + row.qty * Number(row.rate), 0);
		const dialog = new frappe.ui.Dialog({ title: "Xác nhận nhập kho", size: "large" });
		dialog.$wrapper.one("hidden.bs.modal", () => dialog.$wrapper.remove());
		dialog.$body.html(`<p><strong>${esc(po?.name || "Nhập thủ công theo lô")}</strong> · ${esc(po?.supplier_name || $("#rcpt-supplier-select option:selected").text())}
			<br>Kho nhận ${esc(state.s2Warehouse)}${supplierLot ? ` · Mã lô của nhà cung cấp ${esc(supplierLot)}` : ""}</p>
			<div class="md-table-wrap max-h-72"><table class="md-table"><thead><tr><th scope="col">Sản phẩm</th><th scope="col">Số lượng nhận</th><th scope="col">Tiền hàng</th></tr></thead>
			<tbody>${preview}</tbody></table></div>
			<p class="mt-3"><strong>Tổng ${price(amount, po?.currency)}</strong></p>`);
		dialog.set_secondary_action_label("Quay lại");
		dialog.set_secondary_action(() => dialog.hide());
		let confirmed = false;
		const confirmButton = dialog.set_primary_action("Xác nhận nhập hàng", async () => {
			if (confirmed || state.s2Submitting) return;
			confirmed = true;
			dialog.hide();
			state.s2Submitting = true;
			renderReceiptSummary();
			try {
				const pending = JSON.parse(sessionStorage.getItem(memoKey) || "{}");
				const uuid = () => "10000000-1000-4000-8000-100000000000".replace(/[018]/g,
					n => (Number(n) ^ crypto.getRandomValues(new Uint8Array(1))[0] & (15 >> Number(n) / 4)).toString(16));
				args.request_id = pending[signature] || (crypto.randomUUID?.() ?? uuid());
				pending[signature] = args.request_id;
				sessionStorage.setItem(memoKey, JSON.stringify(pending));
				const { message } = await frappe.call({ method: "omni_retail.warehouse_hub.confirm_warehouse_receipt",
					args, freeze: true, freeze_message: "Đang ghi phiếu nhập và cập nhật tồn…" });
				delete pending[signature];
				sessionStorage.setItem(memoKey, JSON.stringify(pending));
				state.lastReceiptInfo = message;
				if (po) {
					state.s2PoQuantities = Object.create(null);
				} else {
					state.s2Quantities = Object.create(null);
					state.s2Rates = Object.create(null);
				}
				$(lotInput).val("").closest("details").prop("open", false);
				renderStep2Table();
				refreshReceiptViews().catch(showErr);
			} catch (error) {
				receiptFormError("Chưa xác nhận được phiếu nhập. Kiểm tra thông báo rồi thử lại với cùng thông tin.");
				showErr(error);
			} finally {
				state.s2Submitting = false;
				renderReceiptSummary();
			}
		});
		const backButton = dialog.get_secondary_btn();
		confirmButton.add(backButton).prop("disabled", true);
		dialog.$wrapper.one("shown.bs.modal", () => confirmButton.add(backButton).prop("disabled", false));
		dialog.show();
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
		const $button = $(this);
		const isFailedDelivery = $button.data("kind") === "failed_delivery";
		warehouseNoteDialog({
			title: `Xác nhận nhận hàng hoàn ${esc(rrName)}`, label: "Ghi chú kiểm tra hàng hoàn",
			button: "Ghi nhận hàng hoàn", value: "Đã kiểm tra kiện và xác nhận nhập lại tồn tại kho nhận",
			onSubmit: note => {
				frappe.call({
					method: isFailedDelivery
						? "omni_retail.warehouse_hub.confirm_failed_delivery_received"
						: "omni_retail.omni_retail.doctype.return_request.return_request.confirm_goods_received",
					args: isFailedDelivery
						? { sales_order: $button.data("sales-order"), source_delivery_note: $button.data("source-dn"), note }
						: { name: rrName, note },
					freeze: true,
					freeze_message: "Đang ghi nhận nhận hàng và nhập lại kho...",
				}).then(() => {
					frappe.show_alert({ message: isFailedDelivery ? `Đã nhập lại kho cho đơn ${rrName}.` : `Đã nhận hàng hoàn ${rrName} và chuyển chờ hoàn tiền.`, indicator: "green" });
					loadAll();
				}).catch(showErr);
			},
		});
	});
	$("#s4-audit-wh").on("change", function () {
		state.auditWarehouse = $(this).val() || "";
		state.auditPage = 1;
		loadStep4().catch(showErr);
	});
	$("#s4-audit-filter-btn").on("click", function () {
		state.auditSearch = $("#s4-audit-search").val() || "";
		state.auditPage = 1;
		loadStep4().catch(showErr);
	});
	$("#s4-audit-search").on("keydown", function (e) {
		if (e.key === "Enter") {
			e.preventDefault();
			state.auditSearch = $(this).val() || "";
			state.auditPage = 1;
			loadStep4().catch(showErr);
		}
	});
	$("#s4-audit-pages").on("click", ".s2-page", function () {
		state.auditPage += Number($(this).data("delta"));
		renderStep4();
	});
	$("#s4-audit-table").on("change", ".s4-audit-batch", function () {
		const qty = $(this).find(":selected").data("qty");
		$(this).closest("tr").attr("data-system-qty", qty).find(".s4-audit-qty").val(qty);
	});
	$("#s4-audit-table").on("click", ".s4-audit-save", function () {
		const code = $(this).data("code");
		const $tr = $(this).closest("tr");
		const counted = $tr.find(".s4-audit-qty").val();
		if (counted === "" || !Number.isFinite(Number(counted)) || Number(counted) < 0) {
			return frappe.msgprint("Nhập số lượng thực đếm hợp lệ.");
		}
		const batchNo = $tr.find(".s4-audit-batch").val() || "";
		const reason = ($tr.find(".s4-audit-reason").val() || "").trim() || "Kiểm kê định kỳ";
		frappe.call({
			method: "omni_retail.warehouse_hub.warehouse_quick_stock_audit",
			args: {
				warehouse: state.auditWarehouse,
				item_code: code,
				counted_qty: Number(counted),
				expected_qty: $tr.attr("data-system-qty"),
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

	// Step 5 events (Hóa đơn mua hàng)
	$("#s5-btn-new-manual").on("click", () => openNewPurchaseInvoiceDialog());
	$("#s5-unbilled-prs").on("click", ".s5-bill-pr", function () {
		openCreateInvoiceFromPrDialog($(this).data("pr"));
	});
	$("#s5-status-pills").on("click", ".s5-filter-pill", function () {
		state.s5StatusFilter = $(this).data("filter") || "all";
		loadStep5().catch(showErr);
	});
	$("#s5-supplier-filter").on("change", function () {
		state.s5Supplier = $(this).val() || "";
		loadStep5().catch(showErr);
	});
	$("#s5-search").on("input", function () {
		state.s5Search = $(this).val() || "";
		clearTimeout(window._s5SearchTimer);
		window._s5SearchTimer = setTimeout(() => loadStep5().catch(showErr), 250);
	});
	$("#s5-invoice-table").on("click", ".s5-view-pi", function () {
		openInvoiceDetailModal($(this).data("pi"));
	});
	$("#s5-invoice-table").on("click", ".s5-submit-pi", function () {
		const pi = $(this).data("pi");
		openS5Modal({
			title: `Xác nhận Hóa đơn · ${pi}`,
			maxWidth: "max-w-md",
			bodyHtml: `<p class="m-0 text-[#1B2A4A]">Xác nhận (Submit) hóa đơn mua hàng <b>${esc(pi)}</b> để ghi nhận công nợ nhà cung cấp vào sổ cái?</p>`,
			footerHtml: `
				<button type="button" class="s5-modal-close cs-btn cs-btn-sm cs-btn-outline">Đóng</button>
				<button type="button" id="s5m-confirm-act" class="cs-btn cs-btn-sm cs-btn-success">Xác nhận ngay</button>
			`,
			onMount($m) {
				$m.on("click", "#s5m-confirm-act", function () {
					$(this).prop("disabled", true).text("Đang xử lý...");
					frappe.call({ method: "omni_retail.warehouse_hub.submit_purchase_invoice", args: { invoice_name: pi }, freeze: true })
						.then(() => { closeS5Modal(); frappe.show_alert({ message: `Đã xác nhận hóa đơn ${pi}`, indicator: "green" }); loadAll(); })
						.catch((err) => { closeS5Modal(); showErr(err); });
				});
			},
		});
	});
	$("#s5-invoice-table").on("click", ".s5-cancel-pi", function () {
		const pi = $(this).data("pi");
		const ds = Number($(this).data("docstatus") || 0);
		const isDraft = ds === 0;
		openS5Modal({
			title: isDraft ? `Xóa hóa đơn nháp · ${pi}` : `Hủy Hóa đơn · ${pi}`,
			maxWidth: "max-w-md",
			bodyHtml: `<p class="m-0 text-[#1B2A4A]">${isDraft ? `Bạn chắc chắn muốn xóa vĩnh viễn hóa đơn nháp <b>${esc(pi)}</b>?` : `Bạn chắc chắn muốn hủy (Cancel) hóa đơn <b>${esc(pi)}</b> và đảo bút toán công nợ?`}</p>`,
			footerHtml: `
				<button type="button" class="s5-modal-close cs-btn cs-btn-sm cs-btn-outline">Đóng</button>
				<button type="button" id="s5m-confirm-act" class="cs-btn cs-btn-sm bg-[#C24141] text-white hover:bg-[#A63333]">${isDraft ? "Xóa nháp" : "Hủy hóa đơn"}</button>
			`,
			onMount($m) {
				$m.on("click", "#s5m-confirm-act", function () {
					$(this).prop("disabled", true).text("Đang xử lý...");
					frappe.call({ method: "omni_retail.warehouse_hub.cancel_or_delete_purchase_invoice", args: { invoice_name: pi }, freeze: true })
						.then(() => { closeS5Modal(); frappe.show_alert({ message: isDraft ? `Đã xóa nháp ${pi}` : `Đã hủy hóa đơn ${pi}`, indicator: "orange" }); loadAll(); })
						.catch((err) => { closeS5Modal(); showErr(err); });
				});
			},
		});
	});
	$("#s5-invoice-table").on("click", ".s5-pay-pi", function () {
		openPayInvoiceDialog($(this).data("pi"), $(this).data("supplier"), Number($(this).data("outstanding") || 0));
	});
	$("#s5-invoice-table").on("click", ".s5-return-pi", function () {
		openReturnInvoiceDialog($(this).data("pi"));
	});

	const hashStep = (window.location.hash || "").replace("#", "");
	switchStep(hashStep);
	loadAll().catch(showErr);
});
