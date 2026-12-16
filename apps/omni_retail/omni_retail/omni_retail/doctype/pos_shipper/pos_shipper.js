frappe.ui.form.on("POS Shipper", {
	refresh(frm) {
		if (!frm.is_new() && frm.doc.shipper_user) {
			frm.add_custom_button(__("Xem đơn đang giao"), () => {
				frappe.set_route("List", "Sales Order", {
					omni_is_online: 1,
					omni_shipper: frm.doc.shipper_user,
					omni_status: "Đang giao hàng",
				});
			});
			frm.add_custom_button(__("Phiếu đối soát COD"), () => {
				frappe.set_route("List", "COD Remittance", {
					shipper: frm.doc.shipper_user,
				});
			});
		}
	},
});
