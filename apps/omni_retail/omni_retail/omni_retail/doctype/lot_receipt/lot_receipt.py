import math

import frappe
from frappe.model.document import Document
from frappe.utils import flt


class LotReceipt(Document):
	def validate(self):
		warehouse = frappe.get_doc("Warehouse", self.warehouse)
		if warehouse.is_group or warehouse.disabled or warehouse.company != self.company:
			frappe.throw("Kho nhận phải là kho đang hoạt động thuộc công ty đã chọn.")
		self.currency = frappe.get_cached_value("Company", self.company, "default_currency")
		if not self.items:
			frappe.throw("Vui lòng nhập ít nhất một mã SP.")
		seen = set()
		for row in self.items:
			item = frappe.get_doc("Item", row.item_code)
			if item.disabled or item.has_variants or not item.is_stock_item or not item.is_purchase_item:
				frappe.throw(f"Dòng {row.idx}: cần chọn mã SP mua hàng có quản lý tồn kho, không chọn mẫu cha.")
			if item.has_serial_no:
				frappe.throw(f"Dòng {row.idx}: sản phẩm quản lý serial cần nhập bằng Purchase Receipt.")
			if item.has_batch_no and not item.create_new_batch:
				frappe.throw(f"Dòng {row.idx}: bật tự tạo lô cho mã SP hoặc nhập bằng Purchase Receipt để chọn lô.")
			if row.item_code in seen:
				frappe.throw(f"Mã SP {row.item_code} bị trùng; hãy gộp số lượng vào một dòng.")
			seen.add(row.item_code)
			qty, rate = flt(row.qty), flt(row.rate)
			if not math.isfinite(qty) or not math.isfinite(rate) or qty <= 0 or rate < 0:
				frappe.throw(f"Dòng {row.idx}: số lượng phải lớn hơn 0 và đơn giá không được âm.")
			if frappe.get_cached_value("UOM", item.stock_uom, "must_be_whole_number") and qty != int(qty):
				frappe.throw(f"Dòng {row.idx}: đơn vị {item.stock_uom} yêu cầu số lượng nguyên.")
			row.item_name = item.item_name
			row.amount = qty * rate
		self.total_qty = sum(flt(row.qty) for row in self.items)
		self.total_amount = sum(flt(row.amount) for row in self.items)

	def on_submit(self):
		# The receipt and stock ledger are written in the same Frappe transaction.
		if self.purchase_receipt:
			frappe.throw("Lô hàng đã có phiếu nhập kho.")
		receipt = frappe.get_doc({
			"doctype": "Purchase Receipt",
			"supplier": self.supplier,
			"company": self.company,
			"posting_date": self.posting_date,
			"currency": self.currency,
			"omni_supplier_lot": self.supplier_lot,
			"conversion_rate": 1,
			"set_warehouse": self.warehouse,
			"remarks": f"Nhập hàng theo lô {self.name}\nMã lô NCC: {self.supplier_lot or ''}\n{self.remarks or ''}",
			"items": [{
				"item_code": row.item_code,
				"qty": row.qty,
				"rate": row.rate,
				"warehouse": self.warehouse,
				"uom": frappe.get_cached_value("Item", row.item_code, "stock_uom"),
				"conversion_factor": 1,
			} for row in self.items],
		})
		receipt.insert()
		receipt.submit()
		self.db_set("purchase_receipt", receipt.name)

	def on_cancel(self):
		if self.purchase_receipt:
			receipt = frappe.get_doc("Purchase Receipt", self.purchase_receipt)
			if receipt.docstatus == 1:
				receipt.cancel()


@frappe.whitelist()
def get_variants(item_template):
	frappe.has_permission("Lot Receipt", "create", throw=True)
	frappe.get_doc("Item", item_template).check_permission("read")
	return frappe.get_list(
		"Item", filters={"variant_of": item_template, "disabled": 0, "is_stock_item": 1, "is_purchase_item": 1},
		fields=["name", "item_name"], order_by="name", limit_page_length=0,
	)
