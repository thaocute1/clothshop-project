frappe.ui.form.on("Return Request", {
	sales_order(frm) {
		if (!frm.doc.sales_order || frm.doc.request_type !== "Trả hàng hoàn tiền") return;
		frappe.call({
			method: "omni_retail.omni_retail.doctype.return_request.return_request.get_sales_order_returnable_items",
			args: {
				sales_order: frm.doc.sales_order,
				exclude_return_request: frm.doc.name || "",
			},
		}).then((r) => {
			const items = r.message || [];
			frm.clear_table("items");
			let total = 0;
			items.forEach((it) => {
				if ((it.returnable_qty || 0) <= 0) return;
				const row = frm.add_child("items");
				row.item_code = it.item_code;
				row.item_name = it.item_name;
				row.purchased_qty = it.purchased_qty;
				row.return_qty = it.returnable_qty;
				row.rate = it.rate;
				row.amount = flt(it.returnable_qty) * flt(it.rate);
				total += row.amount;
			});
			frm.refresh_field("items");
			frm.set_value("refund_amount", total);
		});
	},

	refresh(frm) {
		if (frm.is_new()) return;

		const roles = frappe.user_roles || [];
		const is_manager = roles.includes("Quản lý điểm bán lẻ") || roles.includes("System Manager") || frappe.session.user === "Administrator";
		const can_receive = is_manager || roles.includes("Nhân viên bán hàng") || roles.includes("Quản lý kho");

		// Banner trạng thái trực quan
		const bannerColors = {
			"Chờ duyệt": "orange",
			"Chờ shipper lấy hàng hoàn": "blue",
			"Shipper đang lấy hàng hoàn": "blue",
			"Chờ nhận hàng hoàn": "blue",
			"Chờ hoàn tiền": "purple",
			"Đã hoàn tiền": "green",
			"Đã hủy đơn": "green",
			"Từ chối": "red",
		};
		frm.page.set_indicator(frm.doc.status, bannerColors[frm.doc.status] || "gray");

		if (frm.doc.status === "Chờ duyệt" && is_manager) {
			frm.add_custom_button(
				"Duyệt yêu cầu",
				() => {
					frappe.prompt(
						[{ fieldname: "note", fieldtype: "Small Text", label: "Ghi chú duyệt (tùy chọn)" }],
						(v) => {
							frappe.call({
								method: "omni_retail.omni_retail.doctype.return_request.return_request.approve_request",
								args: { name: frm.doc.name, note: v.note },
								freeze: true,
								freeze_message: "Đang duyệt yêu cầu...",
							}).then(() => {
								frappe.show_alert({ message: "Đã duyệt yêu cầu.", indicator: "green" });
								frm.reload_doc();
							});
						},
						"Duyệt yêu cầu",
						"Xác nhận duyệt"
					);
				},
				"Xử lý yêu cầu"
			);

			frm.add_custom_button(
				"Từ chối",
				() => {
					frappe.prompt(
						[{ fieldname: "note", fieldtype: "Small Text", label: "Lý do từ chối", reqd: 1 }],
						(v) => {
							frappe.call({
								method: "omni_retail.omni_retail.doctype.return_request.return_request.reject_request",
								args: { name: frm.doc.name, note: v.note },
								freeze: true,
							}).then(() => {
								frappe.show_alert({ message: "Đã từ chối yêu cầu.", indicator: "orange" });
								frm.reload_doc();
							});
						},
						"Từ chối yêu cầu",
						"Xác nhận từ chối"
					);
				},
				"Xử lý yêu cầu"
			);
		}

		if (frm.doc.status === "Chờ nhận hàng hoàn" && can_receive) {
			const label =
				frm.doc.return_method === "Trả tại chi nhánh (BORIS)"
					? "Xác nhận đã nhận hàng tại chi nhánh (BORIS)"
					: "Xác nhận đã nhận hàng hoàn tại kho";
			frm.add_custom_button(
				label,
				() => {
					frappe.prompt(
						[{ fieldname: "note", fieldtype: "Small Text", label: "Tình trạng hàng hoàn (tùy chọn)" }],
						(v) => {
							frappe.call({
								method: "omni_retail.omni_retail.doctype.return_request.return_request.confirm_goods_received",
								args: { name: frm.doc.name, note: v.note },
								freeze: true,
								freeze_message: "Đang nhập lại kho & tạo Credit Note...",
							}).then(() => {
								frappe.show_alert({ message: "Đã nhập lại kho và chuyển sang Chờ hoàn tiền.", indicator: "green" });
								frm.reload_doc();
							});
						},
						label,
						"Xác nhận đã nhận hàng"
					);
				},
				"Xử lý yêu cầu"
			);
		}

		if (frm.doc.status === "Chờ hoàn tiền" && is_manager) {
			frm.add_custom_button(
				"Xác nhận đã hoàn tiền",
				() => {
					const defaultMethod = frm.doc.refund_method && frm.doc.refund_method !== "Không cần hoàn tiền"
						? frm.doc.refund_method
						: "Chuyển khoản ngân hàng";

					frappe.call({
						method: "omni_retail.omni_retail.doctype.return_request.return_request.get_refund_qr",
						args: { name: frm.doc.name },
					}).then((r) => {
						const info = (r && r.message) || {};
						const qrHtml = info.qr_url
							? `<div style="text-align:center;padding:10px;background:#fbf9f5;border:1px solid #e6e0d6;border-radius:10px;margin-bottom:10px;">
								<div style="font-weight:700;color:#243746;margin-bottom:6px;">Quét mã VietQR để chuyển khoản hoàn tiền cho khách</div>
								<img src="${frappe.utils.escape_html(info.qr_url)}" style="max-width:240px;width:100%;border-radius:8px;margin:0 auto;display:block;">
								<div style="font-size:12.5px;margin-top:6px;color:#3c4a57;">
									<b>${frappe.utils.escape_html(info.bank_name || "")}</b> · <code>${frappe.utils.escape_html(info.bank_account_no || "")}</code> · ${frappe.utils.escape_html(info.bank_account_name || "")}<br>
									Số tiền: <b style="color:#d65b45">${format_currency(info.amount || 0, "VND", 0)}</b> · Nội dung: <code>${frappe.utils.escape_html(info.memo || "")}</code>
								</div>
							</div>`
							: "";

						const d = new frappe.ui.Dialog({
							title: "Xác nhận hoàn tiền cho khách (payOS / Chuyển khoản)",
							fields: [
								...(qrHtml ? [{ fieldname: "qr_preview", fieldtype: "HTML", options: qrHtml }] : []),
								{
									fieldname: "refund_method",
									fieldtype: "Select",
									label: "Hình thức chi hoàn tiền",
									options: "Chuyển khoản ngân hàng\nTiền mặt tại chi nhánh",
									default: defaultMethod,
									reqd: 1,
								},
								{
									fieldname: "refund_reference",
									fieldtype: "Data",
									label: "Mã giao dịch ngân hàng / số phiếu chi",
									description: "Bắt buộc nếu hoàn bằng chuyển khoản.",
								},
							],
							primary_action_label: "Tạo phiếu chi & Hoàn tất",
							primary_action(v) {
								frappe.call({
									method: "omni_retail.omni_retail.doctype.return_request.return_request.confirm_refund",
									args: {
										name: frm.doc.name,
										refund_method: v.refund_method,
										refund_reference: v.refund_reference,
									},
									freeze: true,
									freeze_message: "Đang tạo phiếu chi hoàn tiền (Payment Entry)...",
								}).then(() => {
									d.hide();
									frappe.show_alert({ message: "Đã hoàn tiền thành công!", indicator: "green" });
									frm.reload_doc();
								});
							},
						});
						d.show();
					});
				},
				"Xử lý yêu cầu"
			);
		}
	},
});

frappe.ui.form.on("Return Request Item", {
	return_qty(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		const amt = flt(row.return_qty) * flt(row.rate);
		frappe.model.set_value(cdt, cdn, "amount", amt);
		const total = (frm.doc.items || []).reduce((acc, r) => acc + flt(r.return_qty) * flt(r.rate), 0);
		frm.set_value("refund_amount", total);
	},
});
