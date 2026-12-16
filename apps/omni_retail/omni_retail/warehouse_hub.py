"""API cho Màn hình Kho & Chuỗi cung ứng (/warehouse-hub) — 3 bước tuần tự Zero-ERP."""

import json
import math

import frappe
from frappe.utils import add_days, cint, flt, formatdate, getdate, nowdate

from omni_retail.constants import ROLE_WAREHOUSE_MANAGER
from omni_retail.orders.dispatch import haversine_km


def _require_warehouse_access():
	roles = set(frappe.get_roles())
	if frappe.session.user != "Administrator" and not roles.intersection({"System Manager", ROLE_WAREHOUSE_MANAGER}):
		frappe.throw("Chỉ Quản lý kho hoặc Quản trị hệ thống mới có quyền thao tác màn hình Kho.", frappe.PermissionError)


def _central_warehouse():
	wh = frappe.db.get_single_value("Omni Retail Settings", "central_warehouse")
	if not wh:
		frappe.throw("Chưa cấu hình kho tổng trong hệ thống.")
	return wh


def _company_for_warehouse(warehouse):
	return frappe.db.get_value("Warehouse", warehouse, "company") or frappe.defaults.get_global_default("company") or "ClothShop"


def _item_images_map(item_codes):
	if not item_codes:
		return {}
	rows = frappe.get_all(
		"Item",
		filters={"name": ["in", list(item_codes)]},
		fields=["name", "image", "variant_of"],
	)
	tpl_codes = list({r.variant_of for r in rows if r.variant_of and not r.image})
	tpl_imgs = {}
	if tpl_codes:
		for t in frappe.get_all("Item", filters={"name": ["in", tpl_codes]}, fields=["name", "image"]):
			tpl_imgs[t.name] = t.image or ""
	out = {}
	for r in rows:
		out[r.name] = r.image or tpl_imgs.get(r.variant_of) or "/assets/omni_retail/images/product-placeholder.svg"
	return out


@frappe.whitelist()
def get_warehouse_overview():
	"""Tổng hợp số liệu tồn kho, lô hàng & kế hoạch cho đầu trang /warehouse-hub (tôn trọng phân quyền get_list)."""
	_require_warehouse_access()
	dts = {
		"items": "Item",
		"batches": "Batch",
		"purchase_plans": "Purchase Plan",
		"purchase_orders": "Purchase Order",
		"lot_receipts": "Lot Receipt",
		"purchase_receipts": "Purchase Receipt",
		"transfer_plans": "Transfer Plan",
		"stock_entries": "Stock Entry",
		"warehouses": "Warehouse",
		"bins": "Bin",
		"seasonal_events": "Seasonal Event",
	}
	counts = {
		key: len(frappe.get_list(dt, fields=["name"], limit_page_length=0))
		for key, dt in dts.items()
	}
	seasonal_events = frappe.get_list(
		"Seasonal Event",
		filters={"is_active": 1},
		fields=["name", "event_name", "event_type", "from_date", "to_date"],
		order_by="from_date asc",
		limit_page_length=20,
	)
	return {"counts": counts, "seasonal_events": seasonal_events}


