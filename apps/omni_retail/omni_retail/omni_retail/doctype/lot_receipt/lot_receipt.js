frappe.ui.form.on("Lot Receipt", {
	setup(frm) {
		frm.set_query("warehouse", () => ({filters: {company: frm.doc.company, is_group: 0, disabled: 0}}));
		frm.set_query("item_template", () => ({filters: {has_variants: 1, disabled: 0}}));
		frm.set_query("item_code", "items", () => ({filters: {has_variants: 0, disabled: 0, is_stock_item: 1, is_purchase_item: 1}}));
	},
	onload(frm) {
		if (frm.is_new() && !frm.doc.company) frm.set_value("company", frappe.defaults.get_user_default("Company"));
	},
	refresh(frm) {
		frm.set_intro("Nhập số lượng thực nhận theo từng mã SP / màu / size. Chỉ khi xác nhận (Submit), hệ thống mới tạo phiếu nhập kho và cộng tồn.");
		if (frm.doc.purchase_receipt) {
			frm.add_custom_button(__("Phiếu nhập kho"), () => frappe.set_route("Form", "Purchase Receipt", frm.doc.purchase_receipt));
		}
	},
	async load_variants(frm) {
		if (frm.doc.docstatus !== 0) return;
		if (!frm.doc.item_template) return frappe.msgprint(__("Vui lòng chọn mẫu sản phẩm."));
		const {message: variants} = await frappe.call({
			method: "omni_retail.omni_retail.doctype.lot_receipt.lot_receipt.get_variants",
			args: {item_template: frm.doc.item_template}, freeze: true,
		});
		const existing = new Set((frm.doc.items || []).map(row => row.item_code));
		for (const item of variants || []) {
			if (!existing.has(item.name)) frm.add_child("items", {item_code: item.name, item_name: item.item_name, qty: 0, rate: 0});
		}
		frm.refresh_field("items");
		frappe.msgprint(__("Đã tải mã SP. Nhập số lượng, đơn giá và xóa những dòng không nhận hàng."));
	},
});
