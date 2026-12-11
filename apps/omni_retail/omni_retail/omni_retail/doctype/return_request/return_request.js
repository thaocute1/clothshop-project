frappe.ui.form.on("Return Request", {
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
					frappe.prompt(
						[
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
						(v) => {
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
								frappe.show_alert({ message: "Đã hoàn tiền thành công!", indicator: "green" });
								frm.reload_doc();
							});
						},
						"Xác nhận hoàn tiền cho khách",
						"Tạo phiếu chi & Hoàn tất"
					);
				},
				"Xử lý yêu cầu"
			);
		}
	},
});
