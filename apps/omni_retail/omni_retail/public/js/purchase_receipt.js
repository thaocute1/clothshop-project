frappe.ui.form.on("Purchase Receipt", {
	refresh(frm) {
		if (frm.doc.docstatus !== 1) return;
		frm.add_custom_button(__("Phân bổ lô hàng về các POS"), () => {
			frappe.call({
				method: "omni_retail.omni_retail.doctype.transfer_plan.transfer_plan.create_transfer_plan",
				args: { source_purchase_receipt: frm.doc.name },
				freeze: true,
				freeze_message: __("Đang tính nhu cầu và phân bổ lô hàng..."),
			}).then((response) => {
				if (!response.message) return;
				frappe.show_alert({
					message: __("Đã tạo Transfer Plan {0}", [response.message]),
					indicator: "green",
				});
				frappe.set_route("Form", "Transfer Plan", response.message);
			});
		}, __("Omni Retail"));
	},
});
