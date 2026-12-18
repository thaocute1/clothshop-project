"""API cho Màn hình Kho & Chuỗi cung ứng (/warehouse-hub) — 3 bước tuần tự Zero-ERP."""

import json
import math

import frappe
from frappe.utils import add_days, cint, flt, format_datetime, formatdate, getdate, nowdate

from omni_retail.constants import ROLE_WAREHOUSE_MANAGER
from omni_retail.orders.dispatch import haversine_km
from omni_retail.stock.batch_utils import batch_balances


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
	central = frappe.db.get_single_value("Omni Retail Settings", "central_warehouse") or ""
	pending_po_count = frappe.db.count(
		"Purchase Order",
		{"docstatus": 1, "per_received": ["<", 100], "status": ["not in", ["Closed", "Cancelled"]]},
	)
	pending_mr_count = frappe.db.count(
		"Material Request",
		{"material_request_type": "Material Transfer", "docstatus": 1, "per_ordered": ["<", 100], "status": ["!=", "Stopped"]},
	)
	pending_returns_count = 0
	if frappe.db.exists("DocType", "Return Request"):
		ret_filters = {"request_type": "Trả hàng hoàn tiền", "status": "Chờ nhận hàng hoàn"}
		if central:
			pending_returns_count = frappe.db.sql(
				"""
				SELECT COUNT(*)
				FROM `tabReturn Request`
				WHERE request_type = 'Trả hàng hoàn tiền'
				  AND status = 'Chờ nhận hàng hoàn'
				  AND (return_method = 'Gửi vận chuyển về kho' OR return_warehouse = %s)
				""",
				(central,),
			)[0][0]
		else:
			pending_returns_count = frappe.db.count("Return Request", ret_filters)
	pending_plans_count = frappe.db.count("Purchase Plan", {"status": ["in", ["Chờ duyệt", "Đã tạo PO"]]})
	unbilled_pr_count = frappe.db.count(
		"Purchase Receipt",
		{"docstatus": 1, "is_return": 0, "per_billed": ["<", 100], "status": ["not in", ["Closed", "Cancelled"]]},
	)
	unpaid_pi_count = frappe.db.count(
		"Purchase Invoice",
		{"docstatus": 1, "is_return": 0, "outstanding_amount": [">", 0]},
	)

	return {
		"counts": counts,
		"seasonal_events": seasonal_events,
		"badges": {
			"pending_po_count": cint(pending_po_count),
			"pending_mr_count": cint(pending_mr_count),
			"pending_returns_count": cint(pending_returns_count),
			"pending_plans_count": cint(pending_plans_count),
			"unbilled_pr_count": cint(unbilled_pr_count),
			"unpaid_pi_count": cint(unpaid_pi_count),
			"pending_invoices_count": cint(unbilled_pr_count) + cint(unpaid_pi_count),
		},
	}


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
		LIMIT 500
		""",
		as_dict=True,
	)
	central = _central_warehouse()
	central_batches_map = batch_balances([r.item_code for r in quick_items], central)
	batch_rows = []
	item_name_map = {r.item_code: (r.item_name or r.item_code) for r in quick_items}
	for code, b_list in central_batches_map.items():
		for b in b_list:
			batch_rows.append(
				{
					"batch_no": b["batch_no"],
					"item_code": code,
					"item_name": item_name_map.get(code, code),
					"qty": flt(b["qty"]),
					"received_on": formatdate(b["received_on"]) if b.get("received_on") else "",
					"received_iso": str(b["received_on"]) if b.get("received_on") else "",
				}
			)
	batch_rows.sort(key=lambda x: (x["received_iso"] or "0000-00-00", x["batch_no"]), reverse=True)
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
		"central_batches": batch_rows,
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

	store_by_wh = {s["warehouse"]: s["display_name"] for s in store_list}
	wh_avail_map = dict(central_avail)
	material_requests = []
	for mr in frappe.get_all(
		"Material Request",
		filters={"material_request_type": "Material Transfer", "docstatus": 1, "per_ordered": ["<", 100], "status": ["!=", "Stopped"]},
		fields=["name", "transaction_date", "schedule_date", "set_from_warehouse", "set_warehouse", "per_ordered", "title"],
		order_by="schedule_date asc, creation asc",
		limit_page_length=30,
	):
		mr_items = frappe.get_all(
			"Material Request Item",
			filters={"parent": mr.name},
			fields=["name", "item_code", "item_name", "qty", "ordered_qty", "from_warehouse", "warehouse"],
			order_by="idx asc",
		)
		pending_lines = []
		can_fulfill_all = True
		for r in mr_items:
			pending = max(0.0, flt(r.qty) - flt(r.ordered_qty))
			if pending <= 0:
				continue
			avail = flt(wh_avail_map.get(r.item_code, 0.0))
			if pending > avail + 1e-6:
				can_fulfill_all = False
			pending_lines.append(
				{
					"item_code": r.item_code,
					"item_name": r.item_name or r.item_code,
					"pending_qty": pending,
					"central_avail": avail,
				}
			)
		if not pending_lines:
			continue
		material_requests.append(
			{
				"name": mr.name,
				"transaction_date": formatdate(mr.transaction_date) if mr.transaction_date else "",
				"schedule_date": formatdate(mr.schedule_date) if mr.schedule_date else "",
				"to_warehouse": mr.set_warehouse or "",
				"store_label": store_by_wh.get(mr.set_warehouse, mr.set_warehouse or ""),
				"reason": mr.title or "Yêu cầu bổ sung tồn kho",
				"total_pending_qty": sum(l["pending_qty"] for l in pending_lines),
				"can_fulfill": can_fulfill_all,
				"items": pending_lines,
			}
		)

	matrix_rows.sort(key=lambda r: (-r["urgency"], -r["central_qty"], r["item_code"]))
	return {
		"stores": store_list,
		"rows": matrix_rows[:200],
		"transfer_plans": transfer_plans,
		"recent_transfers": recent_transfers,
		"material_requests": material_requests,
	}


def _allocate_fifo_batches(item_code, qty, warehouse, batch_pool, has_batch_no=False):
	"""Chia số lượng xuất theo lô FIFO; nếu không dùng lô hoặc hết pool trả về [(batch_no, take)]."""
	remaining = flt(qty)
	allocated = []
	for batch in batch_pool.get(item_code, []):
		if remaining <= 1e-6:
			break
		avail = flt(batch.get("qty"))
		if avail <= 1e-6:
			continue
		take = min(avail, remaining)
		batch["qty"] = avail - take
		remaining -= take
		allocated.append((batch.get("batch_no"), take))

	if remaining > 1e-6:
		if has_batch_no and batch_pool.get(item_code):
			frappe.throw(f"Kho {warehouse} không đủ số lượng theo lô cho mã {item_code} (thiếu {remaining:g}).")
		allocated.append((None, remaining))
	return allocated


@frappe.whitelist()
def execute_store_transfer(allocations=None, note=None):
	"""Bước 3: Tạo & ghi sổ Transfer Plan (kèm phân bổ lô FIFO và Stock Entry Material Transfer)."""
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
	c_loc = frappe.db.get_value("Warehouse", central, ["latitude", "longitude"], as_dict=True) or frappe._dict()
	c_lat, c_lon = flt(c_loc.get("latitude")), flt(c_loc.get("longitude"))
	stores = frappe.get_all("Retail Store", fields=["name", "warehouse", "latitude", "longitude"])
	store_map = {s.name: s for s in stores}

	total_by_item = {}
	for row in clean:
		code = row["item_code"]
		qty = flt(row["qty"])
		st = store_map.get(row["store_name"])
		t_wh = st.warehouse if st else None
		if not t_wh:
			frappe.throw(f"Không tìm thấy kho của cửa hàng {row['store_name']}.")
		if t_wh == central:
			frappe.throw("Kho đích không được trùng với kho tổng.")
		total_by_item[code] = total_by_item.get(code, 0.0) + qty

	for code, need in total_by_item.items():
		b = frappe.db.get_value("Bin", {"item_code": code, "warehouse": central}, ["actual_qty", "reserved_qty"], as_dict=True) or frappe._dict()
		avail = max(0.0, flt(b.actual_qty) - flt(b.reserved_qty))
		if need > avail + 1e-6:
			frappe.throw(f"Kho tổng không đủ tồn khả dụng cho {code}: cần {need:g}, còn {avail:g}.")

	item_codes = list(total_by_item.keys())
	batch_pool = batch_balances(item_codes, central)
	has_batch_map = {
		r.name: cint(r.has_batch_no)
		for r in frappe.get_all("Item", filters={"name": ["in", item_codes]}, fields=["name", "has_batch_no"])
	}
	target_whs = list({store_map[r["store_name"]].warehouse for r in clean})
	store_bins = {
		(b.item_code, b.warehouse): flt(b.actual_qty)
		for b in frappe.get_all(
			"Bin",
			filters={"warehouse": ["in", target_whs], "item_code": ["in", item_codes]},
			fields=["item_code", "warehouse", "actual_qty"],
		)
	}

	tp_rows = []
	for row in clean:
		code = row["item_code"]
		qty = flt(row["qty"])
		st = store_map[row["store_name"]]
		t_wh = st.warehouse
		dist_km = (
			round(haversine_km(c_lat, c_lon, st.latitude, st.longitude), 2)
			if c_lat and c_lon and st.latitude is not None and st.longitude is not None
			else 0.0
		)
		cur_qty = store_bins.get((code, t_wh), 0.0)
		for batch_no, take in _allocate_fifo_batches(code, qty, central, batch_pool, has_batch_no=bool(has_batch_map.get(code))):
			tp_rows.append(
				{
					"item_code": code,
					"from_warehouse": central,
					"to_warehouse": t_wh,
					"current_qty": cur_qty,
					"suggested_qty": qty,
					"transfer_qty": take,
					"batch_no": batch_no,
					"distance_km": dist_km,
					"allocation_reason": (note or "Điều chuyển từ kho tổng về chi nhánh (Warehouse Hub)").strip(),
				}
			)

	plan = frappe.get_doc(
		{
			"doctype": "Transfer Plan",
			"posting_date": nowdate(),
			"central_warehouse": central,
			"company": company,
			"items": tp_rows,
		}
	)
	plan.flags.ignore_permissions = True
	plan.insert(ignore_permissions=True)
	plan.submit()
	plan.reload()

	return {
		"name": plan.stock_entry,
		"transfer_plan": plan.name,
		"line_count": len(plan.items),
		"total_qty": sum(flt(r.transfer_qty) for r in plan.items),
		"batches": [
			{"item_code": r.item_code, "to_warehouse": r.to_warehouse, "qty": flt(r.transfer_qty), "batch_no": r.batch_no or ""}
			for r in plan.items
		],
	}


@frappe.whitelist()
def fulfill_material_request(mr_name):
	"""Bước 3: Xuất chuyển kho theo yêu cầu bổ sung (Material Request) từ chi nhánh."""
	_require_warehouse_access()
	if not mr_name or not frappe.db.exists("Material Request", mr_name):
		frappe.throw("Không tìm thấy yêu cầu bổ sung từ chi nhánh.")

	mr = frappe.get_doc("Material Request", mr_name)
	if mr.docstatus != 1 or mr.material_request_type != "Material Transfer":
		frappe.throw("Chỉ xử lý được Yêu cầu điều chuyển đã xác nhận.")
	if flt(mr.per_ordered) >= 100 or mr.status == "Stopped":
		frappe.throw("Yêu cầu bổ sung này đã được xử lý xong hoặc đã đóng.")

	central = _central_warehouse()
	company = mr.company or _company_for_warehouse(central)
	pending_rows = []
	total_by_item = {}
	for row in mr.items:
		pending = max(0.0, flt(row.qty) - flt(row.ordered_qty))
		if pending <= 0:
			continue
		s_wh = row.from_warehouse or mr.set_from_warehouse or central
		t_wh = row.warehouse or mr.set_warehouse
		if not t_wh or s_wh == t_wh:
			frappe.throw(f"Kho nguồn/đích không hợp lệ ở dòng {row.item_code}.")
		pending_rows.append((row, pending, s_wh, t_wh))
		key = (row.item_code, s_wh)
		total_by_item[key] = total_by_item.get(key, 0.0) + pending

	if not pending_rows:
		frappe.throw("Yêu cầu này không còn sản phẩm chờ xuất.")

	for (code, s_wh), need in total_by_item.items():
		b = frappe.db.get_value("Bin", {"item_code": code, "warehouse": s_wh}, ["actual_qty", "reserved_qty"], as_dict=True) or frappe._dict()
		avail = max(0.0, flt(b.actual_qty) - flt(b.reserved_qty))
		if need > avail + 1e-6:
			frappe.throw(f"Kho {s_wh} không đủ tồn khả dụng cho {code}: cần {need:g}, còn {avail:g}.")

	item_codes = list({code for code, _ in total_by_item})
	has_batch_map = {
		r.name: cint(r.has_batch_no)
		for r in frappe.get_all("Item", filters={"name": ["in", item_codes]}, fields=["name", "has_batch_no"])
	}
	batch_pools = {}
	for s_wh in {s for _, _, s, _ in pending_rows}:
		batch_pools[s_wh] = batch_balances(item_codes, s_wh)

	se_items = []
	for row, pending, s_wh, t_wh in pending_rows:
		for batch_no, take in _allocate_fifo_batches(
			row.item_code, pending, s_wh, batch_pools[s_wh], has_batch_no=bool(has_batch_map.get(row.item_code))
		):
			se_items.append(
				{
					"item_code": row.item_code,
					"qty": take,
					"s_warehouse": s_wh,
					"t_warehouse": t_wh,
					"material_request": mr.name,
					"material_request_item": row.name,
					"batch_no": batch_no,
					"use_serial_batch_fields": 1 if batch_no else 0,
				}
			)

	se = frappe.get_doc(
		{
			"doctype": "Stock Entry",
			"stock_entry_type": "Material Transfer",
			"company": company,
			"posting_date": nowdate(),
			"remarks": f"Xuất chuyển theo yêu cầu chi nhánh {mr.name}",
			"items": se_items,
		}
	)
	se.flags.ignore_permissions = True
	se.insert(ignore_permissions=True)
	se.submit()

	return {
		"name": se.name,
		"material_request": mr.name,
		"total_qty": sum(flt(r.qty) for r in se.items),
	}


@frappe.whitelist()
def get_warehouse_returns():
	"""Bước 4: Danh sách hàng hoàn khách gửi vận chuyển về Kho tổng chờ xác nhận & đã nhận gần đây."""
	_require_warehouse_access()
	if not frappe.db.exists("DocType", "Return Request"):
		return {"pending": [], "recent": []}
	central = _central_warehouse()

	def _serialize(rows):
		out = []
		for rr in rows:
			items = frappe.get_all(
				"Return Request Item",
				filters={"parent": rr.name},
				fields=["item_code", "item_name", "return_qty", "rate"],
				order_by="idx asc",
			)
			shipper_name = frappe.utils.get_fullname(rr.return_shipper) if rr.get("return_shipper") else ""
			out.append(
				{
					"name": rr.name,
					"sales_order": rr.sales_order,
					"customer_name": rr.customer_name or "Khách hàng",
					"return_method": rr.return_method or "",
					"return_warehouse": rr.return_warehouse or central,
					"status": rr.status,
					"reason": rr.reason or "",
					"shipper_name": shipper_name,
					"shipper_picked_on": format_datetime(rr.shipper_picked_on, "dd/MM/yyyy HH:mm") if rr.get("shipper_picked_on") else "",
					"received_on": format_datetime(rr.received_on, "dd/MM/yyyy HH:mm") if rr.get("received_on") else "",
					"received_by": frappe.utils.get_fullname(rr.received_by) if rr.get("received_by") else "",
					"refund_amount": flt(rr.refund_amount),
					"items": [
						{
							"item_code": it.item_code,
							"item_name": it.item_name or it.item_code,
							"qty": flt(it.return_qty),
						}
						for it in items
						if flt(it.return_qty) > 0
					],
				}
			)
		return out

	pending_rows = frappe.db.sql(
		"""
		SELECT name, sales_order, customer_name, return_method, return_warehouse, status,
			reason, return_shipper, shipper_picked_on, received_on, received_by, refund_amount
		FROM `tabReturn Request`
		WHERE request_type = 'Trả hàng hoàn tiền'
		  AND status = 'Chờ nhận hàng hoàn'
		  AND (return_method = 'Gửi vận chuyển về kho' OR return_warehouse = %s)
		ORDER BY COALESCE(shipper_picked_on, modified) ASC
		LIMIT 50
		""",
		(central,),
		as_dict=True,
	)
	recent_rows = frappe.db.sql(
		"""
		SELECT name, sales_order, customer_name, return_method, return_warehouse, status,
			reason, return_shipper, shipper_picked_on, received_on, received_by, refund_amount
		FROM `tabReturn Request`
		WHERE request_type = 'Trả hàng hoàn tiền'
		  AND status IN ('Chờ hoàn tiền', 'Đã hoàn tiền')
		  AND (return_method = 'Gửi vận chuyển về kho' OR return_warehouse = %s)
		ORDER BY COALESCE(received_on, modified) DESC
		LIMIT 15
		""",
		(central,),
		as_dict=True,
	)
	return {"pending": _serialize(pending_rows), "recent": _serialize(recent_rows)}


def perform_quick_stock_audit(warehouse, item_code, counted_qty, batch_no=None, reason=None):
	"""Kiểm kê điều chỉnh tồn kho thực tế qua Stock Entry (hỗ trợ cả SKU quản lý theo lô FIFO)."""
	if not frappe.db.exists("Warehouse", warehouse) or not frappe.db.exists("Item", item_code):
		frappe.throw("Kho hoặc sản phẩm không hợp lệ.")

	target_qty = flt(counted_qty)
	if target_qty < 0:
		frappe.throw("Số lượng kiểm kê không được âm.")

	cur_qty = flt(frappe.db.get_value("Bin", {"item_code": item_code, "warehouse": warehouse}, "actual_qty"))
	diff = target_qty - cur_qty
	if abs(diff) < 1e-6:
		return {"changed": False, "actual_qty": cur_qty, "message": "Số lượng khớp hệ thống, không cần điều chỉnh."}

	company = _company_for_warehouse(warehouse)
	item_doc = frappe.get_cached_doc("Item", item_code)
	se_type = "Material Receipt" if diff > 0 else "Material Issue"
	has_batch = bool(cint(item_doc.has_batch_no))
	clean_batch = (batch_no or "").strip() or None
	if clean_batch:
		b_item = frappe.db.get_value("Batch", clean_batch, "item")
		if b_item != item_code:
			frappe.throw(f"Lô {clean_batch} không thuộc mã hàng {item_code}.")

	se_items = []
	if diff > 0:
		basic_rate = flt(item_doc.valuation_rate) or flt(item_doc.last_purchase_rate) or 100000
		row = {
			"item_code": item_code,
			"qty": abs(diff),
			"t_warehouse": warehouse,
			"basic_rate": basic_rate,
			"use_serial_batch_fields": 1 if (clean_batch and has_batch) else 0,
		}
		if clean_batch and has_batch:
			row["batch_no"] = clean_batch
		se_items.append(row)
	else:
		need = abs(diff)
		if has_batch:
			batches = batch_balances([item_code], warehouse).get(item_code, [])
			if clean_batch:
				avail_batch = next((flt(b["qty"]) for b in batches if b["batch_no"] == clean_batch), 0.0)
				if need > avail_batch + 1e-6:
					frappe.throw(f"Lô {clean_batch} tại {warehouse} chỉ còn {avail_batch:g}, không đủ trừ {need:g}.")
				se_items.append(
					{
						"item_code": item_code,
						"qty": need,
						"s_warehouse": warehouse,
						"batch_no": clean_batch,
						"use_serial_batch_fields": 1,
					}
				)
			elif batches:
				for b_no, take in _allocate_fifo_batches(item_code, need, warehouse, {item_code: batches}, has_batch_no=True):
					se_items.append(
						{
							"item_code": item_code,
							"qty": take,
							"s_warehouse": warehouse,
							"batch_no": b_no,
							"use_serial_batch_fields": 1 if b_no else 0,
						}
					)
			else:
				se_items.append({"item_code": item_code, "qty": need, "s_warehouse": warehouse, "use_serial_batch_fields": 0})
		else:
			se_items.append({"item_code": item_code, "qty": need, "s_warehouse": warehouse, "use_serial_batch_fields": 0})

	se = frappe.get_doc(
		{
			"doctype": "Stock Entry",
			"stock_entry_type": se_type,
			"company": company,
			"posting_date": nowdate(),
			"remarks": (reason or "").strip() or f"Kiểm kê điều chỉnh tồn ({cur_qty:g} -> {target_qty:g})",
			"items": se_items,
		}
	)
	se.flags.ignore_permissions = True
	se.insert(ignore_permissions=True)
	se.submit()
	new_qty = flt(frappe.db.get_value("Bin", {"item_code": item_code, "warehouse": warehouse}, "actual_qty"))
	return {"changed": True, "stock_entry": se.name, "previous_qty": cur_qty, "actual_qty": new_qty}


@frappe.whitelist()
def get_stock_audit_items(warehouse=None, search=""):
	"""Bước 4: Danh sách tồn kho để kiểm kê nhanh & lịch sử điều chỉnh kiểm kê gần đây."""
	_require_warehouse_access()
	central = _central_warehouse()
	stores = frappe.get_all(
		"Retail Store",
		filters={"is_active": 1},
		fields=["name", "store_name", "warehouse"],
		order_by="store_name asc",
	)
	warehouses = [{"value": central, "label": "Kho trung tâm MODAURA"}]
	wh_labels = {central: "Kho trung tâm MODAURA"}
	for st in stores:
		if st.warehouse:
			lbl = st.store_name or st.name
			warehouses.append({"value": st.warehouse, "label": lbl})
			wh_labels[st.warehouse] = lbl

	target_wh = warehouse if warehouse and warehouse in wh_labels else central
	q = (search or "").strip().lower()

	items = frappe.db.sql(
		"""
		SELECT i.name AS item_code, i.item_name, COALESCE(i.item_group, '') AS item_group,
			COALESCE(i.has_batch_no, 0) AS has_batch_no,
			COALESCE(b.actual_qty, 0) AS actual_qty,
			COALESCE(b.reserved_qty, 0) AS reserved_qty
		FROM `tabItem` i
		LEFT JOIN `tabBin` b ON b.item_code = i.name AND b.warehouse = %s
		WHERE i.disabled = 0 AND i.has_variants = 0 AND i.is_stock_item = 1
		ORDER BY COALESCE(b.actual_qty, 0) DESC, i.name ASC
		LIMIT 300
		""",
		(target_wh,),
		as_dict=True,
	)
	filtered = []
	for it in items:
		if q and q not in it.item_code.lower() and q not in (it.item_name or "").lower() and q not in (it.item_group or "").lower():
			continue
		filtered.append(it)

	batches_map = batch_balances([r.item_code for r in filtered if cint(r.has_batch_no)], target_wh)
	rows = [
		{
			"item_code": r.item_code,
			"item_name": r.item_name or r.item_code,
			"item_group": r.item_group,
			"has_batch_no": cint(r.has_batch_no),
			"actual_qty": flt(r.actual_qty),
			"reserved_qty": flt(r.reserved_qty),
			"batches": [
				{"batch_no": b["batch_no"], "qty": flt(b["qty"])}
				for b in batches_map.get(r.item_code, [])
			],
		}
		for r in filtered
	]

	recent_audits = []
	for se in frappe.get_all(
		"Stock Entry",
		filters={"docstatus": 1, "stock_entry_type": ["in", ["Material Receipt", "Material Issue"]], "remarks": ["like", "%Kiểm kê%"]},
		fields=["name", "posting_date", "stock_entry_type", "from_warehouse", "to_warehouse", "remarks"],
		order_by="posting_date desc, creation desc",
		limit_page_length=15,
	):
		se_items = frappe.get_all("Stock Entry Detail", filters={"parent": se.name}, fields=["item_code", "qty"])
		is_gain = se.stock_entry_type == "Material Receipt"
		wh_code = se.to_warehouse if is_gain else se.from_warehouse
		qty_sum = sum(flt(d.qty) for d in se_items)
		recent_audits.append(
			{
				"name": se.name,
				"posting_date": formatdate(se.posting_date) if se.posting_date else "",
				"warehouse": wh_labels.get(wh_code, wh_code or ""),
				"item_codes": ", ".join(sorted({d.item_code for d in se_items})),
				"variance_qty": qty_sum if is_gain else -qty_sum,
				"remarks": se.remarks or "",
			}
		)

	return {
		"warehouses": warehouses,
		"selected_warehouse": target_wh,
		"rows": rows,
		"recent_audits": recent_audits,
	}


@frappe.whitelist()
def warehouse_quick_stock_audit(warehouse, item_code, counted_qty, batch_no=None, reason=None):
	"""Bước 4: Quản lý kho cập nhật số lượng kiểm kê thực tế."""
	_require_warehouse_access()
	return perform_quick_stock_audit(warehouse, item_code, counted_qty, batch_no=batch_no, reason=reason)


# =============================================================================
# BƯỚC 5: HÓA ĐƠN MUA HÀNG (PURCHASE INVOICE) & THANH TOÁN NHÀ CUNG CẤP
# =============================================================================
@frappe.whitelist()
def get_purchase_invoices_hub(status_filter="all", supplier=None, search=""):
	"""Bước 5: Tổng hợp phiếu nhập chưa xuất HĐ, đơn PO chưa xuất HĐ và danh sách Purchase Invoice."""
	_require_warehouse_access()
	today = getdate(nowdate())

	# 1. Phiếu nhập kho (PR) đã submit nhưng chưa lập hóa đơn đủ
	raw_prs = frappe.get_all(
		"Purchase Receipt",
		filters={"docstatus": 1, "is_return": 0, "per_billed": ["<", 100], "status": ["not in", ["Closed", "Cancelled"]]},
		fields=["name", "supplier", "posting_date", "grand_total", "per_billed", "remarks"],
		order_by="posting_date desc, creation desc",
		limit_page_length=40,
	)
	pr_names = [r.name for r in raw_prs]
	pr_items_map = {}
	if pr_names:
		for row in frappe.get_all(
			"Purchase Receipt Item",
			filters={"parent": ["in", pr_names]},
			fields=["parent", "name", "item_code", "item_name", "qty", "rate", "amount", "billed_amt", "purchase_order"],
			order_by="idx asc",
			limit_page_length=1000,
		):
			pr_items_map.setdefault(row.parent, []).append(
				{
					"detail_name": row.name,
					"item_code": row.item_code,
					"item_name": row.item_name or row.item_code,
					"qty": flt(row.qty),
					"rate": flt(row.rate),
					"amount": flt(row.amount),
					"purchase_order": row.purchase_order or "",
				}
			)

	unbilled_prs = []
	for r in raw_prs:
		unbilled_pct = max(0.0, 100.0 - flt(r.per_billed))
		est_unbilled = round(flt(r.grand_total) * unbilled_pct / 100.0)
		unbilled_prs.append(
			{
				"name": r.name,
				"supplier": r.supplier,
				"posting_date": formatdate(r.posting_date) if r.posting_date else "",
				"posting_date_iso": str(r.posting_date or ""),
				"grand_total": round(flt(r.grand_total)),
				"unbilled_amount": est_unbilled,
				"per_billed": round(flt(r.per_billed), 1),
				"remarks": r.remarks or "",
				"items": pr_items_map.get(r.name, []),
			}
		)

	# 2. Đơn đặt hàng (PO) đã submit nhưng chưa xuất hóa đơn đủ
	raw_pos = frappe.get_all(
		"Purchase Order",
		filters={"docstatus": 1, "per_billed": ["<", 100], "status": ["not in", ["Closed", "Cancelled"]]},
		fields=["name", "supplier", "transaction_date", "grand_total", "per_received", "per_billed"],
		order_by="transaction_date desc, creation desc",
		limit_page_length=30,
	)
	unbilled_pos = [
		{
			"name": p.name,
			"supplier": p.supplier,
			"transaction_date": formatdate(p.transaction_date) if p.transaction_date else "",
			"grand_total": round(flt(p.grand_total)),
			"per_received": round(flt(p.per_received), 1),
			"per_billed": round(flt(p.per_billed), 1),
		}
		for p in raw_pos
	]

	# 3. Toàn bộ Hóa đơn mua hàng (Purchase Invoice)
	raw_pis = frappe.get_all(
		"Purchase Invoice",
		fields=[
			"name",
			"supplier",
			"bill_no",
			"bill_date",
			"posting_date",
			"due_date",
			"grand_total",
			"outstanding_amount",
			"status",
			"docstatus",
			"is_return",
			"return_against",
			"update_stock",
			"remarks",
		],
		order_by="posting_date desc, creation desc",
		limit_page_length=120,
	)
	pi_names = [p.name for p in raw_pis]
	pi_item_counts = {}
	if pi_names:
		for row in frappe.db.sql(
			"SELECT parent, COUNT(*) AS cnt FROM `tabPurchase Invoice Item` WHERE parent IN %s GROUP BY parent",
			(pi_names,),
			as_dict=True,
		):
			pi_item_counts[row.parent] = cint(row.cnt)

	all_invoices = []
	summary = {
		"unbilled_pr_count": len(unbilled_prs),
		"unbilled_pr_amount": sum(p["unbilled_amount"] for p in unbilled_prs),
		"unpaid_count": 0,
		"unpaid_amount": 0,
		"overdue_count": 0,
		"draft_count": 0,
		"paid_count": 0,
		"paid_amount": 0,
		"return_cancel_count": 0,
		"total_count": 0,
	}

	q = (search or "").strip().lower()
	for p in raw_pis:
		gt = round(flt(p.grand_total))
		out_amt = round(flt(p.outstanding_amount)) if p.docstatus == 1 else gt
		paid_amt = max(0, gt - out_amt) if (p.docstatus == 1 and not cint(p.is_return)) else 0
		is_overdue = bool(
			p.docstatus == 1
			and not cint(p.is_return)
			and out_amt > 0
			and p.due_date
			and getdate(p.due_date) < today
		)

		if p.docstatus == 0:
			bucket = "draft"
			status_vi = "Nháp"
			summary["draft_count"] += 1
		elif p.docstatus == 2:
			bucket = "return_cancel"
			status_vi = "Đã hủy"
			summary["return_cancel_count"] += 1
		elif cint(p.is_return):
			bucket = "return_cancel"
			status_vi = "Trả hàng NCC"
			summary["return_cancel_count"] += 1
		elif out_amt <= 0:
			bucket = "paid"
			status_vi = "Đã thanh toán"
			summary["paid_count"] += 1
			summary["paid_amount"] += gt
		elif is_overdue:
			bucket = "overdue"
			status_vi = "Quá hạn"
			summary["unpaid_count"] += 1
			summary["unpaid_amount"] += out_amt
			summary["overdue_count"] += 1
		else:
			bucket = "unpaid"
			status_vi = "Trả một phần" if paid_amt > 0 else "Chờ thanh toán"
			summary["unpaid_count"] += 1
			summary["unpaid_amount"] += out_amt

		summary["total_count"] += 1
		inv_obj = {
			"name": p.name,
			"supplier": p.supplier,
			"bill_no": p.bill_no or "",
			"bill_date": formatdate(p.bill_date) if p.bill_date else "",
			"posting_date": formatdate(p.posting_date) if p.posting_date else "",
			"due_date": formatdate(p.due_date) if p.due_date else "",
			"grand_total": gt,
			"outstanding_amount": out_amt,
			"paid_amount": paid_amt,
			"status": p.status,
			"status_vi": status_vi,
			"bucket": bucket,
			"docstatus": cint(p.docstatus),
			"is_return": cint(p.is_return),
			"return_against": p.return_against or "",
			"update_stock": cint(p.update_stock),
			"item_count": pi_item_counts.get(p.name, 0),
			"remarks": p.remarks or "",
		}
		if supplier and p.supplier != supplier:
			continue
		if status_filter and status_filter != "all":
			if status_filter == "unpaid" and bucket not in ("unpaid", "overdue"):
				continue
			elif status_filter != "unpaid" and bucket != status_filter:
				continue
		if q:
			hay = f"{p.name} {p.supplier} {p.bill_no or ''} {p.remarks or ''}".lower()
			if q not in hay:
				continue
		all_invoices.append(inv_obj)

	suppliers = frappe.get_all("Supplier", filters={"disabled": 0}, pluck="name", order_by="name asc")
	items_catalog = frappe.db.sql(
		"""
		SELECT i.name AS item_code, i.item_name, i.item_group,
		       COALESCE(
		           (SELECT ip.price_list_rate FROM `tabItem Price` ip WHERE ip.item_code=i.name AND ip.buying=1 LIMIT 1),
		           NULLIF(i.last_purchase_rate, 0),
		           NULLIF(i.valuation_rate, 0),
		           100000
		       ) AS default_rate
		FROM `tabItem` i
		WHERE i.has_variants = 0 AND i.disabled = 0 AND i.is_stock_item = 1
		ORDER BY i.item_name ASC
		LIMIT 300
		""",
		as_dict=True,
	)

	return {
		"summary": summary,
		"unbilled_prs": unbilled_prs,
		"unbilled_pos": unbilled_pos,
		"invoices": all_invoices,
		"suppliers": suppliers,
		"items_catalog": items_catalog,
		"today": str(today),
	}


@frappe.whitelist()
def get_purchase_invoice_detail(invoice_name):
	"""Chi tiết 1 Purchase Invoice kèm sản phẩm, phiếu thanh toán và bút toán sổ cái GL."""
	_require_warehouse_access()
	if not invoice_name or not frappe.db.exists("Purchase Invoice", invoice_name):
		frappe.throw("Không tìm thấy Hóa đơn mua hàng.")

	doc = frappe.get_doc("Purchase Invoice", invoice_name)
	items = [
		{
			"name": r.name,
			"item_code": r.item_code,
			"item_name": r.item_name or r.item_code,
			"qty": flt(r.qty),
			"rate": flt(r.rate),
			"amount": round(flt(r.amount)),
			"warehouse": r.warehouse or "",
			"purchase_order": r.purchase_order or "",
			"purchase_receipt": r.purchase_receipt or "",
		}
		for r in doc.items
	]

	payments = frappe.db.sql(
		"""
		SELECT pe.name, pe.posting_date, pe.mode_of_payment, pe.reference_no,
		       per.allocated_amount, pe.docstatus
		FROM `tabPayment Entry Reference` per
		INNER JOIN `tabPayment Entry` pe ON pe.name = per.parent
		WHERE per.reference_doctype = 'Purchase Invoice'
		  AND per.reference_name = %s
		  AND pe.docstatus < 2
		ORDER BY pe.posting_date DESC, pe.creation DESC
		""",
		(doc.name,),
		as_dict=True,
	)
	for pm in payments:
		pm["posting_date"] = formatdate(pm["posting_date"]) if pm.get("posting_date") else ""
		pm["allocated_amount"] = round(flt(pm.get("allocated_amount")))

	gl_entries = frappe.get_all(
		"GL Entry",
		filters={"voucher_type": "Purchase Invoice", "voucher_no": doc.name, "is_cancelled": 0},
		fields=["account", "debit", "credit", "remarks"],
		order_by="creation asc",
	)
	for g in gl_entries:
		g["debit"] = round(flt(g.get("debit")))
		g["credit"] = round(flt(g.get("credit")))

	return {
		"name": doc.name,
		"supplier": doc.supplier,
		"bill_no": doc.bill_no or "",
		"bill_date": formatdate(doc.bill_date) if doc.bill_date else "",
		"posting_date": formatdate(doc.posting_date) if doc.posting_date else "",
		"due_date": formatdate(doc.due_date) if doc.due_date else "",
		"grand_total": round(flt(doc.grand_total)),
		"outstanding_amount": round(flt(doc.outstanding_amount)),
		"status": doc.status,
		"docstatus": cint(doc.docstatus),
		"is_return": cint(doc.is_return),
		"return_against": doc.return_against or "",
		"update_stock": cint(doc.update_stock),
		"remarks": doc.remarks or "",
		"items": items,
		"payments": payments,
		"gl_entries": gl_entries,
	}


@frappe.whitelist()
def create_purchase_invoice(
	source_type="pr",
	source_name=None,
	supplier=None,
	bill_no=None,
	bill_date=None,
	posting_date=None,
	due_date=None,
	update_stock=0,
	submit_now=1,
	items=None,
	remarks=None,
):
	"""Tạo Hóa đơn mua hàng từ Phiếu nhập kho (PR), Đơn đặt hàng (PO) hoặc tạo tự do."""
	_require_warehouse_access()
	if isinstance(items, str):
		items = json.loads(items or "[]")

	central = _central_warehouse()
	company = _company_for_warehouse(central)
	credit_to = frappe.get_cached_value("Company", company, "default_payable_account")
	p_date = getdate(posting_date) if posting_date else getdate(nowdate())
	d_date = getdate(due_date) if due_date else add_days(p_date, 15)

	if source_type == "pr" and source_name:
		if not frappe.db.exists("Purchase Receipt", source_name):
			frappe.throw("Không tìm thấy Phiếu nhập kho.")
		from erpnext.stock.doctype.purchase_receipt.purchase_receipt import make_purchase_invoice

		pi = make_purchase_invoice(source_name)
		if items:
			override = {r["item_code"]: r for r in items if r.get("item_code")}
			kept = []
			for row in pi.items:
				ov = override.get(row.item_code)
				if ov:
					q = flt(ov.get("qty"))
					if q <= 0:
						continue
					row.qty = q
					if flt(ov.get("rate")) > 0:
						row.rate = flt(ov.get("rate"))
					kept.append(row)
			if kept:
				pi.set("items", kept)
	elif source_type == "po" and source_name:
		if not frappe.db.exists("Purchase Order", source_name):
			frappe.throw("Không tìm thấy Đơn đặt hàng.")
		from erpnext.buying.doctype.purchase_order.purchase_order import make_purchase_invoice

		pi = make_purchase_invoice(source_name)
	else:
		if not supplier or not frappe.db.exists("Supplier", supplier):
			frappe.throw("Vui lòng chọn nhà cung cấp.")
		valid_items = [r for r in (items or []) if r.get("item_code") and flt(r.get("qty")) > 0]
		if not valid_items:
			frappe.throw("Vui lòng thêm ít nhất 1 sản phẩm với số lượng lớn hơn 0.")
		pi_items = []
		for r in valid_items:
			it = frappe.get_cached_doc("Item", r["item_code"])
			rate = flt(r.get("rate")) or flt(it.last_purchase_rate) or flt(it.valuation_rate) or 100000
			pi_items.append(
				{
					"item_code": r["item_code"],
					"qty": flt(r["qty"]),
					"rate": rate,
					"warehouse": central,
					"uom": it.stock_uom,
					"conversion_factor": 1,
				}
			)
		pi = frappe.get_doc(
			{
				"doctype": "Purchase Invoice",
				"supplier": supplier,
				"company": company,
				"credit_to": credit_to,
				"update_stock": cint(update_stock),
				"set_warehouse": central if cint(update_stock) else None,
				"items": pi_items,
			}
		)

	pi.company = company
	if credit_to:
		pi.credit_to = credit_to
	pi.posting_date = p_date
	pi.set_posting_time = 1
	pi.due_date = d_date if d_date >= p_date else p_date
	if bill_no:
		pi.bill_no = str(bill_no).strip()
	if bill_date:
		pi.bill_date = getdate(bill_date)
	if remarks:
		pi.remarks = str(remarks).strip()

	pi.flags.ignore_permissions = True
	pi.insert()
	if cint(submit_now):
		pi.submit()

	return {
		"name": pi.name,
		"status": pi.status,
		"docstatus": cint(pi.docstatus),
		"grand_total": round(flt(pi.grand_total)),
		"outstanding_amount": round(flt(pi.outstanding_amount)),
	}


@frappe.whitelist()
def submit_purchase_invoice(invoice_name):
	"""Xác nhận (Submit) hóa đơn mua hàng nháp."""
	_require_warehouse_access()
	if not invoice_name or not frappe.db.exists("Purchase Invoice", invoice_name):
		frappe.throw("Không tìm thấy Hóa đơn mua hàng.")
	doc = frappe.get_doc("Purchase Invoice", invoice_name)
	if doc.docstatus != 0:
		frappe.throw("Chỉ xác nhận được hóa đơn đang ở trạng thái Nháp.")
	doc.flags.ignore_permissions = True
	doc.submit()
	return {"name": doc.name, "status": doc.status, "grand_total": round(flt(doc.grand_total))}


@frappe.whitelist()
def cancel_or_delete_purchase_invoice(invoice_name):
	"""Xóa hóa đơn Nháp hoặc Hủy (Cancel) hóa đơn đã xác nhận."""
	_require_warehouse_access()
	if not invoice_name or not frappe.db.exists("Purchase Invoice", invoice_name):
		frappe.throw("Không tìm thấy Hóa đơn mua hàng.")
	doc = frappe.get_doc("Purchase Invoice", invoice_name)
	doc.flags.ignore_permissions = True
	if doc.docstatus == 0:
		frappe.delete_doc("Purchase Invoice", doc.name, ignore_permissions=True)
		return {"name": invoice_name, "action": "deleted"}
	if doc.docstatus == 1:
		doc.cancel()
		return {"name": invoice_name, "action": "cancelled"}
	frappe.throw("Hóa đơn đã được hủy trước đó.")


@frappe.whitelist()
def pay_purchase_invoice(invoice_name, amount=None, mode_of_payment="Chuyển khoản", posting_date=None, reference_no=None):
	"""Ghi nhận thanh toán (toàn phần hoặc một phần) cho Hóa đơn mua hàng -> tạo Payment Entry."""
	_require_warehouse_access()
	if not invoice_name or not frappe.db.exists("Purchase Invoice", invoice_name):
		frappe.throw("Không tìm thấy Hóa đơn mua hàng.")
	pi = frappe.get_doc("Purchase Invoice", invoice_name)
	if pi.docstatus != 1:
		frappe.throw("Hóa đơn phải ở trạng thái Đã xác nhận mới thanh toán được.")
	outstanding = flt(pi.outstanding_amount)
	if outstanding <= 0:
		frappe.throw("Hóa đơn này đã được thanh toán đủ.")

	pay_amt = flt(amount) if amount is not None and flt(amount) > 0 else outstanding
	if pay_amt > outstanding + 1:
		frappe.throw(f"Số tiền thanh toán ({pay_amt:,.0f} đ) vượt quá số tiền còn nợ ({outstanding:,.0f} đ).")
	pay_amt = min(pay_amt, outstanding)

	p_date = getdate(posting_date) if posting_date else getdate(nowdate())
	company = pi.company
	if mode_of_payment == "Tiền mặt":
		paid_from = frappe.get_cached_value("Company", company, "default_cash_account")
	else:
		paid_from = frappe.get_cached_value("Company", company, "default_bank_account")
	paid_to = pi.credit_to or frappe.get_cached_value("Company", company, "default_payable_account")

	pe = frappe.get_doc(
		{
			"doctype": "Payment Entry",
			"payment_type": "Pay",
			"company": company,
			"posting_date": p_date,
			"mode_of_payment": mode_of_payment or "Chuyển khoản",
			"party_type": "Supplier",
			"party": pi.supplier,
			"paid_from": paid_from,
			"paid_to": paid_to,
			"paid_amount": pay_amt,
			"received_amount": pay_amt,
			"reference_no": (reference_no or f"TT-{pi.name}").strip(),
			"reference_date": p_date,
			"references": [
				{
					"reference_doctype": "Purchase Invoice",
					"reference_name": pi.name,
					"total_amount": flt(pi.grand_total),
					"outstanding_amount": outstanding,
					"allocated_amount": pay_amt,
				}
			],
		}
	)
	pe.flags.ignore_permissions = True
	pe.insert()
	pe.submit()
	pi.reload()
	return {
		"payment_entry": pe.name,
		"invoice": pi.name,
		"paid_amount": round(pay_amt),
		"outstanding_amount": round(flt(pi.outstanding_amount)),
		"status": pi.status,
	}


@frappe.whitelist()
def create_purchase_invoice_return(invoice_name, items=None, remarks=None):
	"""Tạo Hóa đơn trả hàng NCC (Debit Note) từ Purchase Invoice đã xác nhận."""
	_require_warehouse_access()
	if not invoice_name or not frappe.db.exists("Purchase Invoice", invoice_name):
		frappe.throw("Không tìm thấy Hóa đơn mua hàng.")
	if isinstance(items, str):
		items = json.loads(items or "[]")

	from erpnext.accounts.doctype.purchase_invoice.purchase_invoice import make_debit_note

	dn = make_debit_note(invoice_name)
	if items:
		ret_map = {r["item_code"]: abs(flt(r.get("qty"))) for r in items if r.get("item_code") and abs(flt(r.get("qty"))) > 0}
		kept = []
		for row in dn.items:
			rq = ret_map.get(row.item_code, 0.0)
			if rq <= 0:
				continue
			row.qty = -rq
			kept.append(row)
		if not kept:
			frappe.throw("Vui lòng chọn ít nhất 1 sản phẩm có số lượng trả lớn hơn 0.")
		dn.set("items", kept)
	if remarks:
		dn.remarks = str(remarks).strip()
	dn.flags.ignore_permissions = True
	dn.insert()
	dn.submit()
	return {
		"name": dn.name,
		"return_against": invoice_name,
		"grand_total": round(flt(dn.grand_total)),
	}