@frappe.whitelist()
def get_reorder_suggestions():
	"""Bước 1: Chỉ trả về các sản phẩm sắp hết (suggested_qty > 0) kèm số lượng đề xuất."""
	_require_warehouse_access()
	from omni_retail.forecasting import baseline, data, planner

	cfg = planner.get_config()
	today = getdate(nowdate())
	items, _templates, _horizon, *_rest = planner.build_forecast(cfg, today)
	img_map = _item_images_map(list(items.keys()))

	suggestions = []
	for code, it in items.items():
		daily = flt(it.daily_rate) * flt(it.seasonal)
		lead = cint(it.lead_time_days) or cfg.default_lead_time
		qty = baseline.suggest_order_qty(
			daily,
			lead,
			cfg.cover_days,
			cfg.safety_days,
			it.stock,
			it.on_order,
			it.min_order_qty,
			it.moq_step,
		)
		if qty <= 0:
			continue
		suggestions.append(
			{
				"item_code": code,
				"item_name": it.item_name or code,
				"item_group": it.item_group or "",
				"image": img_map.get(code) or "/assets/omni_retail/images/product-placeholder.svg",
				"supplier": it.supplier or cfg.default_supplier or "Chưa gắn NCC",
				"current_stock": flt(it.stock),
				"on_order": flt(it.on_order),
				"min_stock": flt(it.min_stock),
				"moq_step": max(flt(it.moq_step) or 5, 1),
				"suggested_qty": qty,
				"rate": flt(it.rate),
				"reason": f"Tồn: {flt(it.stock):g} SP · Dự kiến bán {cfg.cover_days} ngày: {daily * cfg.cover_days:.0f} SP",
			}
		)

	suggestions.sort(key=lambda x: (x["current_stock"], -x["suggested_qty"], x["item_code"]))

	recent_plans = [
		{
			"name": p.name,
			"title": p.title or p.name,
			"status": p.status,
			"run_date": formatdate(p.run_date) if p.run_date else "",
			"total_amount": flt(p.total_amount),
		}
		for p in frappe.get_all(
			"Purchase Plan",
			fields=["name", "title", "status", "run_date", "total_amount"],
			order_by="creation desc",
			limit=5,
		)
	]

	return {"suggestions": suggestions, "recent_plans": recent_plans}


@frappe.whitelist()
def submit_purchase_proposal(items=None, title=None):
	"""Bước 1: Tạo phiếu đề xuất nhập hàng trạng thái Chờ duyệt."""
	_require_warehouse_access()
	if isinstance(items, str):
		items = json.loads(items or "[]")
	clean_rows = [r for r in (items or []) if r.get("item_code") and flt(r.get("qty")) > 0]
	if not clean_rows:
		frappe.throw("Vui lòng chọn ít nhất 1 sản phẩm có số lượng nhập lớn hơn 0.")

	from omni_retail.forecasting import data, planner

	cfg = planner.get_config()
	purchasable = data.purchasable_items()
	today = getdate(nowdate())
	central = _central_warehouse()
	company = _company_for_warehouse(central)

	plan_items = []
	for r in clean_rows:
		code = r["item_code"]
		qty = flt(r["qty"])
		meta = purchasable.get(code)
		item_doc = frappe.get_cached_doc("Item", code)
		supplier = (meta.supplier if meta else None) or cfg.default_supplier
		if not supplier:
			sup_row = frappe.db.get_value("Item Supplier", {"parent": code}, "supplier")
			supplier = sup_row or frappe.db.get_value("Supplier", {"disabled": 0}, "name")
		rate = (meta.rate if meta else 0) or flt(item_doc.last_purchase_rate) or flt(item_doc.standard_rate)
		step = max(flt(item_doc.get("omni_moq_step")) or 5, 1)
		stock_qty = flt(frappe.db.get_value("Bin", {"item_code": code, "warehouse": central}, "actual_qty"))
		plan_items.append(
			{
				"item_code": code,
				"item_name": item_doc.item_name,
				"item_group": item_doc.item_group,
				"supplier": supplier,
				"current_stock": stock_qty,
				"net_requirement": qty,
				"moq_step": step,
				"min_stock": flt(item_doc.get("omni_min_stock")) or 5,
				"lead_time_days": cint(item_doc.lead_time_days) or cfg.default_lead_time,
				"suggested_qty": qty,
				"approved_qty": qty,
				"rate": rate,
				"reason": "Đề xuất nhập bổ sung từ Quản lý kho",
			}
		)

	plan = frappe.get_doc(
		{
			"doctype": "Purchase Plan",
			"title": (title or f"Đề xuất nhập hàng {frappe.utils.formatdate(today, 'dd/MM/yyyy')}").strip(),
			"status": "Chờ duyệt",
			"company": company,
			"run_date": today,
			"triggered_by": frappe.session.user,
			"items": plan_items,
		}
	)
	plan.flags.ignore_permissions = True
	plan.insert()
	return {
		"name": plan.name,
		"title": plan.title,
		"status": plan.status,
		"item_count": len(plan.items),
		"total_amount": flt(plan.total_amount),
	}


