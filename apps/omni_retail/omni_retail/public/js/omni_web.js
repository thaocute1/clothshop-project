// omni_retail – mở rộng Webshop: (1) checkout chọn hình thức nhận hàng/thanh toán, (2) theo dõi đơn online
(function () {
	if (!window.frappe || !frappe.ready) return;
	document.addEventListener("click", function (event) {
		const button = event.target.closest("[data-omni-logout]");
		if (!button || button.disabled) return;
		button.disabled = true;
		button.textContent = "Đang đăng xuất…";
		frappe.call({
			method: "logout",
			type: "POST",
			callback: function () {
				window.location.replace("/login");
			},
			error: function () {
				frappe.msgprint("Không thể đăng xuất. Vui lòng thử lại.");
			},
			always: function () {
				button.disabled = false;
				button.textContent = "Đăng xuất";
			},
		});
	});
	const TRANSFER = "Chuyển khoản";
	const esc = (s) => $("<div>").text(s == null ? "" : s).html();

	// Chuyển từ giỏ Webshop sang trang thanh toán một bước của ClothShop.
	function init_checkout() {
		const $btn = $(".btn-place-order");
		if (!$btn.length) return;
		$btn.text("Tiếp tục thanh toán");
		document.addEventListener(
			"click",
			function (e) {
				const btn = e.target.closest && e.target.closest(".btn-place-order");
				if (!btn) return;
				e.preventDefault();
				e.stopImmediatePropagation();
				window.location.href = "/checkout";
			},
			true
		);
	}

	// ------------------------------------------------------------------ theo dõi đơn
	function fmt_time(s) {
		const d = new Date((s || "").replace(" ", "T"));
		return isNaN(d) ? s : d.toLocaleString("vi-VN", { dateStyle: "short", timeStyle: "short" });
	}

	function render_tracking(t) {
		const statusTones = {
			"Chờ xác nhận": "waiting",
			"Đang xử lý": "processing",
			"Sẵn sàng giao hàng": "processing",
			"Sẵn sàng nhận tại điểm bán": "processing",
			"Đang giao hàng": "processing",
			"Thành công": "success",
			"Giao thất bại": "failed",
			"Đã trả hàng": "failed",
			"Đã hủy": "cancelled",
		};
		const tone = statusTones[t.status] || "waiting";
		const idx = t.steps.indexOf(t.status);
		const steps = t.steps
			.map((s, i) => {
				const done = idx >= 0 && i <= idx;
				const color = t.status === "Thành công" ? "is-success" : "is-processing";
				return `<div class="omni-step ${done ? `done ${color}` : ""}">${esc(s)}</div>`;
			})
			.join("");
		const logs = (t.logs || [])
			.slice()
			.reverse()
			.map((l) => `<li class="omni-status--${statusTones[l.to_status] || "waiting"}"><time>${esc(fmt_time(l.log_time))}</time><b>${esc(l.to_status)}</b><span>${esc(l.note || "")}</span></li>`)
			.join("");
		const can_cancel = (t.actions || []).includes("Đã hủy");
		const meta = [
			esc(t.delivery_method) + (t.store ? ": <b>" + esc(t.store.store_name) + "</b> – " + esc(t.store.address || "") : ""),
			esc(t.payment_method) + (t.payment_confirmed ? " (đã thanh toán)" : ""),
			t.shipper ? "Shipper: " + esc(t.shipper) : "",
			t.refund_required ? "<b>Đơn sẽ được hoàn tiền</b>" : "",
		]
			.filter(Boolean)
			.join(" · ");
		const paymentQr =
			t.payment_method === TRANSFER && !t.payment_confirmed && (t.vietqr_url || t.payos_checkout_url)
				? `<div class="omni-note" style="text-align:center">
					<b>Quét mã QR PayOS để thanh toán</b><br>
					${t.vietqr_url ? `<img src="${esc(t.vietqr_url)}" alt="Mã QR PayOS cho đơn ${esc(t.name)}" style="display:block;width:100%;max-width:260px;height:auto;margin:12px auto">` : ""}
					<div>Số tiền: <b>${Math.round(Number(t.payment_amount) || 0).toLocaleString("vi-VN", { maximumFractionDigits: 0 })} đ</b></div>
					<div>Nội dung chuyển khoản: <code>${esc(t.payment_content || t.name)}</code></div>
					${t.payos_checkout_url ? `<div style="margin-top:10px"><a class="btn btn-sm btn-primary" href="${esc(t.payos_checkout_url)}" target="_blank" rel="noopener">Mở cổng thanh toán PayOS →</a></div>` : ""}
				</div>`
				: "";
		return `<div class="omni-track">
			<div class="omni-track-head">
				<div class="omni-track-status omni-status--${tone}">${esc(t.status)}</div>
				${can_cancel ? '<button class="btn btn-sm btn-danger omni-cancel">Hủy đơn hàng</button>' : ""}
			</div>
			<div class="omni-steps">${steps}</div>
			<div class="omni-track-meta">${meta}</div>
			${paymentQr}
			${t.bank_transfer_info ? `<div class="omni-checkout" style="border:0;margin:0;padding:0"><div class="omni-note"><b>Thông tin chuyển khoản:</b> ${esc(t.bank_transfer_info)}</div></div>` : ""}
			${t.payment_setup_required ? '<div class="omni-warn">Thông tin chuyển khoản chưa được cấu hình. Vui lòng liên hệ cửa hàng trước khi thanh toán.</div>' : ""}
			<ul>${logs}</ul>
		</div>`;
	}

	function init_tracking() {
		const m = window.location.pathname.match(/^\/orders\/(.+)$/);
		if (!m) return;
		const name = decodeURIComponent(m[1]);
		frappe.call({ method: "omni_retail.orders.api.get_order_tracking", args: { sales_order: name } }).then((r) => {
			const t = r.message;
			if (!t) return;
			$(".omni-track").remove();
			const $target = $(".page_content").first().length ? $(".page_content").first() : $("main").first();
			$target.prepend(render_tracking(t));
			$(".omni-cancel").on("click", function () {
				frappe.confirm("Bạn chắc chắn muốn hủy đơn hàng này?", () => {
					frappe.call({
						method: "omni_retail.orders.api.cancel_my_order",
						args: { sales_order: name },
						freeze: true,
					}).then(() => window.location.reload());
				});
			});
		});
	}

	frappe.ready(function () {
		if (window.location.pathname === "/cart") init_checkout();
		init_tracking();
	});
})();
