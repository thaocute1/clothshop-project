import frappe
from frappe.model.document import Document
from frappe.utils import add_days, cint, flt, getdate, nowdate

from omni_retail.constants import ROLE_WAREHOUSE_MANAGER
from omni_retail.forecasting import data


class TransferPlan(Document):
	def validate(self):
		if not self.central_warehouse:
			frappe.throw("Vui lòng cấu hình kho trung tâm trong Omni Retail Settings.")
		if not self.company:
			self.company = frappe.defaults.get_global_default("company")
		if not self.company:
			frappe.throw("Vui lòng cấu hình công ty mặc định trước khi tạo Transfer Plan.")
		for row in self.items:
			if row.from_warehouse != self.central_warehouse:
				frappe.throw(f"Kho xuất của {row.item_code} phải là kho trung tâm.")
			if row.from_warehouse == row.to_warehouse:
				frappe.throw(f"Kho xuất và kho nhận của {row.item_code} không được trùng nhau.")
			if flt(row.transfer_qty) < 0:
				frappe.throw(f"Số lượng chuyển của {row.item_code} không được âm.")

	def on_submit(self):
		lines = [row for row in self.items if flt(row.transfer_qty) > 0]
		if not lines:
			frappe.throw("Phiếu chuyển phải có ít nhất một dòng với số lượng chuyển lớn hơn 0.")

		stock_entry = frappe.get_doc(
			{
				"doctype": "Stock Entry",
				"stock_entry_type": "Material Transfer",
				"company": self.company or frappe.defaults.get_global_default("company"),
				"posting_date": self.posting_date or nowdate(),
				"items": [
					{
						"item_code": row.item_code,
						"qty": flt(row.transfer_qty),
						"s_warehouse": row.from_warehouse,
						"t_warehouse": row.to_warehouse,
					}
					for row in lines
				],
			}
		)
		stock_entry.insert()
		stock_entry.submit()
		self.stock_entry = stock_entry.name

	def on_cancel(self):
		if self.stock_entry and frappe.db.exists("Stock Entry", self.stock_entry):
			stock_entry = frappe.get_doc("Stock Entry", self.stock_entry)
			if stock_entry.docstatus == 1:
				stock_entry.cancel()


def _require_warehouse_manager():
	roles = frappe.get_roles()
	if ROLE_WAREHOUSE_MANAGER not in roles and "System Manager" not in roles:
		frappe.throw("Chỉ Quản lý kho mới được tạo đề xuất chuyển hàng.", frappe.PermissionError)


def build_transfer_rows(
	stores, sales, store_stock, central_stock, central_warehouse, coverage_days, history_days
):
	remaining_stock = {item_code: max(flt(qty), 0.0) for item_code, qty in central_stock.items()}
	rows = []
	for store in stores:
		for (item_code, warehouse), sold_qty in sorted(sales.items()):
			if warehouse != store.warehouse:
				continue
			current_qty = flt(store_stock.get((item_code, warehouse)))
			target_qty = max(flt(sold_qty), 0.0) / history_days * coverage_days
			suggested_qty = max(target_qty - current_qty, 0.0)
			if suggested_qty <= 0:
				continue
			transfer_qty = min(suggested_qty, remaining_stock.get(item_code, 0.0))
			remaining_stock[item_code] = max(
				remaining_stock.get(item_code, 0.0) - transfer_qty, 0.0
			)
			rows.append(
				{
					"item_code": item_code,
					"from_warehouse": central_warehouse,
					"to_warehouse": warehouse,
					"current_qty": current_qty,
					"target_qty": target_qty,
					"suggested_qty": suggested_qty,
					"transfer_qty": transfer_qty,
				}
			)
	return rows


@frappe.whitelist()
def create_transfer_plan():
	_require_warehouse_manager()
	settings = frappe.get_single("Omni Retail Settings")
	central_warehouse = settings.central_warehouse
	if not central_warehouse:
		frappe.throw("Vui lòng cấu hình kho trung tâm trong Omni Retail Settings.")

	today = getdate(nowdate())
	history_days = max(cint(settings.history_weeks) or 78, 1) * 7
	coverage_days = cint(settings.cover_days) or 30
	if coverage_days <= 0:
		frappe.throw("Số ngày phủ phải lớn hơn 0 trong Omni Retail Settings.")
	history_from = add_days(today, -history_days + 1)
	stores = frappe.get_all(
		"Retail Store",
		filters={"is_active": 1},
		fields=["name", "store_name", "warehouse"],
		order_by="store_name asc",
	)
	stores = [store for store in stores if store.warehouse]
	if not stores:
		frappe.throw("Chưa có điểm bán đang hoạt động được gắn kho.")
	if any(store.warehouse == central_warehouse for store in stores):
		frappe.throw("Kho trung tâm không được dùng làm kho của điểm bán.")

	sales = data.store_sales_by_warehouse(history_from, today)
	if not sales:
		frappe.throw("Không có POS Invoice đã submit và cập nhật tồn trong kỳ lịch sử.")

	store_warehouses = list({store.warehouse for store in stores})
	item_codes = sorted({item_code for item_code, _warehouse in sales})
	bins = frappe.get_all(
		"Bin",
		filters={
			"warehouse": ["in", store_warehouses + [central_warehouse]],
			"item_code": ["in", item_codes],
		},
		fields=["item_code", "warehouse", "actual_qty"],
	)
	store_stock = {
		(row.item_code, row.warehouse): flt(row.actual_qty)
		for row in bins
		if row.warehouse != central_warehouse
	}
	central_stock = {
		row.item_code: flt(row.actual_qty)
		for row in bins
		if row.warehouse == central_warehouse
	}
	for item_code in item_codes:
		central_stock.setdefault(item_code, 0.0)

	rows = build_transfer_rows(
		stores,
		sales,
		store_stock,
		central_stock,
		central_warehouse,
		coverage_days,
		history_days,
	)
	if not rows:
		frappe.throw("Tồn kho các điểm bán đã đạt tồn mục tiêu trong kỳ này.")

	plan = frappe.get_doc(
		{
			"doctype": "Transfer Plan",
			"posting_date": today,
			"central_warehouse": central_warehouse,
			"company": frappe.defaults.get_global_default("company"),
			"coverage_days": coverage_days,
			"history_from": history_from,
			"history_to": today,
			"items": rows,
		}
	)
	plan.insert(ignore_permissions=True)
	return plan.name
