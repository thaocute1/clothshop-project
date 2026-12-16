// Nút xử lý + tiến trình cho đơn online (omni_retail)
(() => {
	const STATUS_COLORS = {
		"Chờ xác nhận": "gray",
		"Đang xử lý": "blue",
		"Sẵn sàng giao hàng": "blue",
		"Sẵn sàng nhận tại điểm bán": "blue",
		"Đang giao hàng": "blue",
		"Thành công": "green",
		"Giao thất bại": "orange",
		"Đã trả hàng": "orange",
		"Đã hủy": "red",
	};
	const STATUS_TONES = {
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
	const LABELS = {
		"Đang xử lý": "Xác nhận đơn",
		"Sẵn sàng giao hàng": "Sẵn sàng giao hàng",
		"Sẵn sàng nhận tại điểm bán": "Sẵn sàng cho khách đến nhận",
		"Đang giao hàng": "Shipper nhận hàng đi giao",
		"Thành công": "Hoàn tất (khách đã nhận hàng)",
		"Giao thất bại": "Giao thất bại",
		"Đã hủy": "Hủy đơn",
		"Đã trả hàng": "Khách trả hàng / hoàn tiền",
	};
	const NEED_NOTE = ["Giao thất bại", "Đã hủy", "Đã trả hàng"];

	frappe.listview_settings["Sales Order"] = {
		add_fields: ["omni_is_online", "omni_status"],
		get_indicator(doc) {
			if (!doc.omni_is_online || !doc.omni_status) return;
			const color = STATUS_COLORS[doc.omni_status] || "gray";
			return [doc.omni_status, color, `omni_status,=,${doc.omni_status}`];
		},
	};

	function do_transition(frm, to_status, note) {
		frappe.call({
			method: "omni_retail.orders.api.transition",
			args: { sales_order: frm.doc.name, to_status, note },
			freeze: true,
			freeze_message: "Đang xử lý...",
		}).then(() => {
			frappe.show_alert({ message: `Đơn chuyển sang: ${to_status}`, indicator: "green" });
			frm.reload_doc();
		});
	}

	function render_progress(frm, t) {
		const idx = t.steps.indexOf(t.status);
		const off_track = idx < 0;
		const steps = t.steps
			.map((s, i) => {
				const done = !off_track && i <= idx;
				const color = done
					? t.status === "Thành công"
						? "var(--brand-status-success, #24844f)"
						: "var(--brand-status-processing, #2874b8)"
					: "var(--gray-400, #ccc)";
				return `<div style="flex:1;text-align:center;font-size:12px;">
					<div style="height:6px;border-radius:3px;background:${color};margin-bottom:6px;"></div>
					<span style="${done ? "font-weight:600" : "color:var(--text-muted)"}">${frappe.utils.escape_html(s)}</span></div>`;
			})
			.join('<div style="width:6px"></div>');
		const logs = (t.logs || [])
			.map(
				(l) => `<li class="omni-timeline-item omni-status--${STATUS_TONES[l.to_status] || "waiting"}">
					<span class="omni-timeline-dot" aria-hidden="true"></span>
					<div class="omni-timeline-entry">
						<div class="omni-timeline-heading">
							<b>${frappe.utils.escape_html(l.to_status || "")}</b>
							<time>${frappe.datetime.str_to_user(l.log_time)}</time>
						</div>
						${l.actor_name ? `<div class="text-muted small">${frappe.utils.escape_html(l.actor_name)}</div>` : ""}
						${l.note ? `<div class="omni-timeline-note">${frappe.utils.escape_html(l.note)}</div>` : ""}
					</div>
				</li>`
			)
			.join("") || '<li class="text-muted small">Chưa có lịch sử trạng thái.</li>';
		const badge = off_track
			? `<div class="mb-2"><span class="indicator-pill ${STATUS_COLORS[t.status] || "gray"}">${frappe.utils.escape_html(t.status)}</span></div>`
			: "";
		const pay = `<div class="text-muted small mt-2">${frappe.utils.escape_html(t.delivery_method || "")}${t.store ? " – " + frappe.utils.escape_html(t.store.store_name) : ""}
			· ${frappe.utils.escape_html(t.payment_method || "")} · ${t.payment_confirmed ? "Đã nhận thanh toán" : "Chưa thanh toán"}
			${t.shipper ? " · Shipper: " + frappe.utils.escape_html(t.shipper) : ""}
			${t.refund_required ? ' · <b class="text-danger">Cần hoàn tiền cho khách</b>' : ""}</div>`;
		const assigned = frm.doc.omni_assigned_store
			? `<div class="mt-1 small"><b>Chi nhánh điều phối:</b> <span class="indicator-pill blue">${frappe.utils.escape_html(frm.doc.omni_assigned_store)}</span>${frm.doc.omni_routing_reason ? " · " + frappe.utils.escape_html(frm.doc.omni_routing_reason) : ""}</div>`
			: "";
		const dispatchBadgeColor = t.shipper_dispatch_status === "Đã điều phối Shipper"
			? "green"
			: t.shipper_dispatch_status === "Chờ điều phối Shipper"
				? "orange"
				: "gray";
		const shipperDispatch = t.shipper_dispatch_status
			? `<div class="mt-1 small"><b>Điều phối Shipper:</b> <span class="indicator-pill ${dispatchBadgeColor}">${frappe.utils.escape_html(t.shipper_dispatch_status)}</span>${t.shipper_dispatch_note ? " · " + frappe.utils.escape_html(t.shipper_dispatch_note) : ""}</div>`
			: "";
		const rr = t.return_request
			? `<div class="mt-2 small"><b>Yêu cầu khách hàng (${frappe.utils.escape_html(t.return_request.request_type)}):</b>
				<a href="/app/return-request/${encodeURIComponent(t.return_request.name)}"><b>${frappe.utils.escape_html(t.return_request.name)}</b></a>
				· <span class="indicator-pill blue">${frappe.utils.escape_html(t.return_request.status)}</span>
				${t.return_request.return_method ? " · " + frappe.utils.escape_html(t.return_request.return_method) : ""}</div>`
			: "";
		const html = `${badge}<div class="omni-progress-steps">${steps}</div>${pay}${assigned}${shipperDispatch}${rr}
			<h6 class="omni-timeline-title">Lịch sử trạng thái</h6><ol class="omni-timeline">${logs}</ol>`;
		// chèn ngay đầu form (phía trên các tab) để luôn nhìn thấy
		$(frm.layout.wrapper).find(".omni-progress").remove();
		$(`<div class="omni-progress" style="padding:var(--padding-md) var(--padding-lg);border-bottom:1px solid var(--border-color)">
			<div class="text-muted small mb-2" style="font-weight:600;text-transform:uppercase;letter-spacing:.03em">Tiến trình đơn online</div>${html}</div>`)
			.prependTo(frm.layout.wrapper);
	}

	frappe.ui.form.on("Sales Order", {
		refresh(frm) {
			$(frm.layout.wrapper).find(".omni-progress").remove();
			if (!frm.doc.omni_is_online || frm.doc.docstatus === 0 || frm.is_new()) return;
			frappe.call("omni_retail.orders.api.get_order_tracking", { sales_order: frm.doc.name }).then((r) => {
				const t = r.message;
				if (!t) return;
				render_progress(frm, t);
				(t.actions || []).forEach((to_status) => {
					let label = LABELS[to_status] || to_status;
					if (t.status === "Giao thất bại" && to_status === "Sẵn sàng giao hàng") label = "Giao lại";
					frm.add_custom_button(
						label,
						() => {
							if (NEED_NOTE.includes(to_status)) {
								frappe.prompt(
									[{ fieldname: "note", fieldtype: "Small Text", label: "Lý do / ghi chú", reqd: 1 }],
									(v) => do_transition(frm, to_status, v.note),
									label,
									"Xác nhận"
								);
							} else {
								frappe.confirm(`${label}?`, () => do_transition(frm, to_status));
							}
						},
						"Xử lý đơn online"
					);
				});
				if (t.can_confirm_payment) {
					if (frm.doc.omni_payos_order_code) {
						frm.add_custom_button(
							"Kiểm tra thanh toán payOS",
							() => {
								frappe.call({
									method: "omni_retail.payments.payos.sync_payment_status",
									args: { sales_order: frm.doc.name },
									freeze: true,
									freeze_message: "Đang đồng bộ trạng thái payOS...",
								}).then((res) => {
									if (res.message && res.message.paid) {
										frappe.show_alert({ message: "Đã xác nhận thanh toán từ payOS!", indicator: "green" });
										frm.reload_doc();
									} else {
										frappe.show_alert({ message: "Đơn chưa được thanh toán trên payOS.", indicator: "orange" });
									}
								});
							},
							"Xử lý đơn online"
						);
					}
					frm.add_custom_button(
						"Xác nhận đã nhận chuyển khoản",
						() => {
							frappe.prompt(
								[{ fieldname: "reference", fieldtype: "Data", label: "Mã giao dịch ngân hàng" }],
								(v) => {
									frappe.call({
										method: "omni_retail.orders.api.confirm_payment",
										args: { sales_order: frm.doc.name, reference: v.reference },
										freeze: true,
									}).then(() => frm.reload_doc());
								},
								"Xác nhận thanh toán",
								"Xác nhận"
							);
						},
						"Xử lý đơn online"
					);
				}
				const can_simulate_payment =
					(frappe.session.user === "Administrator" || (frappe.user_roles || []).includes("System Manager")) &&
					frm.doc.omni_payment_method === "Chuyển khoản" &&
					!frm.doc.omni_payment_confirmed;
				if (can_simulate_payment) {
					frm.add_custom_button(
						"Giả lập webhook PayOS",
						() => {
							frappe.call({
								method: "omni_retail.payments.payos.simulate_payment_webhook",
								args: { so_name: frm.doc.name },
								freeze: true,
								freeze_message: "Đang giả lập xác nhận chuyển khoản PayOS...",
							}).then(() => {
								frappe.show_alert({ message: "Đã giả lập webhook PayOS.", indicator: "green" });
								frm.reload_doc();
							});
						},
						"Xử lý đơn online"
					);
				}
				if (
					window.omni_dispatch &&
					window.omni_dispatch.isDispatcher() &&
					!["Thành công", "Đã hủy", "Đã trả hàng"].includes(t.status)
				) {
					if (t.status !== "Đang giao hàng") {
						frm.add_custom_button(
							"Chia đơn về chi nhánh",
							() => window.omni_dispatch.openStoreRoutingDialog(frm.doc.name, () => frm.reload_doc()),
							"Điều phối & Giao vận"
						);
					}
					if (t.delivery_method === "Giao tại nhà") {
						if (frm.doc.omni_assigned_store && !frm.doc.omni_shipper) {
							frm.add_custom_button(
								"Tự động điều phối Shipper",
								() => {
									frappe.call({
										method: "omni_retail.orders.dispatch.auto_dispatch_shipper_for_order",
										args: { sales_order_name: frm.doc.name, system_auto: 0 },
										freeze: true,
										freeze_message: "Đang tìm Shipper khả dụng thuộc chi nhánh POS...",
									}).then((res) => {
										const d = res.message || {};
										frappe.show_alert({
											message: d.dispatched
												? `Đã tự động bàn giao cho Shipper ${d.shipper_name || d.shipper}.`
												: `Đưa vào hàng chờ thủ công: ${d.reason || ""}`,
											indicator: d.dispatched ? "green" : "orange",
										});
										frm.reload_doc();
									});
								},
								"Điều phối & Giao vận"
							);
						}
						frm.add_custom_button(
							"Phân giao Shipper",
							() => window.omni_dispatch.openShipperDispatchDialog(frm.doc.name, () => frm.reload_doc()),
							"Điều phối & Giao vận"
						);
					}
				}
				if ((t.actions || []).length || t.can_confirm_payment || can_simulate_payment) {
					frm.page.set_inner_btn_group_as_primary("Xử lý đơn online");
				}
			});
		},
	});
})();
