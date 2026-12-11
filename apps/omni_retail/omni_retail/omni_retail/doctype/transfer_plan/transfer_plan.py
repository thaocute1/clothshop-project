import math

import frappe
from frappe.model.document import Document
from frappe.utils import add_days, cint, flt, getdate, nowdate

from omni_retail.constants import ROLE_WAREHOUSE_MANAGER
from omni_retail.forecasting import data
from omni_retail.stock.batch_utils import batch_balances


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
			if row.get("batch_no"):
				batch_item = frappe.db.get_value("Batch", row.batch_no, "item")
				if batch_item != row.item_code:
					frappe.throw(f"Lô {row.batch_no} không thuộc mã hàng {row.item_code}.")

	def on_submit(self):
		lines = [row for row in self.items if flt(row.transfer_qty) > 0]
		if not lines:
			frappe.throw("Phiếu chuyển phải có ít nhất một dòng với số lượng chuyển lớn hơn 0.")

		batch_requirements = {}
		for row in lines:
			if row.get("batch_no"):
				key = (row.item_code, row.from_warehouse, row.batch_no)
				batch_requirements[key] = batch_requirements.get(key, 0) + flt(row.transfer_qty)
		for (item_code, warehouse, batch_no), required in batch_requirements.items():
			batches = batch_balances([item_code], warehouse).get(item_code, [])
			available = next((flt(batch["qty"]) for batch in batches if batch["batch_no"] == batch_no), 0)
			if required > available:
				frappe.throw(f"Lô {batch_no} chỉ còn {available:g}; không đủ để chuyển {required:g}.")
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
						"batch_no": row.get("batch_no"),
						"use_serial_batch_fields": 1 if row.get("batch_no") else 0,
					}
					for row in lines
				],
			}
		)
		stock_entry.insert()
		stock_entry.submit()
		self.stock_entry = stock_entry.name
		if getattr(self, "name", None) and frappe.db.exists("Transfer Plan", self.name):
			self.db_set("stock_entry", stock_entry.name, update_modified=False)

	def on_cancel(self):
		if self.stock_entry and frappe.db.exists("Stock Entry", self.stock_entry):
			stock_entry = frappe.get_doc("Stock Entry", self.stock_entry)
			if stock_entry.docstatus == 1:
				stock_entry.cancel()


def _require_warehouse_manager():
	roles = frappe.get_roles()
	if ROLE_WAREHOUSE_MANAGER not in roles and "System Manager" not in roles:
		frappe.throw("Chỉ Quản lý kho mới được tạo đề xuất chuyển hàng.", frappe.PermissionError)


def haversine_km(origin_lat, origin_lon, destination_lat, destination_lon):
	from math import asin, cos, radians, sin, sqrt

	lat1, lon1, lat2, lon2 = map(radians, map(float, (origin_lat, origin_lon, destination_lat, destination_lon)))
	dlat, dlon = lat2 - lat1, lon2 - lon1
	a = sin(dlat / 2) ** 2 + cos(lat1) * cos(lat2) * sin(dlon / 2) ** 2
	return 6371.0 * 2 * asin(sqrt(a))


def build_transfer_rows(
	stores, sales, store_stock, central_stock, central_warehouse, coverage_days, history_days,
	batches=None, central_location=None, min_stock_by_item=None,
):
	"""Allocate available source batches to stores by shortage, sales velocity, then proximity."""
	batches = batches or {}
	min_stock_by_item = min_stock_by_item or {}
	central_location = central_location or (0, 0)
	item_codes = sorted({item for item, _warehouse in sales} | set(central_stock))
	rows = []
	for item_code in item_codes:
		candidates = []
		for store in stores:
			current_qty = flt(store_stock.get((item_code, store.warehouse)))
			sold_qty = max(flt(sales.get((item_code, store.warehouse))), 0.0)
			velocity = sold_qty / max(float(history_days or 1), 1.0)
			min_stock = max(flt(min_stock_by_item.get(item_code, 5)), 0.0)
			target_qty = velocity * max(flt(coverage_days), 0.0) + min_stock
			shortage = max(target_qty - current_qty, 0.0)
			if shortage <= 0:
				continue
			lat, lon = store.get("latitude"), store.get("longitude")
			distance = haversine_km(*central_location, flt(lat), flt(lon)) if lat is not None and lon is not None else 0.0
			candidates.append({
				"store": store, "current_qty": current_qty, "sold_qty": sold_qty,
				"velocity": velocity, "target_qty": target_qty, "shortage": shortage,
				"distance_km": distance,
			})
		if not candidates:
			continue
		max_velocity = max((candidate["velocity"] for candidate in candidates), default=0.0) or 1.0
		max_distance = max((candidate["distance_km"] for candidate in candidates), default=0.0) or 1.0
		for candidate in candidates:
			shortage_ratio = candidate["shortage"] / max(candidate["target_qty"], 1.0)
			velocity_score = candidate["velocity"] / max_velocity
			proximity_score = 1.0 - candidate["distance_km"] / max_distance
			candidate["priority_score"] = 0.5 * shortage_ratio + 0.35 * velocity_score + 0.15 * proximity_score
		candidates.sort(key=lambda candidate: (-candidate["priority_score"], candidate["distance_km"], candidate["store"].warehouse))

		batch_rows = sorted(
			batches.get(item_code, []),
			key=lambda batch: (batch.get("received_on") or "9999-12-31", batch.get("batch_no") or ""),
		)
		if not batch_rows:
			batch_rows = [{"batch_no": None, "qty": flt(central_stock.get(item_code))}]
		remaining = min(flt(central_stock.get(item_code)), sum(flt(batch["qty"]) for batch in batch_rows))
		for candidate in candidates:
			to_allocate = min(math.ceil(candidate["shortage"]), remaining)
			if to_allocate <= 0:
				continue
			for batch in batch_rows:
				if to_allocate <= 0 or remaining <= 0:
					break
				batch_qty = flt(batch["qty"])
				if batch_qty <= 0:
					continue
				qty = min(batch_qty, to_allocate, remaining)
				rows.append({
					"item_code": item_code,
					"from_warehouse": central_warehouse,
					"to_warehouse": candidate["store"].warehouse,
					"current_qty": candidate["current_qty"],
					"target_qty": candidate["target_qty"],
					"suggested_qty": math.ceil(candidate["shortage"]),
					"transfer_qty": qty,
					"batch_no": batch.get("batch_no"),
					"distance_km": round(candidate["distance_km"], 2),
					"priority_score": round(candidate["priority_score"], 4),
					"allocation_reason": (
						f"Thiếu {candidate['shortage']:.1f} so với định mức {candidate['target_qty']:.1f}; "
						f"bán {candidate['velocity']:.3f}/ngày; cách kho tổng {candidate['distance_km']:.1f} km."
					),
				})
				batch["qty"] = batch_qty - qty
				to_allocate -= qty
				remaining -= qty
	return rows


