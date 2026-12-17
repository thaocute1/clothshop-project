(function () {
	if (!window.frappe || !frappe.ready) return;

	const esc = (value) => $("<div>").text(value == null ? "" : value).html();
	const money = (value) => new Intl.NumberFormat("vi-VN").format(Math.round(Number(value) || 0)) + " đ";

	function updateVariant() {
		const root = document.querySelector("#sf-product");
		if (!root) return;
		const color = $("#sf-color").val();
		const size = $("#sf-size").val();
		frappe.call({
			method: "omni_retail.storefront.get_variant_details",
			args: { item_code: root.dataset.template, color, size },
		}).then((response) => {
			const variant = response.message;
			if (!variant) return;
			root.dataset.variant = variant.item_code;
			$("#sf-product-price").text(variant.price_text);
			$("#sf-add-cart").prop("disabled", !Number(variant.price));
			$("#sf-product-image").attr("src", variant.image);
			$("#sf-product-original")
				.text(variant.original_price_text || "")
				.prop("hidden", !variant.original_price_text);
			$("#sf-sale-badge")
				.text(variant.offer_title || "")
				.prop("hidden", !variant.offer_title);
			$("#sf-stock-summary").html(
				(variant.stores || [])
					.map((store) => {
						const available = Number(store.actual_qty) > 0;
						return `<span class="${available ? "in-stock" : "out-stock"}">${available ? "Còn hàng tại" : "Hết tại"} ${esc(store.store_name.replace(/^ClothShop\s+/, ""))}</span>`;
					})
					.join(" · ")
			);
		});
	}

	let cartState = { items: [], total: 0 };

	function ensureCartDrawer() {
		if (document.getElementById("sf-cart-drawer-backdrop")) return;
		if (!document.querySelector(".sf-store-nav")) return;
		$("body").append(`
			<div id="sf-cart-drawer-backdrop" class="sf-cart-drawer-backdrop" hidden>
				<aside class="sf-cart-drawer" role="dialog" aria-modal="true" aria-label="Giỏ hàng">
					<div class="sf-cart-drawer-head">
						<h2>Giỏ hàng của bạn</h2>
						<button type="button" class="sf-cart-drawer-close" id="sf-close-cart" aria-label="Đóng giỏ hàng">&times;</button>
					</div>
					<div class="sf-cart-drawer-body" id="sf-drawer-items">
						<p class="sf-muted">Đang tải giỏ hàng...</p>
					</div>
					<div class="sf-cart-drawer-foot" id="sf-drawer-foot" hidden>
						<div class="sf-total-row"><span>Tạm tính</span><strong id="sf-drawer-total">0 đ</strong></div>
						<a href="/checkout" class="sf-button sf-button-primary" style="text-align:center;">Thanh toán ngay</a>
						<button type="button" class="sf-button sf-button-secondary" id="sf-drawer-continue">Tiếp tục mua sắm</button>
					</div>
				</aside>
			</div>
			<div id="sf-qa-backdrop" class="sf-qa-backdrop" hidden>
				<div class="sf-qa-modal" role="dialog" aria-modal="true" aria-label="Chọn phân loại sản phẩm">
					<div class="sf-qa-head">
						<img id="sf-qa-img" src="" alt="">
						<div style="flex:1;min-width:0;">
							<strong id="sf-qa-name" style="display:block;font-size:15px;"></strong>
							<span id="sf-qa-price" class="sf-price" style="font-size:14px;">—</span>
						</div>
						<button type="button" class="sf-cart-drawer-close" id="sf-qa-close" aria-label="Đóng">&times;</button>
					</div>
					<label class="sf-field" id="sf-qa-color-wrap">Màu sắc<select id="sf-qa-color"></select></label>
					<label class="sf-field" id="sf-qa-size-wrap">Kích cỡ<select id="sf-qa-size"></select></label>
					<div id="sf-qa-stock" class="sf-qa-stock" aria-live="polite"></div>
					<label class="sf-field">Số lượng<input id="sf-qa-qty" type="number" min="1" value="1"></label>
					<button type="button" class="sf-button sf-button-primary" id="sf-qa-submit">Thêm vào giỏ hàng</button>
				</div>
			</div>
		`);
	}

	function renderCartBadgeAndDrawer() {
		const items = cartState.items || [];
		const totalQty = items.reduce((s, it) => s + (Number(it.qty) || 0), 0);
		const $badge = $("#sf-cart-badge");
		if ($badge.length) {
			$badge.text(totalQty).prop("hidden", totalQty <= 0);
		}
		const $body = $("#sf-drawer-items");
		const $foot = $("#sf-drawer-foot");
		if (!$body.length) return;
		if (!items.length) {
			$body.html('<div class="sf-empty"><p>Giỏ hàng của bạn đang trống.</p><a class="sf-button sf-button-secondary" href="/shop">Khám phá sản phẩm</a></div>');
			$foot.prop("hidden", true);
			return;
		}
		$body.html(
			items
				.map(
					(it) => `<div class="sf-cart-item" data-code="${esc(it.item_code)}">
						<div>
							<div class="sf-cart-item-title">${esc(it.item_name)}</div>
							<div class="sf-cart-item-meta">${money(it.rate)} &times; ${esc(it.qty)} = <b>${money(it.amount)}</b></div>
							<div class="sf-qty-ctrl" style="margin-top:6px;">
								<button type="button" class="sf-qty-btn sf-drawer-dec" data-code="${esc(it.item_code)}" data-qty="${esc(it.qty)}" aria-label="Giảm số lượng">&minus;</button>
								<span style="min-width:20px;text-align:center;font-weight:600;">${esc(it.qty)}</span>
								<button type="button" class="sf-qty-btn sf-drawer-inc" data-code="${esc(it.item_code)}" data-qty="${esc(it.qty)}" aria-label="Tăng số lượng">+</button>
							</div>
						</div>
						<button type="button" class="sf-cart-remove sf-drawer-del" data-code="${esc(it.item_code)}">Xoá</button>
					</div>`
				)
				.join("")
		);
		$("#sf-drawer-total").text(money(cartState.total));
		$foot.prop("hidden", false);
	}

	function loadCartSummary() {
		if (!document.querySelector(".sf-store-nav")) return Promise.resolve();
		return frappe.call("omni_retail.orders.checkout.get_checkout_data").then((r) => {
			const data = (r && r.message) || {};
			cartState = { items: data.items || [], total: data.total || 0 };
			if ($("#sf-checkout").length) {
				checkoutData = data;
				renderCheckout();
			}
			renderCartBadgeAndDrawer();
		});
	}

	function openCartDrawer() {
		ensureCartDrawer();
		$("#sf-cart-drawer-backdrop").prop("hidden", false);
		loadCartSummary();
	}

	function closeCartDrawer() {
		$("#sf-cart-drawer-backdrop").prop("hidden", true);
	}

	function updateCartItemQty(itemCode, newQty) {
		return frappe.call({
			method: "webshop.webshop.shopping_cart.cart.update_cart",
			type: "POST",
			args: { item_code: itemCode, qty: Math.max(0, Number(newQty) || 0) },
		}).then(() => loadCartSummary());
	}

	function initCartUI() {
		if (!document.querySelector(".sf-store-nav")) return;
		ensureCartDrawer();
		loadCartSummary();

		$(document).on("click", "#sf-open-cart", function () {
			if ($("#sf-checkout").length) {
				const el = document.querySelector(".sf-order-summary");
				if (el) el.scrollIntoView({ behavior: "smooth" });
				return;
			}
			openCartDrawer();
		});
		$(document).on("click", "#sf-close-cart, #sf-drawer-continue", closeCartDrawer);
		$(document).on("click", "#sf-cart-drawer-backdrop", function (e) {
			if (e.target === this) closeCartDrawer();
		});
		$(document).on("click", ".sf-drawer-dec, .sf-co-dec", function () {
			const code = $(this).data("code");
			const qty = Number($(this).data("qty")) || 1;
			updateCartItemQty(code, qty - 1);
		});
		$(document).on("click", ".sf-drawer-inc, .sf-co-inc", function () {
			const code = $(this).data("code");
			const qty = Number($(this).data("qty")) || 1;
			updateCartItemQty(code, qty + 1);
		});
		$(document).on("click", ".sf-drawer-del, .sf-co-del", function () {
			const code = $(this).data("code");
			updateCartItemQty(code, 0);
		});

		let qaTemplate = "";
		let qaVariant = "";
		function refreshQuickAddVariant() {
			if (!qaTemplate) return;
			frappe.call({
				method: "omni_retail.storefront.get_variant_details",
				args: {
					item_code: qaTemplate,
					color: $("#sf-qa-color").val() || "",
					size: $("#sf-qa-size").val() || "",
				},
			}).then((r) => {
				const v = r && r.message;
				if (!v) return;
				qaVariant = v.item_code;
				$("#sf-qa-price").text(v.price_text || "—");
				if (v.image) $("#sf-qa-img").attr("src", v.image);
				$("#sf-qa-submit").prop("disabled", !Number(v.price));
				const $stock = $("#sf-qa-stock");
				if ($stock.length) {
					$stock.html(
						(v.stores || [])
							.map((store) => {
								const available = Number(store.actual_qty) > 0;
								return `<span class="${available ? "in-stock" : "out-stock"}">${available ? "Còn tại" : "Hết tại"} ${esc(store.store_name.replace(/^ClothShop\s+/, ""))}</span>`;
							})
							.join("")
					);
				}
			});
		}

		$(document).on("click", ".sf-quick-add-btn", function () {
			const $btn = $(this);
			qaTemplate = $btn.data("template");
			qaVariant = qaTemplate;
			const colors = $btn.data("colors") || [];
			const sizes = $btn.data("sizes") || [];
			$("#sf-qa-name").text($btn.data("name") || "");
			$("#sf-qa-img").attr("src", $btn.data("image") || "");
			$("#sf-qa-qty").val(1);

			if (colors.length) {
				$("#sf-qa-color-wrap").prop("hidden", false);
				$("#sf-qa-color").html(colors.map((c) => `<option value="${esc(c)}">${esc(c)}</option>`).join(""));
			} else {
				$("#sf-qa-color-wrap").prop("hidden", true);
				$("#sf-qa-color").html("");
			}
			if (sizes.length) {
				$("#sf-qa-size-wrap").prop("hidden", false);
				$("#sf-qa-size").html(sizes.map((s) => `<option value="${esc(s)}">${esc(s)}</option>`).join(""));
			} else {
				$("#sf-qa-size-wrap").prop("hidden", true);
				$("#sf-qa-size").html("");
			}
			$("#sf-qa-backdrop").prop("hidden", false);
			refreshQuickAddVariant();
		});

		$(document).on("change", "#sf-qa-color, #sf-qa-size", refreshQuickAddVariant);
		$(document).on("click", "#sf-qa-close", () => $("#sf-qa-backdrop").prop("hidden", true));
		$(document).on("click", "#sf-qa-backdrop", function (e) {
			if (e.target === this) $("#sf-qa-backdrop").prop("hidden", true);
		});
		$(document).on("click", "#sf-qa-submit", function () {
			const qty = Math.max(1, parseInt($("#sf-qa-qty").val(), 10) || 1);
			if (!qaVariant) return;
			frappe.call({
				method: "webshop.webshop.shopping_cart.cart.update_cart",
				type: "POST",
				args: { item_code: qaVariant, qty },
				btn: this,
				freeze: true,
				freeze_message: "Đang thêm vào giỏ hàng...",
			}).then(() => {
				$("#sf-qa-backdrop").prop("hidden", true);
				frappe.show_alert({ message: "Đã thêm sản phẩm vào giỏ hàng!", indicator: "green" });
				openCartDrawer();
			});
		});
	}

	function initProduct() {
		const root = $("#sf-product");
		if (!root.length) return;
		$("#sf-color, #sf-size").on("change", updateVariant);
		$("#sf-add-cart").on("click", function () {
			const qty = Math.max(1, parseInt($("#sf-qty").val(), 10) || 1);
			frappe.call({
				method: "webshop.webshop.shopping_cart.cart.update_cart",
				type: "POST",
				args: { item_code: root[0].dataset.variant, qty },
				btn: this,
				freeze: true,
				freeze_message: "Đang thêm vào giỏ hàng...",
			}).then(() => {
				frappe.show_alert({ message: "Đã thêm sản phẩm vào giỏ hàng!", indicator: "green" });
				openCartDrawer();
			});
		});
	}

	let checkoutData;

	function renderCheckout() {
		if (!checkoutData) return;
		const items = checkoutData.items || [];
		$("#sf-cart-lines").html(
			items.length
				? items
						.map(
							(item) => `<div class="sf-cart-line-item">
								<div style="min-width:0;flex:1;">
									<div style="font-weight:600;color:var(--md-navy, #1B2A4A);">${esc(item.item_name)}</div>
									<div style="font-size:12.5px;color:var(--md-text-secondary, #5A657C);">${money(item.rate)} &times; ${esc(item.qty)} = <b>${money(item.amount)}</b></div>
								</div>
								<div class="sf-cart-line-actions">
									<button type="button" class="sf-qty-btn sf-co-dec" data-code="${esc(item.item_code)}" data-qty="${esc(item.qty)}" aria-label="Giảm">&minus;</button>
									<span style="min-width:18px;text-align:center;font-weight:600;">${esc(item.qty)}</span>
									<button type="button" class="sf-qty-btn sf-co-inc" data-code="${esc(item.item_code)}" data-qty="${esc(item.qty)}" aria-label="Tăng">+</button>
									<button type="button" class="sf-cart-remove sf-co-del" data-code="${esc(item.item_code)}">Xoá</button>
								</div>
							</div>`
						)
						.join("")
				: '<div class="sf-empty"><p>Giỏ hàng đang trống.</p><a href="/shop">Tiếp tục mua sắm</a></div>'
		);
		$("#sf-subtotal").text(money(checkoutData.total));
		$("#sf-discount").text("- " + money(checkoutData.discount_amount));
		$("#sf-grand-total").text(money(checkoutData.grand_total));
		const hasUnpricedItems = items.some((item) => Number(item.rate) <= 0);
		$("#sf-price-note")
			.text(hasUnpricedItems ? "Một số sản phẩm chưa có giá bán. Vui lòng liên hệ cửa hàng trước khi đặt hàng." : "")
			.prop("hidden", !hasUnpricedItems);
		$("#sf-recipient-name").val(checkoutData.recipient_name || "");
		$("#sf-recipient-phone").val(checkoutData.recipient_phone || "");
		$("#sf-recipient-email").val(checkoutData.recipient_email || "");
		$("#sf-address").val(checkoutData.address || "");
		$("#sf-city").val(checkoutData.city || "");
		$("#sf-coupon-code").val(checkoutData.coupon_code || "");
		try {
			const urlCoupon = new URLSearchParams(window.location.search).get("coupon");
			if (urlCoupon && !$("#sf-coupon-code").val()) {
				$("#sf-coupon-code").val(urlCoupon.trim());
			}
		} catch (e) {}
		const options = checkoutData.options || {};
		const selected = options.selected || {};
		if (selected.delivery_method) {
			$('input[name="sf-delivery"]').prop("checked", false).filter(function () {
				return this.value === selected.delivery_method;
			}).prop("checked", true);
		}
		if (selected.payment_method) {
			$('input[name="sf-payment"]').prop("checked", false).filter(function () {
				return this.value === selected.payment_method;
			}).prop("checked", true);
		}
		const stores = options.stores || [];
		$("#sf-pickup-store").html(
			'<option value="">-- Chọn cửa hàng --</option>' +
				stores
					.map((store) => `<option value="${esc(store.name)}" ${store.in_stock ? "" : "disabled"}>${esc(store.store_name)}${store.in_stock ? "" : " (không đủ hàng)"}</option>`)
					.join("")
		);
		if (selected.pickup_store) $("#sf-pickup-store").val(selected.pickup_store);
		const transferInput = $('input[name="sf-payment"][value="Chuyển khoản"]');
		transferInput.prop("disabled", !options.vietqr_configured);
		if (!options.vietqr_configured && transferInput.is(":checked")) {
			$('input[name="sf-payment"][value="Thanh toán khi nhận hàng (COD)"]').prop("checked", true);
		}
		$("#sf-delivery-note").text(
			(options.home_shortages || []).length
				? "Một số mặt hàng không đủ tại kho giao hàng. Hãy chọn cửa hàng còn đủ hàng hoặc điều chỉnh giỏ."
				: ""
		);
		$("#sf-payment-note")
			.text(options.bank_transfer_info ? options.bank_transfer_info + " · Mã QR thanh toán sẽ hiển thị sau khi đặt hàng." : "Thông tin chuyển khoản chưa được cấu hình.")
			.prop("hidden", $('input[name="sf-payment"]:checked').val() !== "Chuyển khoản");
		$("#sf-address-line2").val(checkoutData.address_line2 || "");
		updateDeliveryFields();
		$("#sf-place-order").prop("disabled", !items.length || hasUnpricedItems);
	}

	function updateDeliveryFields() {
		const pickup = $('input[name="sf-delivery"]:checked').val() === "Nhận tại điểm bán";
		$("#sf-home-address").prop("hidden", pickup);
		$("#sf-store-field").prop("hidden", !pickup);
		$("#sf-address, #sf-city").prop("required", !pickup);
	}

	function loadCheckout() {
		frappe.call("omni_retail.orders.checkout.get_checkout_data").then((response) => {
			checkoutData = response.message;
			renderCheckout();
		});
	}

	function initCheckout() {
		if (!$("#sf-checkout").length) return;
		loadCheckout();
		$(document).on("change", 'input[name="sf-delivery"]', updateDeliveryFields);
		$(document).on("change", 'input[name="sf-payment"]', function () {
			const transfer = this.value === "Chuyển khoản";
			$("#sf-payment-note").prop("hidden", !transfer);
		});
		$("#sf-apply-coupon").on("click", function () {
			const code = $("#sf-coupon-code").val().trim();
			if (!code) {
				$("#sf-coupon-message").text("Vui lòng nhập mã giảm giá.");
				return;
			}
			frappe.call({
				method: "omni_retail.orders.checkout.apply_web_coupon",
				type: "POST",
				args: { coupon_code: code },
				btn: this,
			}).then((r) => {
				const res = (r && r.message) || {};
				$("#sf-coupon-message").text(res.description ? `Đã áp dụng mã ưu đãi (${res.description}).` : "Đã áp dụng mã ưu đãi.");
				loadCheckout();
			}).catch((err) => {
				$("#sf-coupon-message").text((err && err.message) || "Mã ưu đãi không hợp lệ.");
			});
		});
		$("#sf-place-order").on("click", function () {
			const args = {
				delivery_method: $('input[name="sf-delivery"]:checked').val(),
				payment_method: $('input[name="sf-payment"]:checked').val(),
				pickup_store: $("#sf-pickup-store").val(),
				recipient_name: $("#sf-recipient-name").val().trim(),
				recipient_phone: $("#sf-recipient-phone").val().trim(),
				recipient_email: $("#sf-recipient-email").val().trim(),
				address: $("#sf-address").val().trim(),
				address_line2: $("#sf-address-line2").val(),
				city: $("#sf-city").val().trim(),
				coupon_code: $("#sf-coupon-code").val().trim(),
			};
			if (!args.recipient_name || !args.recipient_phone) {
				frappe.msgprint("Vui lòng nhập tên và số điện thoại người nhận.");
				return;
			}
			if (args.delivery_method === "Nhận tại điểm bán" && !args.pickup_store) {
				frappe.msgprint("Vui lòng chọn cửa hàng nhận hàng.");
				return;
			}
			frappe.call({
				method: "omni_retail.orders.checkout.place_order",
				type: "POST",
				args,
				btn: this,
				freeze: true,
				freeze_message: "Đang tạo đơn hàng...",
			}).then((response) => {
				if (!response.message) return;
				try {
					sessionStorage.setItem("omni_order_contact", args.recipient_email || args.recipient_phone);
				} catch (error) {
					console.warn("Could not save temporary tracking contact.", error);
				}
				window.location.href = "/track?order=" + encodeURIComponent(response.message);
			});
		});
	}

	function renderReturnRequestStatus(rr) {
		if (!rr) return "";
		const badgeTone = {
			"Chờ duyệt": "is-processing",
			"Chờ shipper lấy hàng hoàn": "is-processing",
			"Shipper đang lấy hàng hoàn": "is-processing",
			"Chờ nhận hàng hoàn": "is-processing",
			"Chờ hoàn tiền": "is-processing",
			"Đã hoàn tiền": "is-success",
			"Đã hủy đơn": "is-cancelled",
			"Từ chối": "is-failed",
		};
		let guide = "";
		if (rr.status === "Chờ duyệt") {
			guide = `<p class="sf-rr-guide">Yêu cầu <b>${esc(rr.name)}</b> đã được gửi đến <b>Quản lý cửa hàng</b> để xét duyệt.</p>`;
		} else if (rr.status === "Chờ shipper lấy hàng hoàn") {
			guide = `<div class="sf-rr-callout">
				<b>Quản lý đã duyệt yêu cầu trả hàng online:</b><br>
				Đơn lấy hàng hoàn <code>${esc(rr.name)}</code> đã được chuyển sang bộ phận <b>Shipper</b>. Shipper sẽ sớm nhận đơn và liên hệ đến địa chỉ của bạn để lấy hàng về Kho trung tâm.
			</div>`;
		} else if (rr.status === "Shipper đang lấy hàng hoàn") {
			guide = `<div class="sf-rr-callout">
				<b>Shipper đang trên đường đến lấy hàng hoàn:</b><br>
				Vui lòng chuẩn bị sẵn sản phẩm kèm mã <code>${esc(rr.name)}</code> để bàn giao cho Shipper đưa về Kho trung tâm.
			</div>`;
		} else if (rr.status === "Chờ nhận hàng hoàn") {
			if (rr.return_method === "Trả tại chi nhánh (BORIS)") {
				guide = `<div class="sf-rr-callout">
					<b>Hướng dẫn trả hàng tại chi nhánh (BORIS):</b><br>
					Vui lòng mang sản phẩm cùng mã yêu cầu <code>${esc(rr.name)}</code> đến chi nhánh
					<b>${esc(rr.return_store_name || rr.return_store)}</b>
					${rr.return_store_address ? `(${esc(rr.return_store_address)})` : ""}
					${rr.return_store_phone ? `· SĐT: ${esc(rr.return_store_phone)}` : ""}.
					Nhân viên chi nhánh sẽ kiểm tra, nhận hàng vào kho và xử lý hoàn tiền cho bạn.
				</div>`;
			} else {
				guide = `<div class="sf-rr-callout">
					<b>Hướng dẫn gửi hoàn hàng về Kho trung tâm:</b><br>
					Vui lòng đóng gói sản phẩm kèm mã yêu cầu <code>${esc(rr.name)}</code> gửi về <b>Kho trung tâm MODAURA</b>. Sau khi kho nhận hàng, quản lý sẽ chuyển khoản hoàn tiền cho bạn.
				</div>`;
			}
		} else if (rr.status === "Chờ hoàn tiền") {
			guide = `<p class="sf-rr-guide">Cửa hàng đã xác nhận và đang xử lý hoàn số tiền <b>${money(rr.refund_amount)}</b> qua <b>${esc(rr.refund_method)}</b>.</p>`;
		} else if (rr.status === "Đã hoàn tiền") {
			guide = `<p class="sf-rr-guide"><b>Hoàn tiền thành công:</b> ${money(rr.refund_amount)} (${esc(rr.refund_method)}${rr.refund_reference ? ` · Mã GD: <code>${esc(rr.refund_reference)}</code>` : ""}).</p>`;
		} else if (rr.status === "Từ chối" && rr.review_note) {
			guide = `<p class="sf-rr-guide"><b>Lý do từ chối:</b> ${esc(rr.review_note)}</p>`;
		}

		const bankInfo =
			rr.refund_method === "Chuyển khoản ngân hàng" && rr.bank_account_no
				? `<p class="sf-rr-meta">Tài khoản nhận hoàn: <b>${esc(rr.bank_name)}</b> · <code>${esc(rr.bank_account_no)}</code> · ${esc(rr.bank_account_name)}</p>`
				: "";

		return `<section class="sf-panel sf-rr-box">
			<div class="sf-rr-head">
				<div>
					<p class="sf-eyebrow">${esc(rr.request_type)} · ${esc(rr.name)}</p>
					<span class="sf-track-status ${badgeTone[rr.status] || ""}">${esc(rr.status)}</span>
				</div>
				${rr.refund_amount ? `<strong>${money(rr.refund_amount)}</strong>` : ""}
			</div>
			<p class="sf-rr-meta">Lý do: <b>${esc(rr.reason)}</b>${rr.return_method ? ` · ${esc(rr.return_method)}` : ""}${rr.return_store_name ? ` (${esc(rr.return_store_name)})` : ""}</p>
			${rr.customer_note ? `<p class="sf-rr-meta">Ghi chú của bạn: ${esc(rr.customer_note)}</p>` : ""}
			${bankInfo}
			${guide}
		</section>`;
	}

	function renderRequestForm(order, mode) {
		const isReturn = mode === "return";
		const needsRefund = isReturn || Boolean(order.payment_confirmed && order.payment_method === "Chuyển khoản");
		const stores = order.return_stores || [];
		const storeOptions = stores
			.map(
				(s) =>
					`<option value="${esc(s.name)}" data-address="${esc(s.address || "")}" data-phone="${esc(s.phone || "")}">${esc(s.store_name)}${s.address ? " — " + esc(s.address) : ""}</option>`
			)
			.join("");

		const returnMethodHtml = isReturn
			? `<div class="sf-rr-field-group">
					<label class="sf-rr-label">Chọn hình thức trả hàng</label>
					<div class="sf-rr-radios">
						<label class="sf-rr-radio-card">
							<input type="radio" name="sf-rr-method" value="Trả tại chi nhánh (BORIS)" checked>
							<span><b>Trả trực tiếp tại chi nhánh (BORIS)</b><small>Đem sản phẩm đến chi nhánh MODAURA gần nhất, kiểm tra &amp; nhận hoàn tiền nhanh</small></span>
						</label>
						<label class="sf-rr-radio-card">
							<input type="radio" name="sf-rr-method" value="Gửi vận chuyển về kho">
							<span><b>Gửi hoàn qua vận chuyển về kho</b><small>Gửi bưu kiện về Kho trung tâm và nhận hoàn tiền qua chuyển khoản</small></span>
						</label>
					</div>
					<label class="sf-field" id="sf-rr-store-wrap">Chọn chi nhánh gần bạn nhất
						<select id="sf-rr-store">${storeOptions}</select>
					</label>
				</div>`
			: "";

		const refundHtml = needsRefund
			? `<div class="sf-rr-field-group">
					<label class="sf-rr-label">Hình thức nhận hoàn tiền (${money(order.grand_total)})</label>
					<div class="sf-rr-radios">
						<label class="sf-rr-radio-card">
							<input type="radio" name="sf-rr-refund" value="Chuyển khoản ngân hàng" checked>
							<span><b>Chuyển khoản ngân hàng</b><small>Quản lý chuyển khoản về STK của bạn</small></span>
						</label>
						${
							isReturn
								? `<label class="sf-rr-radio-card" id="sf-rr-cash-opt">
										<input type="radio" name="sf-rr-refund" value="Tiền mặt tại chi nhánh">
										<span><b>Nhận tiền mặt tại chi nhánh</b><small>Áp dụng khi trả hàng BORIS tại chi nhánh</small></span>
								   </label>`
								: ""
						}
					</div>
					<div id="sf-rr-bank-fields" class="sf-rr-bank-grid">
						<label class="sf-field">Ngân hàng<input id="sf-rr-bank-name" placeholder="VD: Vietcombank, MB, Techcombank" required></label>
						<label class="sf-field">Số tài khoản<input id="sf-rr-bank-no" placeholder="Nhập số tài khoản" required></label>
						<label class="sf-field">Tên chủ tài khoản<input id="sf-rr-bank-holder" placeholder="VIET HOA KHONG DAU" required></label>
					</div>
				</div>`
			: `<p class="sf-inline-note">Đơn chưa thanh toán trước — sau khi Quản lý duyệt hủy sẽ không phát sinh hoàn tiền.</p>`;

		return `<form id="sf-rr-form" class="sf-panel sf-rr-form" data-mode="${esc(mode)}">
			<h3>${isReturn ? "Gửi yêu cầu trả hàng / hoàn tiền" : "Gửi yêu cầu hủy đơn hàng"}</h3>
			<p class="sf-muted">${
				isReturn
					? `Áp dụng trong vòng ${esc(order.return_window_days || 7)} ngày kể từ khi nhận hàng. Quản lý sẽ duyệt yêu cầu của bạn.`
					: "Yêu cầu hủy đơn sẽ được gửi đến Quản lý để duyệt ngay."
			}</p>
			${returnMethodHtml}
			<label class="sf-field">Lý do
				<select id="sf-rr-reason">
					<option value="Sai kích cỡ / không vừa">Sai kích cỡ / không vừa</option>
					<option value="Sản phẩm lỗi / hư hỏng">Sản phẩm lỗi / hư hỏng</option>
					<option value="Không đúng mô tả">Không đúng mô tả</option>
					<option value="Đổi ý không muốn mua nữa">Đổi ý không muốn mua nữa</option>
					<option value="Khác">Khác</option>
				</select>
			</label>
			<label class="sf-field">Ghi chú thêm (tùy chọn)<textarea id="sf-rr-note" rows="2" placeholder="Mô tả tình trạng sản phẩm hoặc yêu cầu hỗ trợ..."></textarea></label>
			${refundHtml}
			<div class="sf-rr-actions">
				<button class="sf-button sf-button-primary" type="submit">Gửi yêu cầu cho Quản lý duyệt</button>
				<button class="sf-button sf-button-secondary" type="button" id="sf-rr-cancel-btn">Đóng</button>
			</div>
		</form>`;
	}

	function bindRequestForm(order, mode) {
		const $form = $("#sf-rr-form");
		if (!$form.length) return;

		function syncVisibility() {
			const retMethod = $('input[name="sf-rr-method"]:checked').val();
			const isBoris = retMethod === "Trả tại chi nhánh (BORIS)";
			$("#sf-rr-store-wrap").toggle(isBoris);
			if (!isBoris) {
				$("#sf-rr-cash-opt").hide();
				$('input[name="sf-rr-refund"][value="Chuyển khoản ngân hàng"]').prop("checked", true);
			} else {
				$("#sf-rr-cash-opt").show();
			}
			const refMethod = $('input[name="sf-rr-refund"]:checked').val();
			const isBank = refMethod === "Chuyển khoản ngân hàng";
			$("#sf-rr-bank-fields").toggle(isBank);
			$("#sf-rr-bank-name, #sf-rr-bank-no, #sf-rr-bank-holder").prop("required", isBank);
		}

		$form.on("change", 'input[name="sf-rr-method"], input[name="sf-rr-refund"]', syncVisibility);
		syncVisibility();

		$("#sf-rr-cancel-btn").on("click", () => $("#sf-rr-form-slot").empty());

		$form.on("submit", function (e) {
			e.preventDefault();
			const isReturn = mode === "return";
			const retMethod = isReturn ? $('input[name="sf-rr-method"]:checked').val() : "";
			const refMethod = $('input[name="sf-rr-refund"]:checked').val() || "Không cần hoàn tiền";
			frappe.call({
				method: "omni_retail.storefront.submit_return_request",
				type: "POST",
				freeze: true,
				freeze_message: "Đang gửi yêu cầu...",
				args: {
					order_name: order.name,
					contact: $("#sf-track-contact").val().trim(),
					request_type: isReturn ? "Trả hàng hoàn tiền" : "Hủy đơn hàng",
					return_method: retMethod,
					return_store: retMethod === "Trả tại chi nhánh (BORIS)" ? $("#sf-rr-store").val() : "",
					reason: $("#sf-rr-reason").val(),
					customer_note: $("#sf-rr-note").val().trim(),
					refund_method: refMethod,
					bank_name: $("#sf-rr-bank-name").val() || "",
					bank_account_no: $("#sf-rr-bank-no").val() || "",
					bank_account_name: $("#sf-rr-bank-holder").val() || "",
				},
			}).then((response) => {
				frappe.show_alert({ message: "Đã gửi yêu cầu thành công! Quản lý sẽ sớm xét duyệt.", indicator: "green" });
				renderTracking(response.message);
			});
		});
	}

	let payosPollTimer = null;

	function startPayosPolling(order) {
		if (payosPollTimer) {
			clearInterval(payosPollTimer);
			payosPollTimer = null;
		}
		if (order.payment_provider !== "payos" || order.payment_confirmed || ["Đã hủy", "Đã trả hàng"].includes(order.status)) {
			return;
		}
		payosPollTimer = setInterval(() => {
			if (document.hidden) return;
			frappe.call({
				method: "omni_retail.payments.payos.sync_payment_status",
				type: "POST",
				silent: true,
				args: { sales_order: order.name, contact: $("#sf-track-contact").val().trim() },
			}).then((r) => {
				if (r && r.message && r.message.paid) {
					clearInterval(payosPollTimer);
					payosPollTimer = null;
					frappe.show_alert({ message: "Thanh toán PayOS thành công!", indicator: "green" });
					lookupOrder();
				}
			}).catch(() => {});
		}, 5000);
	}

	function renderTracking(order) {
		const tone = {
			"Đang xử lý": "is-processing",
			"Sẵn sàng giao hàng": "is-processing",
			"Sẵn sàng nhận tại điểm bán": "is-processing",
			"Đang giao hàng": "is-processing",
			"Thành công": "is-success",
			"Giao thất bại": "is-failed",
			"Đã trả hàng": "is-failed",
			"Đã hủy": "is-cancelled",
		};
		const logs = (order.logs || [])
			.map((log) => `<li><time>${esc(log.log_time)}</time><b>${esc(log.to_status)}</b>${log.note ? `<span>${esc(log.note)}</span>` : ""}</li>`)
			.join("");
		const qr =
			order.vietqr_url || order.payos_checkout_url
				? `<section class="sf-panel">
					<h2>${order.payment_provider === "payos" ? "Thanh toán trực tuyến qua payOS" : "Thanh toán chuyển khoản"}</h2>
					${order.vietqr_url ? `<img class="sf-track-qr" src="${esc(order.vietqr_url)}" alt="Mã QR thanh toán cho đơn ${esc(order.name)}">` : ""}
					<p>Số tiền: <b>${money(order.payment_amount)}</b></p>
					${order.payos_account_number ? `<p>STK thụ hưởng: <code>${esc(order.payos_account_number)}</code>${order.payos_account_name ? ` · <b>${esc(order.payos_account_name)}</b>` : ""}</p>` : ""}
					<p>Nội dung chuyển khoản: <code>${esc(order.payment_content)}</code></p>
					${
						order.payment_provider === "payos"
							? `<div class="sf-rr-actions">
								${order.payos_checkout_url ? `<a class="sf-button sf-button-primary" href="${esc(order.payos_checkout_url)}" target="_blank" rel="noopener">Mở cổng thanh toán payOS →</a>` : ""}
								<button class="sf-button sf-button-secondary" id="sf-check-payos" type="button">Tôi đã chuyển khoản — Kiểm tra ngay</button>
							</div>`
							: ""
					}
				</section>`
				: order.payment_setup_required
					? '<p class="sf-inline-note">Cổng thanh toán chưa sẵn sàng. Vui lòng thử tải lại trang hoặc liên hệ cửa hàng.</p>'
					: "";

		const actionBtns = [];
		if (order.can_cancel) {
			actionBtns.push('<button class="sf-button sf-button-secondary" id="sf-cancel-order" type="button">Hủy đơn ngay</button>');
		}
		if (order.can_request_cancel && !order.can_cancel) {
			actionBtns.push('<button class="sf-button sf-button-secondary" id="sf-open-cancel-req" type="button">Yêu cầu hủy đơn (Quản lý duyệt)</button>');
		}
		if (order.can_request_return) {
			actionBtns.push('<button class="sf-button sf-button-primary" id="sf-open-return-req" type="button">Yêu cầu trả hàng / hoàn tiền (Online / BORIS)</button>');
		}

		$("#sf-track-result").html(
			`<article class="sf-track-card">
				<p class="sf-eyebrow">MÃ ĐƠN ${esc(order.name)}</p>
				<h2><span class="sf-track-status ${tone[order.status] || ""}">${esc(order.status)}</span></h2>
				<p>${esc(order.delivery_method)} · ${esc(order.payment_method)}${order.payment_confirmed ? " · Đã thanh toán" : ""}${order.grand_total ? ` · <b>${money(order.grand_total)}</b>` : ""}</p>
				${order.store ? `<p>Chi nhánh nhận hàng (BOPIS): <b>${esc(order.store.store_name)}</b> · ${esc(order.store.address || "")}</p>` : ""}
				${renderReturnRequestStatus(order.return_request)}
				${actionBtns.length ? `<div class="sf-track-actions">${actionBtns.join("")}</div>` : ""}
				<div id="sf-rr-form-slot"></div>
				<ol class="sf-track-timeline">${logs || "<li>Chưa có cập nhật trạng thái.</li>"}</ol>
				${qr}
			</article>`
		);
		$("#sf-cancel-order").on("click", function () {
			frappe.confirm("Bạn có chắc muốn hủy đơn hàng này?", () => {
				frappe.call({
					method: "omni_retail.storefront.cancel_order",
					type: "POST",
					args: { order_name: order.name, contact: $("#sf-track-contact").val().trim() },
					btn: this,
				}).then((response) => renderTracking(response.message));
			});
		});
		$("#sf-open-cancel-req").on("click", function () {
			$("#sf-rr-form-slot").html(renderRequestForm(order, "cancel"));
			bindRequestForm(order, "cancel");
		});
		$("#sf-open-return-req").on("click", function () {
			$("#sf-rr-form-slot").html(renderRequestForm(order, "return"));
			bindRequestForm(order, "return");
		});
		$("#sf-check-payos").on("click", function () {
			frappe.call({
				method: "omni_retail.payments.payos.sync_payment_status",
				type: "POST",
				freeze: true,
				freeze_message: "Đang kiểm tra giao dịch trên payOS...",
				args: { sales_order: order.name, contact: $("#sf-track-contact").val().trim() },
			}).then((r) => {
					if (r.message && r.message.paid) {
						frappe.show_alert({ message: "Đã xác nhận thanh toán thành công từ payOS!", indicator: "green" });
						lookupOrder();
					} else {
						frappe.show_alert({ message: "Chưa nhận được tiền trên payOS. Vui lòng đợi vài giây rồi kiểm tra lại.", indicator: "orange" });
					}
				});
			});
		startPayosPolling(order);
	}

	function lookupOrder() {
		const orderName = $("#sf-track-order").val().trim();
		const contact = $("#sf-track-contact").val().trim();
		const loggedIn = $("#sf-track-form").attr("data-logged-in") === "1";
		if (!orderName || (!contact && !loggedIn)) return;
		frappe.call({
			method: "omni_retail.storefront.lookup_order",
			type: "POST",
			args: { order_name: orderName, contact },
			freeze: true,
			freeze_message: "Đang tra cứu đơn hàng...",
		}).then((response) => renderTracking(response.message));
	}

	function initTracking() {
		const form = $("#sf-track-form");
		if (!form.length) return;
		try {
			const orderName = new URLSearchParams(window.location.search).get("order");
			const lastContact = sessionStorage.getItem("omni_order_contact");
			const loggedIn = form.attr("data-logged-in") === "1";
			if (orderName) $("#sf-track-order").val(orderName);
			if (lastContact) {
				$("#sf-track-contact").val(lastContact);
				sessionStorage.removeItem("omni_order_contact");
			}
			if (orderName && (lastContact || loggedIn)) lookupOrder();
		} catch (error) {
			console.warn("Could not restore temporary order lookup.", error);
		}
		form.on("submit", function (event) {
			event.preventDefault();
			lookupOrder();
		});
	}

	function initNavUI() {
		const $acctBtn = $("#sf-account-toggle");
		const $acctMenu = $("#sf-account-dropdown");
		if ($acctBtn.length && $acctMenu.length) {
			$acctBtn.on("click", function (e) {
				e.stopPropagation();
				const opening = $acctMenu.prop("hidden");
				$acctMenu.prop("hidden", !opening);
				$acctBtn.attr("aria-expanded", opening ? "true" : "false");
			});
			$(document).on("click", function (e) {
				if (!$(e.target).closest(".sf-account-menu").length) {
					$acctMenu.prop("hidden", true);
					$acctBtn.attr("aria-expanded", "false");
				}
			});
		}

		const $mobileBtn = $("#sf-mobile-menu-toggle");
		const $mobileDrawer = $("#sf-mobile-drawer");
		if ($mobileBtn.length && $mobileDrawer.length) {
			$mobileBtn.on("click", function () {
				const opening = $mobileDrawer.prop("hidden");
				$mobileDrawer.prop("hidden", !opening);
				$mobileBtn.attr("aria-expanded", opening ? "true" : "false");
			});
		}

		$(document).on("click", ".sf-nav-offer-link", function (e) {
			const target = document.getElementById("uu-dai");
			if (target && (window.location.pathname === "/" || window.location.pathname === "/index")) {
				e.preventDefault();
				if ($mobileDrawer.length) $mobileDrawer.prop("hidden", true);
				target.scrollIntoView({ behavior: "smooth", block: "center" });
			}
		});
	}

	function initHeroCarousel() {
		const $banner = $(".sf-hero-banner");
		const $slides = $(".sf-hero-slide");
		const $dots = $(".sf-hero-dot");
		if (!$banner.length || $slides.length <= 1) return;

		let current = 0;
		let timer = null;

		function goTo(index) {
			current = (index + $slides.length) % $slides.length;
			$slides.each(function (i) {
				const active = i === current;
				$(this).prop("hidden", !active).toggleClass("is-active", active);
			});
			$dots.each(function (i) {
				const active = i === current;
				$(this).toggleClass("is-active", active).attr("aria-selected", active ? "true" : "false");
			});
		}

		function startAuto() {
			if (timer) clearInterval(timer);
			timer = setInterval(() => goTo(current + 1), 7000);
		}

		$dots.on("click", function () {
			goTo(Number($(this).data("slide-to")) || 0);
			startAuto();
		});

		$banner.on("mouseenter focusin", () => timer && clearInterval(timer));
		$banner.on("mouseleave focusout", startAuto);
		startAuto();
	}

	function initWishlist() {
		const STORAGE_KEY = "modaura_wishlist";
		const isLoggedIn = Boolean(window.frappe && frappe.session && frappe.session.user && frappe.session.user !== "Guest");
		let saved = [];
		try {
			saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || "[]");
			if (!Array.isArray(saved)) saved = [];
		} catch (e) {
			saved = [];
		}

		function syncButtons() {
			$(".sf-wish-btn").each(function () {
				const code = String($(this).data("item") || "");
				const active = saved.includes(code);
				$(this).toggleClass("is-active", active).attr("aria-pressed", active ? "true" : "false");
			});
		}

		syncButtons();
		if (isLoggedIn && $(".sf-wish-btn").length) {
			frappe.call({ method: "omni_retail.account.get_wishlist_codes", silent: true }).then((r) => {
				if (r && Array.isArray(r.message)) {
					saved = r.message;
					syncButtons();
				}
			}).catch(() => {});
		}

		$(document).on("click", ".sf-wish-btn", function (e) {
			e.preventDefault();
			e.stopPropagation();
			const code = String($(this).data("item") || "");
			if (!code) return;
			if (isLoggedIn) {
				frappe.call({
					method: "omni_retail.account.toggle_wishlist_item",
					type: "POST",
					args: { item_code: code },
				}).then((r) => {
					const res = (r && r.message) || {};
					if (Array.isArray(res.codes)) {
						saved = res.codes;
						syncButtons();
					}
				});
				return;
			}
			if (saved.includes(code)) {
				saved = saved.filter((x) => x !== code);
			} else {
				saved.push(code);
			}
			try {
				localStorage.setItem(STORAGE_KEY, JSON.stringify(saved));
			} catch (err) {
				console.warn("Could not persist wishlist", err);
			}
			syncButtons();
		});
	}

	function initStorefrontModals() {
		const $infoBackdrop = $("#sf-info-modal");
		const $infoTitle = $("#sf-info-modal-title");
		const $infoBody = $("#sf-info-modal-body");

		function readEmbeddedStores() {
			const el = document.getElementById("sf-stores-data");
			if (!el) return null;
			try {
				return JSON.parse(el.textContent || "[]");
			} catch (e) {
				return null;
			}
		}

		function getStoresPromise() {
			const cached = readEmbeddedStores();
			if (cached && cached.length) return Promise.resolve(cached);
			return frappe.call("omni_retail.storefront.get_store_locations").then((r) => (r && r.message) || []);
		}

		function renderStoresHtml(stores) {
			if (!stores.length) {
				return '<p class="sf-muted">Đang cập nhật danh sách cửa hàng.</p>';
			}
			return stores
				.map(
					(st) => `<div class="sf-info-card">
						<strong>${esc(st.store_name)}</strong>
						<p>${esc(st.address || "")}</p>
						${st.phone ? `<a href="tel:${esc(st.phone)}">Hotline: ${esc(st.phone)}</a>` : ""}
					</div>`
				)
				.join("");
		}

		$(document).on("click", "[data-sf-modal]", function (e) {
			e.preventDefault();
			if (!$infoBackdrop.length) return;
			const kind = $(this).data("sf-modal");
			if (kind === "policy") {
				$infoTitle.text("Chính sách MODAURA");
				$infoBody.html(`
					<div class="sf-info-card">
						<strong>Đổi trả & Hoàn tiền trong 7 ngày</strong>
						<p>Hỗ trợ đổi trả trực tiếp tại chi nhánh (BORIS) hoặc gửi hoàn về Kho trung tâm khi sản phẩm còn nguyên tem mác.</p>
					</div>
					<div class="sf-info-card">
						<strong>Giao hàng & Nhận tại cửa hàng (BOPIS)</strong>
						<p>Giao tận nơi toàn quốc hoặc đặt online và nhận ngay tại chi nhánh còn tồn kho.</p>
					</div>
					<div class="sf-info-card">
						<strong>Thanh toán linh hoạt</strong>
						<p>Hỗ trợ COD khi nhận hàng và chuyển khoản trực tuyến VietQR / payOS bảo mật.</p>
						<a href="/track">Tra cứu & Yêu cầu hỗ trợ đơn hàng →</a>
					</div>
				`);
				$infoBackdrop.prop("hidden", false);
			} else if (kind === "contact") {
				$infoTitle.text("Liên hệ MODAURA");
				$infoBody.html('<p class="sf-muted">Đang tải thông tin chi nhánh...</p>');
				$infoBackdrop.prop("hidden", false);
				getStoresPromise().then((stores) => {
					$infoBody.html(
						renderStoresHtml(stores) +
							'<div class="sf-info-card"><strong>Hỗ trợ đơn hàng</strong><p>Theo dõi tiến trình, hủy đơn hoặc gửi yêu cầu hoàn trả trực tuyến.</p><a href="/track">Mở trang Theo dõi đơn →</a></div>'
					);
				});
			} else if (kind === "stores") {
				$infoTitle.text("Hệ thống cửa hàng MODAURA");
				$infoBody.html('<p class="sf-muted">Đang tải danh sách cửa hàng...</p>');
				$infoBackdrop.prop("hidden", false);
				getStoresPromise().then((stores) => {
					$infoBody.html(renderStoresHtml(stores));
				});
			}
		});

		$(document).on("click", "#sf-info-modal-close", () => $infoBackdrop.prop("hidden", true));
		$(document).on("click", "#sf-info-modal", function (e) {
			if (e.target === this) $infoBackdrop.prop("hidden", true);
		});

		const $offersBackdrop = $("#sf-offers-modal");
		$(document).on("click", "#sf-open-offers-modal", () => $offersBackdrop.prop("hidden", false));
		$(document).on("click", "#sf-offers-modal-close", () => $offersBackdrop.prop("hidden", true));
		$(document).on("click", "#sf-offers-modal", function (e) {
			if (e.target === this) $offersBackdrop.prop("hidden", true);
		});

		$(document).on("click", ".sf-copy-coupon-btn", function () {
			const code = String($(this).data("coupon") || "");
			if (!code) return;
			const $small = $(this).find("small");
			const done = () => {
				$small.text("Đã chép!");
				frappe.show_alert({ message: `Đã sao chép mã ${code}`, indicator: "green" });
				setTimeout(() => $small.text("Sao chép"), 2000);
			};
			if (navigator.clipboard && navigator.clipboard.writeText) {
				navigator.clipboard.writeText(code).then(done).catch(done);
			} else {
				const tmp = document.createElement("textarea");
				tmp.value = code;
				document.body.appendChild(tmp);
				tmp.select();
				try { document.execCommand("copy"); } catch (err) {}
				document.body.removeChild(tmp);
				done();
			}
		});

		$(document).on("keydown", function (e) {
			if (e.key === "Escape") {
				$("#sf-account-dropdown").prop("hidden", true);
				$("#sf-account-toggle").attr("aria-expanded", "false");
				$("#sf-info-modal, #sf-offers-modal, #sf-qa-backdrop, #sf-cart-drawer-backdrop").prop("hidden", true);
			}
		});
	}

	frappe.ready(function () {
		initNavUI();
		initHeroCarousel();
		initWishlist();
		initStorefrontModals();
		initCartUI();
		initProduct();
		initCheckout();
		initTracking();
	});
})();