@frappe.whitelist()
def get_receivable_orders():
	"""Bước 2: Danh sách đơn đặt hàng NCC chờ nhận + NCC & SKU để nhập lô nhanh."""
	_require_warehouse_access()
	orders = frappe.get_all(
		"Purchase Order",
		filters={"docstatus": 1, "per_received": ["<", 100], "status": ["not in", ["Closed", "Cancelled"]]},
		fields=["name", "supplier", "supplier_name", "transaction_date", "schedule_date", "grand_total", "per_received"],
		order_by="schedule_date asc, creation desc",
		limit=30,
	)
	out_orders = []
	for po in orders:
		po_items = frappe.get_all(
			"Purchase Order Item",
			filters={"parent": po.name},
			fields=["item_code", "item_name", "qty", "received_qty", "rate"],
			order_by="idx asc",
		)
		pending_items = []
		for it in po_items:
			pending = max(0.0, flt(it.qty) - flt(it.received_qty))
			if pending <= 0:
				continue
			pending_items.append(
				{
					"item_code": it.item_code,
					"item_name": it.item_name or it.item_code,
					"ordered_qty": flt(it.qty),
					"received_qty": flt(it.received_qty),
					"pending_qty": pending,
					"rate": flt(it.rate),
				}
			)
		if not pending_items:
			continue
		out_orders.append(
			{
				"name": po.name,
				"supplier": po.supplier,
				"supplier_name": po.supplier_name or po.supplier,
				"schedule_date": formatdate(po.schedule_date) if po.schedule_date else "",
				"grand_total": flt(po.grand_total),
				"items": pending_items,
			}
		)

	suppliers = frappe.get_all(
		"Supplier",
		filters={"disabled": 0},
		fields=["name", "supplier_name"],
		order_by="supplier_name asc",
	)
	quick_items = frappe.db.sql(
		"""
		SELECT i.name AS item_code, i.item_name, COALESCE(i.item_group, '') AS item_group,
			COALESCE(NULLIF(i.last_purchase_rate, 0), NULLIF(i.valuation_rate, 0), i.standard_rate * 0.5, 0) AS rate
		FROM `tabItem` i
		WHERE i.disabled = 0 AND i.has_variants = 0 AND i.is_stock_item = 1 AND i.is_purchase_item = 1
		ORDER BY i.item_group ASC, i.name ASC
		LIMIT 200
		""",
		as_dict=True,
	)
	recent_receipts = []
	for pr in frappe.get_list(
		"Purchase Receipt",
		fields=["name", "supplier", "supplier_name", "posting_date", "total_qty", "grand_total", "status", "docstatus"],
		order_by="posting_date desc, creation desc",
		limit_page_length=20,
	):
		recent_receipts.append(
			{
				"name": pr.name,
				"supplier": pr.supplier,
				"supplier_name": pr.supplier_name or pr.supplier,
				"posting_date": formatdate(pr.posting_date) if pr.posting_date else "",
				"total_qty": flt(pr.total_qty),
				"grand_total": flt(pr.grand_total),
				"status": "Hoàn tất" if pr.docstatus == 1 else ("Đã hủy" if pr.docstatus == 2 else "Nháp"),
				"docstatus": cint(pr.docstatus),
			}
		)

	return {
		"orders": out_orders,
		"suppliers": suppliers,
		"quick_items": quick_items,
		"recent_receipts": recent_receipts,
		"total_batches": len(frappe.get_list("Batch", fields=["name"], limit_page_length=0)),
		"total_items": len(frappe.get_list("Item", fields=["name"], limit_page_length=0)),
	}


