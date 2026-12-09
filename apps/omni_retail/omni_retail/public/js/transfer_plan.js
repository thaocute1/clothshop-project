frappe.ui.form.on("Transfer Plan", {
	refresh(frm) {
		if (!frm.is_new()) return;
		// Người dùng bấm "+ Mới" vẫn có lối tạo đề xuất tự động ngay trên form trống.
		frm.add_custom_button("Tạo đề xuất tự động", () => {
			frappe
				.call({
					method: "omni_retail.omni_retail.doctype.transfer_plan.transfer_plan.create_transfer_plan",
					freeze: true,
					freeze_message: "Đang phân tích doanh số và tồn kho...",
				})
				.then((r) => {
					if (r.message) frappe.set_route("Form", "Transfer Plan", r.message);
				});
		});
	},
});
