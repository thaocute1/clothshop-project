import json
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


def _resolve_linked_purchase_plan(source_purchase_receipt=None, source_purchase_plan=None, today=None):
	"""Tìm Purchase Plan liên kết (trực tiếp, qua Purchase Receipt -> PO, hoặc kế hoạch hiệu lực gần nhất).
	Trả về (plan_name, horizon_days, {item_code: {seasonal_factor, ai_factor, ai_forecast, approved_qty}})."""
	plan_name = source_purchase_plan
	if not plan_name and source_purchase_receipt:
		rows = frappe.db.sql(
			"""
			SELECT DISTINCT po.omni_purchase_plan
			FROM `tabPurchase Receipt Item` pri
			INNER JOIN `tabPurchase Order` po ON po.name = pri.purchase_order
			WHERE pri.parent = %(pr)s AND IFNULL(po.omni_purchase_plan, '') != ''
			LIMIT 1
			""",
			{"pr": source_purchase_receipt},
			as_dict=True,
		)
		if rows:
			plan_name = rows[0].omni_purchase_plan

	if not plan_name:
		rows = frappe.db.sql(
			"""
			SELECT name
			FROM `tabPurchase Plan`
			WHERE status IN ('Chờ duyệt', 'Đã tạo PO', 'Đã gửi NCC')
			ORDER BY (CASE WHEN forecast_to >= %(today)s THEN 0 ELSE 1 END), modified DESC
			LIMIT 1
			""",
			{"today": today or nowdate()},
			as_dict=True,
		)
		if rows:
			plan_name = rows[0].name

	if not plan_name:
		return None, None, {}

	meta_rows = frappe.db.sql(
		"SELECT name, horizon_days FROM `tabPurchase Plan` WHERE name = %(name)s LIMIT 1",
		{"name": plan_name},
		as_dict=True,
	)
	if not meta_rows:
		return None, None, {}
	horizon_days = cint(meta_rows[0].horizon_days) or None

	item_rows = frappe.db.sql(
		"""
		SELECT item_code, seasonal_factor, ai_factor, ai_forecast, approved_qty
		FROM `tabPurchase Plan Item`
		WHERE parent = %(name)s
		""",
		{"name": plan_name},
		as_dict=True,
	)
	plan_items = {}
	for r in item_rows:
		plan_items[r.item_code] = {
			"seasonal_factor": flt(r.seasonal_factor) or 1.0,
			"ai_factor": flt(r.ai_factor) or 1.0,
			"ai_forecast": flt(r.ai_forecast),
			"approved_qty": flt(r.approved_qty),
		}
	return plan_name, horizon_days, plan_items


def _allocate_by_priority(candidates, available_qty):
	"""Allocate available stock by priority score, capped by each shortage."""
	allocations = {candidate["store"].warehouse: 0 for candidate in candidates}
	caps = {
		candidate["store"].warehouse: max(0, math.floor(flt(candidate.get("shortage")) + 1e-9))
		for candidate in candidates
	}
	remaining = min(max(0, math.floor(flt(available_qty) + 1e-9)), sum(caps.values()))
	active = [candidate for candidate in candidates if caps[candidate["store"].warehouse] > 0]
	while remaining > 0 and active:
		total_weight = sum(max(flt(candidate.get("priority_score")), 0.01) for candidate in active)
		shares = {
			candidate["store"].warehouse: remaining
			* max(flt(candidate.get("priority_score")), 0.01)
			/ total_weight
			for candidate in active
		}
		assigned = 0
		for candidate in active:
			warehouse = candidate["store"].warehouse
			capacity = caps[warehouse] - allocations[warehouse]
			take = min(capacity, math.floor(shares[warehouse]))
			allocations[warehouse] += take
			assigned += take
		remaining -= assigned
		if remaining <= 0:
			break
		active = [
			candidate for candidate in active
			if allocations[candidate["store"].warehouse] < caps[candidate["store"].warehouse]
		]
		if not active:
			break
		if assigned == 0:
			# Largest remainder: preserve the total while rounding to whole units.
			candidate = max(
				active,
				key=lambda row: (
					shares[row["store"].warehouse],
					flt(row.get("priority_score")),
					row["store"].warehouse,
				),
			)
			warehouse = candidate["store"].warehouse
			allocations[warehouse] += 1
			remaining -= 1
	return allocations