@frappe.whitelist()
def confirm_warehouse_receipt(purchase_order=None, supplier=None, supplier_lot=None, items=None, note=None):
	"""Bước 2: Xác nhận nhập kho (tạo ngầm Purchase Receipt + tự sinh Batch)."""
	_require_warehouse_access()
	if isinstance(items, str):
		items = json.loads(items or "[]")
	qty_map = {r["item_code"]: flt(r["qty"]) for r in (items or []) if r.get("item_code") and flt(r.get("qty")) > 0}
	if not qty_map:
		frappe.throw("Vui lòng nhập số lượng thực tế ít nhất 1 sản phẩm lớn hơn 0.")

	central = _central_warehouse()
	company = _company_for_warehouse(central)
	currency = frappe.get_cached_value("Company", company, "default_currency") or "VND"

	if purchase_order and frappe.db.exists("Purchase Order", purchase_order):
		from erpnext.buying.doctype.purchase_order.purchase_order import make_purchase_receipt

		pr = make_purchase_receipt(purchase_order)
		pr.company = company
		pr.posting_date = nowdate()
		pr.set_warehouse = central
		kept = []
		for row in pr.items:
			want = qty_map.get(row.item_code, 0.0)
			if want <= 0:
				continue
			row.qty = want
			row.warehouse = central
			kept.append(row)
		if not kept:
			frappe.throw("Không có sản phẩm nào khớp với đơn đặt hàng đã chọn.")
		pr.set("items", kept)
	else:
		if not supplier or not frappe.db.exists("Supplier", supplier):
			frappe.throw("Vui lòng chọn nhà cung cấp.")
		pr_items = []
		for code, qty in qty_map.items():
			it = frappe.get_cached_doc("Item", code)
			rate_row = next((r.get("rate") for r in (items or []) if r.get("item_code") == code and flt(r.get("rate")) > 0), None)
			rate = flt(rate_row) if rate_row is not None else (flt(it.last_purchase_rate) or flt(it.valuation_rate) or 100000)
			pr_items.append(
				{
					"item_code": code,
					"qty": qty,
					"rate": rate,
					"warehouse": central,
					"uom": it.stock_uom,
					"conversion_factor": 1,
				}
			)
		pr = frappe.get_doc(
			{
				"doctype": "Purchase Receipt",
				"supplier": supplier,
				"company": company,
				"posting_date": nowdate(),
				"currency": currency,
				"conversion_rate": 1,
				"set_warehouse": central,
				"items": pr_items,
			}
		)

	remarks_parts = ["Nhập kho từ màn hình Kho & Chuỗi cung ứng"]
	if supplier_lot:
		remarks_parts.append(f"Mã lô NCC: {supplier_lot}")
	if note:
		remarks_parts.append(str(note).strip())
	pr.remarks = " · ".join(remarks_parts)
	pr.flags.ignore_permissions = True
	pr.insert()
	pr.submit()

	batches = [
		{"item_code": r.item_code, "qty": flt(r.qty), "batch_no": r.get("batch_no") or ""}
		for r in pr.items
	]
	return {
		"name": pr.name,
		"total_qty": sum(flt(r.qty) for r in pr.items),
		"batches": batches,
	}


