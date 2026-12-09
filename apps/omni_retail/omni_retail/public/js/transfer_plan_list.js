frappe.provide("omni_retail.transfer_plan");

omni_retail.transfer_plan.create_suggestion = function () {
	return frappe
		.call({
			method: "omni_retail.omni_retail.doctype.transfer_plan.transfer_plan.create_transfer_plan",
			freeze: true,
			freeze_message: "Đang phân tích doanh số và tồn kho...",
		})
		.then((r) => {
			if (r.message) frappe.set_route("Form", "Transfer Plan", r.message);
		});
};

frappe.listview_settings["Transfer Plan"] = {
	onload(listview) {
		listview.page.add_inner_button("Tạo đề xuất chuyển hàng", () =>
			omni_retail.transfer_plan.create_suggestion()
		);
	},
};