@frappe.whitelist()
def create_transfer_plan(source_purchase_receipt=None):
	_require_warehouse_manager()
	settings = frappe.get_single("Omni Retail Settings")
	central_warehouse = settings.central_warehouse
	if not central_warehouse:
		frappe.throw("Configure the central warehouse in Omni Retail Settings first.")

	today = getdate(nowdate())
	history_days = max(cint(settings.history_weeks) or 78, 1) * 7
	coverage_days = cint(settings.cover_days) or 30
	if coverage_days <= 0:
		frappe.throw("Coverage days must be greater than zero.")
	history_from = add_days(today, -history_days + 1)
	stores = frappe.get_all(
		"Retail Store",
		filters={"is_active": 1},
		fields=["name", "store_name", "warehouse", "latitude", "longitude"],
		order_by="store_name asc",
	)
	stores = [store for store in stores if store.warehouse]
	if not stores:
		frappe.throw("No active retail store is linked to a warehouse.")
	if any(store.warehouse == central_warehouse for store in stores):
		frappe.throw("The central warehouse cannot also be a retail store warehouse.")
	central_location = frappe.db.get_value("Warehouse", central_warehouse, ["latitude", "longitude"], as_dict=True)
	if not central_location or central_location.latitude is None or central_location.longitude is None:
		frappe.throw(f"Central warehouse {central_warehouse} has no valid GPS coordinates.")
	for store in stores:
		if store.latitude is None or store.longitude is None:
			frappe.throw(f"Retail store {store.name} has no valid GPS coordinates.")

	sales = data.store_sales_by_warehouse(history_from, today)
	receipt = None
	if source_purchase_receipt:
		receipt = frappe.get_doc("Purchase Receipt", source_purchase_receipt)
		if receipt.docstatus != 1:
			frappe.throw("The source Purchase Receipt must be submitted first.")
		source_items = [
			row for row in receipt.items
			if (row.warehouse or receipt.set_warehouse) == central_warehouse and row.batch_no
		]
		if not source_items:
			frappe.throw("The source Purchase Receipt has no batched items received at the central warehouse.")
		item_codes = sorted({row.item_code for row in source_items})
	else:
		if not sales:
			frappe.throw("No submitted POS or online invoices were found in the history period.")
		item_codes = sorted({item_code for item_code, _warehouse in sales})

	store_warehouses = list({store.warehouse for store in stores})
	bins = frappe.get_all(
		"Bin",
		filters={"warehouse": ["in", store_warehouses + [central_warehouse]], "item_code": ["in", item_codes]},
		fields=["item_code", "warehouse", "actual_qty", "reserved_qty"],
	)
	store_stock = {
		(row.item_code, row.warehouse): flt(row.actual_qty)
		for row in bins if row.warehouse != central_warehouse
	}
	central_stock = {
		row.item_code: max(flt(row.actual_qty) - flt(row.reserved_qty), 0)
		for row in bins if row.warehouse == central_warehouse
	}
	for item_code in item_codes:
		central_stock.setdefault(item_code, 0.0)
	item_rows = frappe.get_all(
		"Item", filters={"name": ["in", item_codes]}, fields=["name", "omni_min_stock"]
	)
	min_stock_by_item = {
		row.name: flt(row.omni_min_stock) if row.omni_min_stock is not None else 5.0
		for row in item_rows
	}
	batches = batch_balances(item_codes, central_warehouse)
	if receipt:
		allowed = {(row.item_code, row.batch_no) for row in source_items}
		batches = {
			item_code: [batch for batch in rows if (item_code, batch["batch_no"]) in allowed]
			for item_code, rows in batches.items()
		}
		batches = {item_code: rows for item_code, rows in batches.items() if rows}
		if not batches:
			frappe.throw(f"No remaining stock was found for the batches from {receipt.name}.")

	rows = build_transfer_rows(
		stores, sales, store_stock, central_stock, central_warehouse, coverage_days, history_days,
		batches=batches,
		central_location=(central_location.latitude, central_location.longitude),
		min_stock_by_item=min_stock_by_item,
	)
	if not rows:
		frappe.throw("All eligible stores are at or above target stock for the current period.")

	plan = frappe.get_doc(
		{
			"doctype": "Transfer Plan",
			"posting_date": today,
			"central_warehouse": central_warehouse,
			"company": frappe.defaults.get_global_default("company"),
			"coverage_days": coverage_days,
			"history_from": history_from,
			"history_to": today,
			"source_purchase_receipt": source_purchase_receipt,
			"items": rows,
		}
	)
	plan.insert(ignore_permissions=True)
	return plan.name