@frappe.whitelist()
def get_store_allocation_matrix():
	"""Bước 3: Bảng ma trận Sản phẩm x 3 chi nhánh kèm gợi ý & lý do ngắn gọn."""
	_require_warehouse_access()
	central = _central_warehouse()
	c_loc = frappe.db.get_value("Warehouse", central, ["latitude", "longitude"], as_dict=True) or frappe._dict()
	c_lat, c_lon = flt(c_loc.get("latitude")), flt(c_loc.get("longitude"))

	stores = frappe.get_all(
		"Retail Store",
		filters={"is_active": 1},
		fields=["name", "store_name", "warehouse", "latitude", "longitude"],
		order_by="store_name asc",
	)
	store_list = []
	for st in stores:
		if not st.warehouse:
			continue
		dist = (
			round(haversine_km(c_lat, c_lon, st.latitude, st.longitude), 1)
			if c_lat and c_lon and st.latitude and st.longitude
			else None
		)
		short_name = (st.store_name or st.name).replace("ClothShop ", "")
		store_list.append(
			{
				"store_name": st.name,
				"display_name": st.store_name or st.name,
				"short_name": short_name,
				"warehouse": st.warehouse,
				"distance_km": dist,
			}
		)

	whs = [central] + [s["warehouse"] for s in store_list]
	bins = frappe.get_all(
		"Bin",
		filters={"warehouse": ["in", whs]},
		fields=["item_code", "warehouse", "actual_qty", "reserved_qty"],
		limit_page_length=5000,
	)
	central_avail = {}
	store_qty_map = {}
	for b in bins:
		if b.warehouse == central:
			avail = max(0.0, flt(b.actual_qty) - flt(b.reserved_qty))
			if avail > 0:
				central_avail[b.item_code] = avail
		else:
			store_qty_map[(b.item_code, b.warehouse)] = max(0.0, flt(b.actual_qty) - flt(b.reserved_qty))

	item_codes = sorted(central_avail.keys())
	if not item_codes:
		return {"stores": store_list, "rows": []}

	items_info = {
		r.name: r
		for r in frappe.get_all(
			"Item",
			filters={"name": ["in", item_codes], "disabled": 0, "has_variants": 0, "is_stock_item": 1},
			fields=["name", "item_name", "item_group", "omni_min_stock"],
		)
	}
	img_map = _item_images_map(item_codes)

	# Tính tốc độ bán 30 ngày gần nhất tại từng chi nhánh
	from_30 = add_days(nowdate(), -30)
	sales_rows = frappe.db.sql(
		"""
		SELECT pii.item_code, COALESCE(NULLIF(pii.warehouse, ''), pi.set_warehouse) AS wh,
			SUM(pii.stock_qty) AS qty
		FROM `tabPOS Invoice Item` pii
		INNER JOIN `tabPOS Invoice` pi ON pi.name = pii.parent
		WHERE pi.docstatus = 1 AND pi.posting_date >= %s
		GROUP BY pii.item_code, wh
		""",
		(from_30,),
		as_dict=True,
	)
	sales_map = {(r.item_code, r.wh): max(0.0, flt(r.qty)) for r in sales_rows}

	matrix_rows = []
	for code in item_codes:
		info = items_info.get(code)
		if not info:
			continue
		c_qty = flt(central_avail.get(code, 0))
		min_st = max(5.0, flt(info.get("omni_min_stock")) or 5.0)
		per_store = {}
		reason_parts = []
		urgency_score = 0.0
		remaining_central = c_qty

		# Ưu tiên phân bổ chi nhánh thiếu nhất -> gần nhất
		scored = []
		for st in store_list:
			cur = flt(store_qty_map.get((code, st["warehouse"]), 0.0))
			sold_30 = flt(sales_map.get((code, st["warehouse"]), 0.0))
			target = max(min_st, math.ceil(sold_30 / 2.0) + min_st)
			need = max(0, int(math.ceil(target - cur)))
			scored.append((cur, st["distance_km"] if st["distance_km"] is not None else 9999.0, st, need, target))

		scored.sort(key=lambda x: (x[0], x[1]))
		for cur, _dist, st, need, _target in scored:
			alloc = min(need, int(remaining_central)) if need > 0 else 0
			remaining_central -= alloc
			if cur <= min_st:
				urgency_score += (min_st - cur + 1)
				dist_txt = f", cách {st['distance_km']} km" if st["distance_km"] is not None else ""
				reason_parts.append(f"{st['short_name']} sắp hết (còn {cur:g}){dist_txt}")
			per_store[st["store_name"]] = {
				"current_qty": cur,
				"suggested_qty": alloc,
			}

		matrix_rows.append(
			{
				"item_code": code,
				"item_name": info.item_name or code,
				"item_group": info.item_group or "",
				"image": img_map.get(code) or "/assets/omni_retail/images/product-placeholder.svg",
				"central_qty": c_qty,
				"per_store": per_store,
				"urgency": urgency_score,
				"reason": " · ".join(reason_parts[:2]) if reason_parts else "Các cửa hàng đang đủ tồn",
			}
		)

	transfer_plans = []
	for tp in frappe.get_list(
		"Transfer Plan",
		fields=["name", "posting_date", "docstatus", "stock_entry", "central_warehouse"],
		order_by="posting_date desc, creation desc",
		limit_page_length=20,
	):
		tp_items = frappe.get_all("Transfer Plan Item", filters={"parent": tp.name}, fields=["transfer_qty"])
		transfer_plans.append(
			{
				"name": tp.name,
				"posting_date": formatdate(tp.posting_date) if tp.posting_date else "",
				"status": "Đã chia hàng" if tp.docstatus == 1 else ("Đã hủy" if tp.docstatus == 2 else "Nháp"),
				"docstatus": cint(tp.docstatus),
				"stock_entry": tp.stock_entry or "",
				"item_count": len(tp_items),
				"total_qty": sum(flt(r.transfer_qty) for r in tp_items),
			}
		)

	recent_transfers = [
		{
			"name": se.name,
			"posting_date": formatdate(se.posting_date) if se.posting_date else "",
			"stock_entry_type": se.stock_entry_type,
			"docstatus": cint(se.docstatus),
			"remarks": se.remarks or "",
		}
		for se in frappe.get_list(
			"Stock Entry",
			filters={"stock_entry_type": "Material Transfer"},
			fields=["name", "posting_date", "stock_entry_type", "docstatus", "remarks"],
			order_by="posting_date desc, creation desc",
			limit_page_length=15,
		)
	]

	matrix_rows.sort(key=lambda r: (-r["urgency"], -r["central_qty"], r["item_code"]))
	return {
		"stores": store_list,
		"rows": matrix_rows[:80],
		"transfer_plans": transfer_plans,
		"recent_transfers": recent_transfers,
	}