def build_transfer_rows(
	stores, sales, store_stock, central_stock, central_warehouse, coverage_days, history_days,
	batches=None, central_location=None, min_stock_by_item=None,
	plan_items=None, plan_name=None, central_reserve_ratio=0.0, distribute_to_match_plan=False,
	include_priority_details=False,
):
	"""Allocate available source batches to stores by shortage, sales velocity, then proximity.
	When plan_items is provided, applies Purchase Plan seasonal/AI factors and proportionate allocation."""
	batches = batches or {}
	min_stock_by_item = min_stock_by_item or {}
	plan_items = plan_items or {}
	central_location = central_location or (0, 0)
	reserve_ratio = max(0.0, min(float(central_reserve_ratio or 0.0), 0.5))
	item_codes = sorted({item for item, _warehouse in sales} | set(central_stock))
	rows = []
	for item_code in item_codes:
		pinfo = plan_items.get(item_code)
		seasonal = flt(pinfo.get("seasonal_factor")) or 1.0 if pinfo else 1.0
		ai_factor = flt(pinfo.get("ai_factor")) or 1.0 if pinfo else 1.0
		combined_factor = seasonal * ai_factor
		plan_ai_forecast = flt(pinfo.get("ai_forecast")) if pinfo else 0.0
		plan_approved_qty = flt(pinfo.get("approved_qty")) if pinfo else 0.0

		raw_velocities = {}
		for store in stores:
			sold_qty = max(flt(sales.get((item_code, store.warehouse))), 0.0)
			raw_velocities[store.warehouse] = sold_qty / max(float(history_days or 1), 1.0)
		total_branch_vel = sum(raw_velocities.values())

		candidates = []
		for store in stores:
			current_qty = flt(store_stock.get((item_code, store.warehouse)))
			base_vel = raw_velocities[store.warehouse]
			if pinfo and total_branch_vel <= 0 and plan_ai_forecast > 0 and stores:
				# Mặt hàng có dự báo AI từ kế hoạch mua nhưng chi nhánh chưa có lịch sử POS riêng
				velocity = (plan_ai_forecast * (1.0 - reserve_ratio)) / max(flt(coverage_days), 1.0) / len(stores)
			else:
				velocity = base_vel * combined_factor if pinfo else base_vel
			min_stock = max(flt(min_stock_by_item.get(item_code, 5)), 0.0)
			target_qty = velocity * max(flt(coverage_days), 0.0) + min_stock
			shortage = max(target_qty - current_qty, 0.0)
			if shortage <= 0 and not (distribute_to_match_plan and pinfo and plan_approved_qty > 0):
				continue
			lat, lon = store.get("latitude"), store.get("longitude")
			distance = haversine_km(*central_location, flt(lat), flt(lon)) if lat is not None and lon is not None else 0.0
			candidates.append({
				"store": store, "current_qty": current_qty,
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
		if remaining <= 0:
			continue

		# Phân bổ theo tỷ lệ Priority Score nhưng không vượt thiếu hụt từng chi nhánh.
		# Phần tồn còn lại sau khi bù đủ thiếu hụt được giữ tại Kho tổng.
		distributable_cap = remaining
		if distribute_to_match_plan and pinfo and plan_approved_qty > 0:
			distributable_cap = min(
				distributable_cap,
				max(remaining - math.floor(remaining * reserve_ratio), 0),
				math.ceil(plan_approved_qty * (1.0 - reserve_ratio)),
			)
		planned_allocs = _allocate_by_priority(candidates, distributable_cap)

		for candidate in candidates:
			desired = planned_allocs.get(candidate["store"].warehouse, 0)
			to_allocate = min(desired, remaining)
			if to_allocate <= 0:
				continue
			for batch in batch_rows:
				if to_allocate <= 0 or remaining <= 0:
					break
				batch_qty = flt(batch["qty"])
				if batch_qty <= 0:
					continue
				qty = min(batch_qty, to_allocate, remaining)
				sync_prefix = (
					f"Đồng bộ {plan_name} (mùa vụ {seasonal:.2f}×, AI {ai_factor:.2f}×); "
					if (plan_name and pinfo)
					else ""
				)
				row_data = {
					"item_code": item_code,
					"from_warehouse": central_warehouse,
					"to_warehouse": candidate["store"].warehouse,
					"current_qty": candidate["current_qty"],
					"target_qty": round(candidate["target_qty"], 1) if pinfo else candidate["target_qty"],
					"suggested_qty": math.ceil(candidate["shortage"]),
					"transfer_qty": qty,
					"batch_no": batch.get("batch_no"),
					"distance_km": round(candidate["distance_km"], 2),
					"priority_score": round(candidate["priority_score"], 4),
					"allocation_reason": (
						f"{sync_prefix}Thiếu {candidate['shortage']:.1f} so với định mức {candidate['target_qty']:.1f}; "
						f"bán {candidate['velocity']:.3f}/ngày; cách kho tổng {candidate['distance_km']:.1f} km."
					),
				}
				if include_priority_details:
					row_data.update(
						{
							"shortage": round(candidate["shortage"], 4),
							"velocity": round(candidate["velocity"], 4),
						}
					)
				rows.append(row_data)
				batch["qty"] = batch_qty - qty
				to_allocate -= qty
				remaining -= qty
	return rows


@frappe.whitelist()
def create_transfer_plan(source_purchase_receipt=None, source_purchase_plan=None):
	_require_warehouse_manager()
	settings = frappe.get_single("Omni Retail Settings")
	central_warehouse = settings.central_warehouse
	if not central_warehouse:
		frappe.throw("Configure the central warehouse in Omni Retail Settings first.")

	today = getdate(nowdate())
	linked_plan_name, linked_horizon_days, plan_items = _resolve_linked_purchase_plan(
		source_purchase_receipt=source_purchase_receipt,
		source_purchase_plan=source_purchase_plan,
		today=today,
	)

	base_history_days = max(cint(settings.history_weeks) or 78, 1) * 7
	coverage_days = cint(settings.cover_days) or 30
	history_days = base_history_days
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
	elif source_purchase_plan and plan_items:
		item_codes = sorted(set(plan_items.keys()))
	else:
		if not sales and not plan_items:
			frappe.throw("No submitted POS or online invoices were found in the history period.")
		item_codes = sorted({item_code for item_code, _warehouse in sales}) if sales else sorted(set(plan_items.keys()))

	# Chỉ đồng bộ tham số với Purchase Plan khi có ít nhất 1 mặt hàng khớp (hoặc được chỉ định trực tiếp)
	has_plan_overlap = bool(linked_plan_name and plan_items and (set(item_codes) & set(plan_items.keys())))
	if not has_plan_overlap:
		linked_plan_name = None
		plan_items = {}
	else:
		# Đồng bộ số ngày phủ với Purchase Plan và giới hạn cửa sổ bán gần nhất tối đa 8 tuần (56 ngày)
		coverage_days = linked_horizon_days or coverage_days
		if base_history_days > 56:
			history_days = 56
			history_from = add_days(today, -history_days + 1)
			sales = data.store_sales_by_warehouse(history_from, today)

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
	if not any(flt(qty) > 0 for qty in central_stock.values()):
		frappe.throw("Kho tổng hiện không còn tồn khả dụng để lập Transfer Plan. Vui lòng nhập hàng hoặc hoàn tất ghi nhận tồn kho trước.")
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

	# Giữ lại 15% tại Kho trung tâm cho đơn online giao tại nhà khi chia đồng bộ theo Purchase Plan
	central_reserve_ratio = 0.15 if (linked_plan_name and plan_items) else 0.0
	rows = build_transfer_rows(
		stores, sales, store_stock, central_stock, central_warehouse, coverage_days, history_days,
		batches=batches,
		central_location=(central_location.latitude, central_location.longitude),
		min_stock_by_item=min_stock_by_item,
		plan_items=plan_items,
		plan_name=linked_plan_name,
		central_reserve_ratio=central_reserve_ratio,
		distribute_to_match_plan=bool(linked_plan_name and plan_items),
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
			"source_purchase_plan": linked_plan_name,
			"items": rows,
		}
	)
	plan.insert(ignore_permissions=True)
	return plan.name


def _require_transfer_manager():
	from omni_retail.constants import ROLE_STORE_MANAGER

	roles = set(frappe.get_roles())
	if frappe.session.user != "Administrator" and not roles.intersection({ROLE_WAREHOUSE_MANAGER, ROLE_STORE_MANAGER, "System Manager"}):
		frappe.throw("Chỉ Quản trị / Quản lý kho mới được thao tác kế hoạch chuyển hàng.", frappe.PermissionError)


@frappe.whitelist()
def save_transfer_plan_items(plan_name, items_json):
	"""Cập nhật số lượng chuyển thực tế (transfer_qty) trên Transfer Plan đang Nháp."""
	_require_transfer_manager()
	if not frappe.db.exists("Transfer Plan", plan_name):
		frappe.throw("Không tìm thấy phiếu chuyển hàng.")
	plan = frappe.get_doc("Transfer Plan", plan_name)
	if plan.docstatus != 0:
		frappe.throw("Chỉ chỉnh sửa được số lượng khi phiếu chuyển hàng đang ở trạng thái Nháp.")
	updates = json.loads(items_json or "{}") if isinstance(items_json, str) else (items_json or {})
	if isinstance(updates, list):
		updates = {str(r.get("name")): r.get("transfer_qty") for r in updates}
	for row in plan.items:
		if row.name in updates:
			row.transfer_qty = max(0.0, flt(updates[row.name]))
	plan.flags.ignore_permissions = True
	plan.save()
	return {"name": plan.name, "docstatus": plan.docstatus}


@frappe.whitelist()
def submit_transfer_plan(plan_name, items_json=None):
	"""Duyệt & ghi sổ Transfer Plan (tự sinh và Submit Stock Entry chuyển kho)."""
	_require_transfer_manager()
	if not frappe.db.exists("Transfer Plan", plan_name):
		frappe.throw("Không tìm thấy phiếu chuyển hàng.")
	if items_json:
		save_transfer_plan_items(plan_name, items_json)
	plan = frappe.get_doc("Transfer Plan", plan_name)
	if plan.docstatus != 0:
		frappe.throw("Phiếu chuyển hàng này không ở trạng thái Chờ duyệt (Nháp).")
	plan.flags.ignore_permissions = True
	plan.submit()
	return {"name": plan.name, "docstatus": plan.docstatus, "stock_entry": plan.stock_entry or ""}


@frappe.whitelist()
def cancel_transfer_plan(plan_name):
	"""Xóa phiếu Nháp hoặc Hủy phiếu đã ghi sổ (tự hủy Stock Entry liên kết)."""
	_require_transfer_manager()
	if not frappe.db.exists("Transfer Plan", plan_name):
		frappe.throw("Không tìm thấy phiếu chuyển hàng.")
	plan = frappe.get_doc("Transfer Plan", plan_name)
	if plan.docstatus == 0:
		frappe.delete_doc("Transfer Plan", plan.name, ignore_permissions=True)
		return {"name": plan.name, "action": "deleted"}
	if plan.docstatus == 1:
		plan.flags.ignore_permissions = True
		plan.cancel()
		return {"name": plan.name, "action": "cancelled", "docstatus": 2}
	frappe.throw("Phiếu chuyển hàng này đã bị hủy trước đó.")
