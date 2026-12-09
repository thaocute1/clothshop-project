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
				window.location.href = "/checkout";
			});
		});
	}

	let checkoutData;

	function renderCheckout() {
		if (!checkoutData) return;
		const items = checkoutData.items || [];
		$("#sf-cart-lines").html(
			items.length
				? items.map((item) => `<div class="sf-cart-line"><span>${esc(item.item_name)} × ${esc(item.qty)}</span><span>${money(item.amount)}</span></div>`).join("")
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
			.text(options.bank_transfer_info ? options.bank_transfer_info + " · Mã VietQR sẽ hiển thị sau khi đặt hàng." : "Thông tin VietQR chưa được cấu hình.")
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
				method: "webshop.webshop.shopping_cart.cart.apply_coupon_code",
				type: "POST",
				args: { applied_code: code, applied_referral_sales_partner: "" },
				btn: this,
			}).then(() => {
				$("#sf-coupon-message").text("Đã áp dụng mã ưu đãi.");
				loadCheckout();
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
		const qr = order.vietqr_url
			? `<section class="sf-panel"><h2>Thanh toán VietQR</h2><img class="sf-track-qr" src="${esc(order.vietqr_url)}" alt="Mã VietQR cho đơn ${esc(order.name)}"><p>Số tiền: <b>${money(order.payment_amount)}</b></p><p>Nội dung chuyển khoản: <code>${esc(order.payment_content)}</code></p></section>`
			: order.payment_setup_required
				? '<p class="sf-inline-note">Thông tin VietQR chưa được cấu hình. Vui lòng liên hệ cửa hàng.</p>'
				: "";
		$("#sf-track-result").html(
			`<article class="sf-track-card"><p class="sf-eyebrow">MÃ ĐƠN ${esc(order.name)}</p><h2><span class="sf-track-status ${tone[order.status] || ""}">${esc(order.status)}</span></h2><p>${esc(order.delivery_method)} · ${esc(order.payment_method)}${order.payment_confirmed ? " · Đã thanh toán" : ""}</p>${order.store ? `<p>${esc(order.store.store_name)} · ${esc(order.store.address || "")}</p>` : ""}<ol class="sf-track-timeline">${logs || "<li>Chưa có cập nhật trạng thái.</li>"}</ol>${qr}${order.can_cancel ? '<button class="sf-button sf-button-secondary" id="sf-cancel-order" type="button">Hủy đơn hàng</button>' : ""}</article>`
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
	}

	function lookupOrder() {
		const orderName = $("#sf-track-order").val().trim();
		const contact = $("#sf-track-contact").val().trim();
		if (!orderName || !contact) return;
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
			if (orderName) $("#sf-track-order").val(orderName);
			if (lastContact) {
				$("#sf-track-contact").val(lastContact);
				sessionStorage.removeItem("omni_order_contact");
			}
			if (orderName && lastContact) lookupOrder();
		} catch (error) {
			console.warn("Could not restore temporary order lookup.", error);
		}
		form.on("submit", function (event) {
			event.preventDefault();
			lookupOrder();
		});
	}

	frappe.ready(function () {
		initProduct();
		initCheckout();
		initTracking();
	});
})();