@frappe.whitelist()
def execute_store_transfer(allocations=None, note=None):
	"""Bước 3: Xuất chuyển hàng từ kho tổng về các chi nhánh (tạo ngầm Stock Entry Material Transfer)."""
	_require_warehouse_access()
	if isinstance(allocations, str):
		allocations = json.loads(allocations or "[]")
	clean = [
		a for a in (allocations or [])
		if a.get("item_code") and a.get("store_name") and flt(a.get("qty")) > 0
	]
	if not clean:
		frappe.throw("Vui lòng nhập số lượng cần chuyển về ít nhất 1 cửa hàng.")

	central = _central_warehouse()
	company = _company_for_warehouse(central)
	store_wh_map = dict(frappe.get_all("Retail Store", fields=["name", "warehouse"], as_list=True))

	total_by_item = {}
	se_items = []
	for row in clean:
		code = row["item_code"]
		qty = flt(row["qty"])
		t_wh = store_wh_map.get(row["store_name"])
		if not t_wh:
			frappe.throw(f"Không tìm thấy kho của cửa hàng {row['store_name']}.")
		total_by_item[code] = total_by_item.get(code, 0.0) + qty
		se_items.append(
			{
				"item_code": code,
				"qty": qty,
				"s_warehouse": central,
				"t_warehouse": t_wh,
				"use_serial_batch_fields": 0,
			}
		)

	for code, need in total_by_item.items():
		b = frappe.db.get_value("Bin", {"item_code": code, "warehouse": central}, ["actual_qty", "reserved_qty"], as_dict=True) or frappe._dict()
		avail = max(0.0, flt(b.actual_qty) - flt(b.reserved_qty))
		if need > avail + 1e-6:
			frappe.throw(f"Kho tổng không đủ tồn khả dụng cho {code}: cần {need:g}, còn {avail:g}.")

	se = frappe.get_doc(
		{
			"doctype": "Stock Entry",
			"stock_entry_type": "Material Transfer",
			"company": company,
			"posting_date": nowdate(),
			"remarks": note or "Chuyển hàng từ kho tổng về cửa hàng (Warehouse Hub)",
			"items": se_items,
		}
	)
	se.flags.ignore_permissions = True
	se.insert()
	se.submit()

	return {
		"name": se.name,
		"line_count": len(se.items),
		"total_qty": sum(flt(r.qty) for r in se.items),
	}
