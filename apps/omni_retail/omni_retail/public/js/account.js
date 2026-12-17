(function () {
	if (!window.frappe || !frappe.ready) return;

	const esc = (v) => $("<div>").text(v == null ? "" : v).html();

	const TAB_META = {
		overview: ["Tài khoản của tôi", "Quản lý thông tin và theo dõi hoạt động của bạn"],
		profile: ["Hồ sơ cá nhân", "Xem và cập nhật thông tin cá nhân, ảnh đại diện"],
		orders: ["Đơn hàng của tôi", "Theo dõi tiến trình giao nhận và chi tiết các đơn đã đặt"],
		wishlist: ["Sản phẩm yêu thích", "Danh sách các thiết kế bạn đã lưu để mua sắm sau"],
		addresses: ["Địa chỉ giao hàng", "Quản lý nhiều địa chỉ nhận hàng và thiết lập mặc định"],
		payments: ["Phương thức thanh toán", "Cài đặt phương thức ưu tiên và xem lịch sử thanh toán"],
		vouchers: ["Voucher & Ưu đãi", "Quản lý mã giảm giá khả dụng và lịch sử đã sử dụng"],
		loyalty: ["Điểm thành viên", "Theo dõi hạng thành viên, điểm tích lũy và quyền lợi"],
		notifications: ["Thông báo", "Cập nhật trạng thái đơn hàng và tùy chọn nhận email"],
		support: ["Trung tâm hỗ trợ", "Gửi yêu cầu hỗ trợ hoặc liên hệ hệ thống cửa hàng MODAURA"],
	};

	let state = null;
	let activeTab = "overview";
	let overviewFilter = "all";
	let fullOrderFilter = "all";
	let fullOrderQuery = "";
	let voucherSubtab = "available";

	function readInitialData() {
		const el = document.getElementById("acc-initial-data");
		if (!el) return null;
		try {
			return JSON.parse(el.textContent || "null");
		} catch (e) {
			return null;
		}
	}

	function setAvatarHtml($el, avatar, initials, name) {
		if (!$el || !$el.length) return;
		if (avatar) {
			$el.html(`<img src="${esc(avatar)}" alt="${esc(name || "")}">`);
		} else {
			$el.html(`<span>${esc(initials || "M")}</span>`);
		}
	}

	function switchTab(tab, updateHash = true) {
		if (!TAB_META[tab]) tab = "overview";
		activeTab = tab;

		$(".acc-nav-item").removeClass("is-active").filter(`[data-tab="${tab}"]`).addClass("is-active");
		$(".acc-panel").each(function () {
			const match = $(this).data("panel") === tab;
			$(this).prop("hidden", !match).toggleClass("is-active", match);
		});

		const [title, subtitle] = TAB_META[tab];
		$("#acc-section-title").text(title);
		$("#acc-section-subtitle").text(subtitle);

		closeMobileSidebar();
		$("#sf-account-dropdown").prop("hidden", true);
		$("#sf-account-toggle").attr("aria-expanded", "false");

		if (updateHash && window.location.hash !== `#${tab}`) {
			history.replaceState(null, "", `#${tab}`);
		}
	}

	function openMobileSidebar() {
		$("#acc-sidebar").addClass("is-open");
		$("#acc-sidebar-backdrop").prop("hidden", false);
	}

	function closeMobileSidebar() {
		$("#acc-sidebar").removeClass("is-open");
		$("#acc-sidebar-backdrop").prop("hidden", true);
	}

	function syncStatsAndHeader() {
		if (!state) return;
		const p = state.profile || {};
		const s = state.stats || {};

		$("#acc-hero-name, #acc-dropdown-name").text(p.full_name || "");
		$("#acc-hero-phone").text(p.phone || "Chưa cập nhật SĐT");
		$("#acc-hero-email").text(p.email || "");
		$("#acc-hero-tier").text(`Hạng ${p.tier || "Thành viên"}`);
		setAvatarHtml($("#acc-hero-avatar"), p.avatar, p.initials, p.full_name);
		setAvatarHtml($("#acc-pf-avatar-preview"), p.avatar, p.initials, p.full_name);
		setAvatarHtml($("#acc-top-avatar"), p.avatar, p.initials, p.full_name);

		$("#acc-kpi-orders").text(s.orders_count ?? 0);
		$("#acc-kpi-wishlist").text(s.wishlist_count ?? 0);
		$("#acc-kpi-points").text(`${s.loyalty_points ?? 0} điểm`);

		const unread = Number(s.unread_notifications) || 0;
		$("#acc-nav-notif-count, #acc-top-notif-badge").text(unread).prop("hidden", unread <= 0);
		$("#acc-nav-orders-count").text(s.orders_count ?? 0).prop("hidden", !(s.orders_count > 0));
	}

	function filterOrders(orders, bucket, query) {
		const q = (query || "").trim().toLowerCase();
		return (orders || []).filter((o) => {
			if (bucket !== "all" && o.status_bucket !== bucket) return false;
			if (!q) return true;
			const inName = (o.name || "").toLowerCase().includes(q);
			const inItems = (o.items || []).some((it) => (it.item_name || "").toLowerCase().includes(q));
			return inName || inItems;
		});
	}

	function renderOverviewOrders() {
		const rows = filterOrders(state.orders, overviewFilter, "").slice(0, 4);
		const $box = $("#acc-overview-order-list");
		if (!rows.length) {
			$box.html('<div class="acc-empty-box"><p>Không có đơn hàng nào ở trạng thái này.</p><a class="sf-btn-pill sf-btn-navy" href="/shop">Mua sắm ngay</a></div>');
			return;
		}
		$box.html(
			rows
				.map(
					(o) => `<article class="acc-order-row" data-bucket="${esc(o.status_bucket)}">
						<img class="acc-order-thumb" src="${esc(o.first_item_image)}" alt="${esc(o.first_item_name)}" loading="lazy">
						<div class="acc-order-info">
							<strong>Đơn hàng #${esc(o.name)}</strong>
							<small>Đặt ngày: ${esc(o.date_text)} • ${esc(o.item_count)} sản phẩm</small>
						</div>
						<span class="acc-status-badge is-${esc(o.status_bucket)}">${esc(o.omni_status)}</span>
						<strong class="acc-order-amount">${esc(o.total_text)}</strong>
						<a class="acc-btn-outline" href="${esc(o.track_url)}">
							${o.status_bucket === "processing" || o.status_bucket === "shipping" ? "Theo dõi đơn" : "Xem chi tiết"} <span aria-hidden="true">›</span>
						</a>
					</article>`
				)
				.join("")
		);
	}

	function renderFullOrders() {
		const rows = filterOrders(state.orders, fullOrderFilter, fullOrderQuery);
		const $box = $("#acc-full-order-list");
		if (!rows.length) {
			$box.html('<div class="acc-empty-box"><p>Không tìm thấy đơn hàng phù hợp.</p><a class="sf-btn-pill sf-btn-navy" href="/shop">Khám phá sản phẩm</a></div>');
			return;
		}
		$box.html(
			rows
				.map(
					(o) => `<article class="acc-full-order-card">
						<div class="acc-full-order-head">
							<div>
								<strong>Đơn hàng #${esc(o.name)}</strong>
								<span class="sf-muted" style="margin-left:8px;">Ngày đặt: ${esc(o.date_text)} · ${esc(o.delivery_method)}</span>
							</div>
							<span class="acc-status-badge is-${esc(o.status_bucket)}">${esc(o.omni_status)}</span>
						</div>
						<div class="acc-full-order-lines">
							${(o.items || [])
								.map(
									(it) => `<div class="acc-full-order-line">
										<img src="${esc(it.image)}" alt="${esc(it.item_name)}" loading="lazy">
										<div style="flex:1;min-width:0;">
											<div style="font-size:13.5px;font-weight:600;color:var(--md-navy, #1B2A4A);">${esc(it.item_name)}</div>
											<div style="font-size:12px;color:var(--md-text-secondary, #5A657C);">Số lượng: ${esc(it.qty)} · ${esc(it.rate_text)}</div>
										</div>
									</div>`
								)
								.join("")}
						</div>
						<div class="acc-full-order-foot">
							<div>
								<span style="font-size:12.5px;color:var(--md-text-secondary, #5A657C);">${esc(o.payment_method)}${o.payment_confirmed ? " · Đã thanh toán" : ""}</span>
								<strong style="margin-left:10px;color:var(--md-terracotta, #C86446);font-size:15px;" class="md-num">${esc(o.total_text)}</strong>
							</div>
							<a class="acc-btn-outline" href="${esc(o.track_url)}">Theo dõi / Yêu cầu hỗ trợ <span aria-hidden="true">›</span></a>
						</div>
					</article>`
				)
				.join("")
		);
	}

	function renderWishlist() {
		const items = state.wishlist || [];
		const $box = $("#acc-wishlist-grid");
		if (!items.length) {
			$box.html('<div class="acc-empty-box" style="grid-column:1/-1;"><p>Bạn chưa lưu sản phẩm yêu thích nào.</p><a class="sf-btn-pill sf-btn-navy" href="/shop">Khám phá sản phẩm</a></div>');
			return;
		}
		$box.html(
			items
				.map(
					(it) => `<article class="acc-wish-card">
						<a href="${esc(it.url)}"><img src="${esc(it.image)}" alt="${esc(it.item_name)}" loading="lazy"></a>
						<div class="acc-wish-body">
							<div>
								<a href="${esc(it.url)}">${esc(it.item_name)}</a>
								<div style="margin-top:4px;">
									<strong class="sf-price">${esc(it.price_text)}</strong>
									${it.original_price_text ? `<del class="sf-price-old">${esc(it.original_price_text)}</del>` : ""}
								</div>
							</div>
							<div class="acc-wish-actions">
								<button type="button" class="sf-quick-add-btn"
									data-template="${esc(it.item_code)}"
									data-name="${esc(it.item_name)}"
									data-image="${esc(it.image)}"
									data-colors='${esc(JSON.stringify(it.colors || []))}'
									data-sizes='${esc(JSON.stringify(it.sizes || []))}'>+ Giỏ hàng</button>
								<button type="button" class="acc-btn-outline acc-btn-danger-outline acc-wish-remove" data-item="${esc(it.item_code)}">Bỏ thích</button>
							</div>
						</div>
					</article>`
				)
				.join("")
		);
	}

	function renderAddresses() {
		const list = state.addresses || [];
		const $box = $("#acc-addr-list");
		if (!list.length) {
			$box.html('<div class="acc-empty-box" style="grid-column:1/-1;"><p>Bạn chưa có địa chỉ giao hàng nào.</p></div>');
			return;
		}
		$box.html(
			list
				.map(
					(a) => `<article class="acc-addr-card ${a.is_primary_address ? "is-default" : ""}">
						<div>
							<div class="acc-addr-top">
								<strong>${esc(a.address_title)}</strong>
								${a.is_primary_address ? '<span class="acc-default-tag">Mặc định</span>' : ""}
							</div>
							<div class="acc-addr-meta">
								<div>SĐT: <b>${esc(a.phone || "—")}</b></div>
								<div>${esc(a.address_line1)}${a.address_line2 ? `, ${esc(a.address_line2)}` : ""}</div>
								<div>${esc(a.city)}</div>
							</div>
						</div>
						<div class="acc-addr-actions">
							${a.is_primary_address ? "" : `<button type="button" class="acc-btn-outline acc-addr-set-default" data-name="${esc(a.name)}">Đặt mặc định</button>`}
							<button type="button" class="acc-btn-outline acc-addr-edit" data-name="${esc(a.name)}">Chỉnh sửa</button>
							<button type="button" class="acc-btn-outline acc-btn-danger-outline acc-addr-del" data-name="${esc(a.name)}">Xóa</button>
						</div>
					</article>`
				)
				.join("")
		);
	}

	function renderPayments() {
		const pay = state.payments || {};
		const methods = pay.methods || [];
		$("#acc-pay-methods").html(
			methods
				.map((m) => {
					const checked = pay.preferred_method === m.value;
					return `<label class="acc-pay-option ${checked ? "is-selected" : ""} ${m.enabled ? "" : "is-disabled"}">
						<input type="radio" name="acc-pref-payment" value="${esc(m.value)}" ${checked ? "checked" : ""} ${m.enabled ? "" : "disabled"}>
						<span>
							<strong>${esc(m.label)}</strong>
							<small>${esc(m.description)}</small>
						</span>
					</label>`;
				})
				.join("")
		);

		const hist = pay.history || [];
		$("#acc-pay-history").html(
			hist.length
				? hist
						.map(
							(h) => `<div class="acc-history-row">
								<div>
									<strong>${esc(h.order_name)} · ${esc(h.payment_method)}</strong>
									<small>${esc(h.date_text)} · ${h.payment_confirmed ? "Đã thanh toán" : "Chưa thanh toán"} (${esc(h.status)})</small>
								</div>
								<div style="text-align:right;">
									<strong style="color:var(--md-terracotta, #C86446);" class="md-num">${esc(h.total_text)}</strong>
									<a class="acc-link-btn" href="${esc(h.track_url)}">Chi tiết ›</a>
								</div>
							</div>`
						)
						.join("")
				: '<div class="acc-empty-box"><p>Chưa có giao dịch thanh toán nào.</p></div>'
		);
	}

	function renderVouchers() {
		const v = state.vouchers || { available: [], history: [] };
		const $box = $("#acc-voucher-content");
		if (voucherSubtab === "available") {
			const list = v.available || [];
			if (!list.length) {
				$box.html('<div class="acc-empty-box"><p>Hiện chưa có voucher khả dụng.</p></div>');
				return;
			}
			$box.html(
				`<div class="acc-voucher-grid">${list
					.map(
						(c) => `<article class="acc-voucher-card">
							<div class="acc-voucher-left">
								<strong>${esc(c.short_label)}</strong>
								<span>${esc(c.promo_kind)}</span>
							</div>
							<div class="acc-voucher-right">
								<div>
									<h3>${esc(c.title)}</h3>
									<small>Đơn tối thiểu: ${esc(c.min_amt_text)}</small>
									<small>HSD: ${esc(c.valid_upto_text)}${c.remaining_uses != null ? ` · Còn ${esc(c.remaining_uses)} lượt` : ""}</small>
								</div>
								<div class="acc-voucher-foot">
									<span class="acc-voucher-code">${esc(c.coupon_code)}</span>
									<div style="display:flex;gap:6px;">
										<button type="button" class="acc-btn-outline acc-copy-voucher" data-code="${esc(c.coupon_code)}">Sao chép</button>
										<a class="acc-btn-outline" href="/checkout?coupon=${encodeURIComponent(c.coupon_code)}">Dùng ngay ›</a>
									</div>
								</div>
							</div>
						</article>`
					)
					.join("")}</div>`
			);
		} else {
			const hist = v.history || [];
			if (!hist.length) {
				$box.html('<div class="acc-empty-box"><p>Bạn chưa sử dụng mã giảm giá nào.</p></div>');
				return;
			}
			$box.html(
				`<div class="acc-pay-history">${hist
					.map(
						(h) => `<div class="acc-history-row">
							<div>
								<strong>Mã ${esc(h.code)} · ${esc(h.ref_doctype)} ${esc(h.ref_name)}</strong>
								<small>Ngày áp dụng: ${esc(h.date_text)} · ${esc(h.status)}</small>
							</div>
							<div style="text-align:right;">
								<strong style="color:var(--md-success, #2E7D5B);" class="md-num">-${esc(h.discount_text)}</strong>
								${h.url ? `<a class="acc-link-btn" href="${esc(h.url)}">Xem đơn ›</a>` : ""}
							</div>
						</div>`
					)
					.join("")}</div>`
			);
		}
	}

	function renderLoyalty() {
		const l = state.loyalty || {};
		$("#acc-loyalty-banner").html(`
			<div>
				<p class="sf-eyebrow" style="color:var(--md-navy-soft, #EBF0F7);">${esc(l.program || "THÀNH VIÊN MODAURA")}</p>
				<h2>${esc(l.total_points || 0)} điểm</h2>
				<p>Hạng hiện tại: <b>${esc(l.current_tier || "Thành viên")}</b> · Giá trị quy đổi ước tính: <b>${esc(l.equivalent_vnd_text || "0 đ")}</b></p>
			</div>
			<div>
				<div style="display:flex;justify-content:space-between;font-size:12.5px;color:var(--md-navy-soft, #EBF0F7);">
					<span>Chi tiêu tích lũy: <b>${esc(l.total_spent_text || "0 đ")}</b></span>
					<span>${l.next_tier ? `Còn ${esc(l.next_tier_remaining_text)} lên hạng ${esc(l.next_tier)}` : "Đã đạt hạng cao nhất"}</span>
				</div>
				<div class="acc-progress-track"><div class="acc-progress-fill" style="width:${Number(l.progress_pct) || 0}%"></div></div>
				<p style="font-size:12px;">Đã tích: +${esc(l.earned_points || 0)} điểm · Đã dùng: ${esc(l.redeemed_points || 0)} điểm</p>
			</div>
		`);

		const rules = l.rules || [];
		$("#acc-loyalty-tiers").html(
			rules.length
				? rules
						.map(
							(r) => `<div class="acc-tier-row ${r.tier_name === l.current_tier ? "is-current" : ""}">
								<div>
									<strong>Hạng ${esc(r.tier_name)}</strong>
									<div style="font-size:12px;color:var(--md-text-muted, #8A94A6);">Chi tiêu từ ${esc(r.min_spent_text)}</div>
								</div>
								<span style="font-size:12.5px;font-weight:600;color:var(--md-navy, #1B2A4A);">${esc(r.rate_hint)}</span>
							</div>`
						)
						.join("")
				: '<p class="sf-muted">Đang cập nhật chính sách hạng thành viên.</p>'
		);

		const hist = l.history || [];
		$("#acc-loyalty-history").html(
			hist.length
				? `<div class="acc-pay-history">${hist
						.map(
							(h) => `<div class="acc-history-row">
								<div>
									<strong>${esc(h.invoice || h.name)}</strong>
									<small>Ngày: ${esc(h.posting_date_text)} · Giá trị đơn: ${esc(h.purchase_amount_text)}${h.is_expired ? " · Đã hết hạn" : ""}</small>
								</div>
								<strong style="color:${h.points >= 0 ? "var(--md-success, #2E7D5B)" : "var(--md-danger, #C24141)"};" class="md-num">${esc(h.points_text)} điểm</strong>
							</div>`
						)
						.join("")}</div>`
				: '<div class="acc-empty-box"><p>Chưa có lịch sử tích lũy điểm.</p></div>'
		);
	}

	function renderNotifications() {
		const n = state.notifications || { items: [] };
		const items = n.items || [];
		$("#acc-notif-list").html(
			items.length
				? items
						.map(
							(it) => `<article class="acc-notif-item ${it.is_read ? "" : "is-unread"}">
								<div>
									<strong>${esc(it.title)}</strong>
									<p>${esc(it.message)}</p>
									<time>${esc(it.time_text)}</time>
								</div>
								${it.url ? `<a class="acc-btn-outline" href="${esc(it.url)}">Xem đơn ›</a>` : ""}
							</article>`
						)
						.join("")
				: '<div class="acc-empty-box"><p>Bạn chưa có thông báo nào.</p></div>'
		);
	}

	function renderSupport() {
		const sup = state.support || {};
		const orders = state.orders || [];
		const $orderSel = $("#acc-sup-order");
		const curVal = $orderSel.val();
		$orderSel.html(
			'<option value="">-- Không chọn đơn hàng --</option>' +
				orders.map((o) => `<option value="${esc(o.name)}">${esc(o.name)} (${esc(o.date_text)} · ${esc(o.omni_status)})</option>`).join("")
		);
		if (curVal) $orderSel.val(curVal);

		const tickets = sup.tickets || [];
		const returns = sup.return_requests || [];
		let ticketsHtml = "";
		if (tickets.length) {
			ticketsHtml += tickets
				.map(
					(t) => `<div class="acc-history-row" style="margin-bottom:8px;">
						<div>
							<strong>${esc(t.subject)} (${esc(t.name)})</strong>
							<small>${esc(t.date_text)} · ${esc(t.description)}</small>
						</div>
						<span class="acc-status-badge is-processing">${esc(t.status)}</span>
					</div>`
				)
				.join("");
		}
		if (returns.length) {
			ticketsHtml += returns
				.map(
					(rr) => `<div class="acc-history-row" style="margin-bottom:8px;">
						<div>
							<strong>${esc(rr.request_type)} (${esc(rr.name)})</strong>
							<small>Đơn ${esc(rr.sales_order)} · ${esc(rr.reason)}</small>
						</div>
						<a class="acc-btn-outline" href="${esc(rr.url)}">${esc(rr.status)} ›</a>
					</div>`
				)
				.join("");
		}
		$("#acc-support-tickets").html(
			ticketsHtml || '<div class="acc-empty-box"><p>Bạn chưa có yêu cầu hỗ trợ hoặc đổi trả nào.</p></div>'
		);

		const stores = sup.stores || [];
		$("#acc-support-stores").html(
			stores
				.map(
					(st) => `<div class="acc-history-row" style="margin-bottom:8px;">
						<div>
							<strong>${esc(st.store_name)}</strong>
							<small>${esc(st.address || "")}</small>
						</div>
						${st.phone ? `<a class="acc-btn-outline" href="tel:${esc(st.phone)}">${esc(st.phone)}</a>` : ""}
					</div>`
				)
				.join("")
		);
	}

	function renderAll() {
		syncStatsAndHeader();
		renderOverviewOrders();
		renderFullOrders();
		renderWishlist();
		renderAddresses();
		renderPayments();
		renderVouchers();
		renderLoyalty();
		renderNotifications();
		renderSupport();
	}

	function openAddressModal(addr) {
		$("#acc-addr-modal-title").text(addr ? "Chỉnh sửa địa chỉ" : "Thêm địa chỉ mới");
		$("#acc-addr-name").val(addr ? addr.name : "");
		$("#acc-addr-title").val(addr ? addr.address_title : state.profile.full_name || "");
		$("#acc-addr-phone").val(addr ? addr.phone : state.profile.phone || "");
		$("#acc-addr-line1").val(addr ? addr.address_line1 : "");
		$("#acc-addr-line2").val(addr ? addr.address_line2 : "");
		$("#acc-addr-city").val(addr ? addr.city : "");
		$("#acc-addr-primary").prop("checked", Boolean(addr && addr.is_primary_address));
		$("#acc-addr-modal").prop("hidden", false);
	}

	function bindEvents() {
		$(document).on("click", ".acc-nav-item", function () {
			switchTab($(this).data("tab"));
		});

		$(document).on("click", "[data-jump-tab]", function () {
			switchTab($(this).data("jump-tab"));
		});

		$("#acc-top-notif-btn").on("click", () => switchTab("notifications"));
		$("#acc-sidebar-toggle").on("click", openMobileSidebar);
		$("#acc-sidebar-close, #acc-sidebar-backdrop").on("click", closeMobileSidebar);

		// Order filter tabs (Overview & Full)
		$("#acc-overview-order-tabs").on("click", ".acc-pill", function () {
			overviewFilter = $(this).data("status");
			$("#acc-overview-order-tabs .acc-pill").removeClass("is-active");
			$(this).addClass("is-active");
			renderOverviewOrders();
		});

		$("#acc-full-order-tabs").on("click", ".acc-pill", function () {
			fullOrderFilter = $(this).data("status");
			$("#acc-full-order-tabs .acc-pill").removeClass("is-active");
			$(this).addClass("is-active");
			renderFullOrders();
		});

		$("#acc-order-search").on("input", function () {
			fullOrderQuery = $(this).val() || "";
			renderFullOrders();
		});

		// Profile update
		$("#acc-profile-form").on("submit", function (e) {
			e.preventDefault();
			const $btn = $("#acc-pf-save");
			$("#acc-pf-status").text("");
			frappe.call({
				method: "omni_retail.account.update_profile",
				type: "POST",
				btn: $btn[0],
				args: {
					full_name: $("#acc-pf-name").val().trim(),
					phone: $("#acc-pf-phone").val().trim(),
					email: $("#acc-pf-email").val().trim(),
					birth_date: $("#acc-pf-dob").val(),
					gender: $('input[name="acc-pf-gender"]:checked').val() || "",
				},
			}).then((r) => {
				const res = (r && r.message) || {};
				Object.assign(state.profile, res);
				syncStatsAndHeader();
				$("#acc-pf-status").text("Đã lưu thay đổi!");
				frappe.show_alert({ message: "Đã cập nhật hồ sơ cá nhân.", indicator: "green" });
			});
		});

		// Avatar upload
		$("#acc-hero-avatar-btn, #acc-pf-avatar-btn").on("click", () => $("#acc-avatar-input").click());
		$("#acc-avatar-input").on("change", function () {
			const file = this.files && this.files[0];
			this.value = "";
			if (!file) return;
			if (file.size > 3 * 1024 * 1024) {
				frappe.msgprint("Ảnh đại diện tối đa 3 MB.");
				return;
			}
			const reader = new FileReader();
			reader.onload = function () {
				frappe.call({
					method: "omni_retail.account.upload_avatar",
					type: "POST",
					freeze: true,
					freeze_message: "Đang tải ảnh đại diện...",
					args: { filename: file.name, filedata: reader.result },
				}).then((r) => {
					const avatar = r && r.message && r.message.avatar;
					if (avatar) {
						state.profile.avatar = avatar;
						syncStatsAndHeader();
						frappe.show_alert({ message: "Đã cập nhật ảnh đại diện!", indicator: "green" });
					}
				});
			};
			reader.readAsDataURL(file);
		});

		// Wishlist remove
		$(document).on("click", ".acc-wish-remove", function () {
			const code = $(this).data("item");
			frappe.call({
				method: "omni_retail.account.toggle_wishlist_item",
				type: "POST",
				args: { item_code: code },
			}).then((r) => {
				const codes = (r && r.message && r.message.codes) || [];
				state.wishlist = (state.wishlist || []).filter((it) => codes.includes(it.item_code));
				state.stats.wishlist_count = state.wishlist.length;
				syncStatsAndHeader();
				renderWishlist();
				frappe.show_alert({ message: "Đã xóa khỏi danh sách yêu thích.", indicator: "orange" });
			});
		});

		// Addresses CRUD
		$("#acc-add-addr-btn").on("click", () => openAddressModal(null));
		$("#acc-addr-modal-close, #acc-addr-cancel").on("click", () => $("#acc-addr-modal").prop("hidden", true));
		$("#acc-addr-modal").on("click", function (e) {
			if (e.target === this) $("#acc-addr-modal").prop("hidden", true);
		});

		$(document).on("click", ".acc-addr-edit", function () {
			const name = $(this).data("name");
			const addr = (state.addresses || []).find((a) => a.name === name);
			if (addr) openAddressModal(addr);
		});

		$("#acc-addr-form").on("submit", function (e) {
			e.preventDefault();
			frappe.call({
				method: "omni_retail.account.save_address",
				type: "POST",
				btn: document.getElementById("acc-addr-save"),
				args: {
					address_name: $("#acc-addr-name").val() || null,
					address_title: $("#acc-addr-title").val().trim(),
					phone: $("#acc-addr-phone").val().trim(),
					address_line1: $("#acc-addr-line1").val().trim(),
					address_line2: $("#acc-addr-line2").val().trim(),
					city: $("#acc-addr-city").val().trim(),
					is_primary_address: $("#acc-addr-primary").is(":checked") ? 1 : 0,
				},
			}).then((r) => {
				state.addresses = (r && r.message && r.message.addresses) || [];
				$("#acc-addr-modal").prop("hidden", true);
				renderAddresses();
				frappe.show_alert({ message: "Đã lưu địa chỉ giao hàng!", indicator: "green" });
			});
		});

		$(document).on("click", ".acc-addr-set-default", function () {
			const name = $(this).data("name");
			frappe.call({
				method: "omni_retail.account.set_default_address",
				type: "POST",
				args: { address_name: name },
			}).then((r) => {
				state.addresses = (r && r.message && r.message.addresses) || [];
				renderAddresses();
				frappe.show_alert({ message: "Đã đặt làm địa chỉ mặc định.", indicator: "green" });
			});
		});

		$(document).on("click", ".acc-addr-del", function () {
			const name = $(this).data("name");
			frappe.confirm("Bạn chắc chắn muốn xóa địa chỉ này?", () => {
				frappe.call({
					method: "omni_retail.account.delete_address",
					type: "POST",
					args: { address_name: name },
				}).then((r) => {
					state.addresses = (r && r.message && r.message.addresses) || [];
					renderAddresses();
					frappe.show_alert({ message: "Đã xóa địa chỉ.", indicator: "orange" });
				});
			});
		});

		// Payment preference
		$(document).on("change", 'input[name="acc-pref-payment"]', function () {
			const method = this.value;
			frappe.call({
				method: "omni_retail.account.save_payment_preference",
				type: "POST",
				args: { payment_method: method },
			}).then((r) => {
				state.payments.preferred_method = (r && r.message && r.message.preferred_method) || method;
				renderPayments();
				frappe.show_alert({ message: "Đã cập nhật phương thức thanh toán mặc định.", indicator: "green" });
			});
		});

		// Vouchers
		$("#acc-voucher-subtabs").on("click", ".acc-pill", function () {
			voucherSubtab = $(this).data("vtab");
			$("#acc-voucher-subtabs .acc-pill").removeClass("is-active");
			$(this).addClass("is-active");
			renderVouchers();
		});

		$(document).on("click", ".acc-copy-voucher", function () {
			const code = String($(this).data("code") || "");
			if (!code) return;
			const done = () => frappe.show_alert({ message: `Đã sao chép mã ${code}`, indicator: "green" });
			if (navigator.clipboard && navigator.clipboard.writeText) {
				navigator.clipboard.writeText(code).then(done).catch(done);
			} else {
				done();
			}
		});

		// Notifications
		$("#acc-mark-read-btn").on("click", function () {
			frappe.call({
				method: "omni_retail.account.mark_notifications_read",
				type: "POST",
				btn: this,
			}).then(() => {
				state.stats.unread_notifications = 0;
				(state.notifications.items || []).forEach((it) => { it.is_read = true; });
				syncStatsAndHeader();
				renderNotifications();
				frappe.show_alert({ message: "Đã đánh dấu tất cả thông báo là đã đọc.", indicator: "green" });
			});
		});

		$("#acc-email-notif-toggle").on("change", function () {
			const enabled = this.checked ? 1 : 0;
			frappe.call({
				method: "omni_retail.account.save_notification_preferences",
				type: "POST",
				args: { email_enabled: enabled },
			}).then(() => {
				frappe.show_alert({ message: "Đã lưu cài đặt nhận thông báo.", indicator: "green" });
			});
		});

		// Support ticket
		$("#acc-support-form").on("submit", function (e) {
			e.preventDefault();
			frappe.call({
				method: "omni_retail.account.create_support_ticket",
				type: "POST",
				btn: document.getElementById("acc-sup-submit"),
				args: {
					subject: $("#acc-sup-subject").val().trim(),
					order_name: $("#acc-sup-order").val() || "",
					description: $("#acc-sup-desc").val().trim(),
				},
			}).then((r) => {
				const res = (r && r.message) || {};
				if (res.support) state.support = res.support;
				$("#acc-sup-subject").val("");
				$("#acc-sup-desc").val("");
				$("#acc-sup-order").val("");
				renderSupport();
				frappe.show_alert({ message: `Đã gửi yêu cầu hỗ trợ ${res.ticket || ""}!`, indicator: "green" });
			});
		});

		$(document).on("keydown", function (e) {
			if (e.key === "Escape") {
				$("#acc-addr-modal").prop("hidden", true);
				closeMobileSidebar();
			}
		});
	}

	frappe.ready(function () {
		if (!document.getElementById("acc-root")) return;
		state = readInitialData();
		if (!state) return;

		renderAll();
		bindEvents();

		const hashTab = (window.location.hash || "").replace(/^#/, "");
		if (hashTab && TAB_META[hashTab]) {
			switchTab(hashTab, false);
		}
	});
})();
