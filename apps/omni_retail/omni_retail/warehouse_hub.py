"""API cho Màn hình Kho & Chuỗi cung ứng (/warehouse-hub) — 3 bước tuần tự Zero-ERP."""

import hashlib
import json
import math
import re
from uuid import UUID

import frappe
from frappe.utils import add_days, cint, flt, format_datetime, formatdate, getdate, nowdate

from omni_retail.constants import CANCELLED, FAILED, ROLE_WAREHOUSE_MANAGER
from omni_retail.orders.dispatch import haversine_km
from omni_retail.stock.batch_utils import batch_balances
from omni_retail.omni_retail.doctype.transfer_plan.transfer_plan import build_transfer_rows


def _require_warehouse_access():
	roles = set(frappe.get_roles())
	if frappe.session.user != "Administrator" and not roles.intersection({"System Manager", ROLE_WAREHOUSE_MANAGER}):
		frappe.throw("Chỉ Quản lý kho hoặc Quản trị hệ thống mới có quyền thao tác màn hình Kho.", frappe.PermissionError)


def _use_current_stock_transaction():
	"""Start HTTP stock writes with a fresh snapshot for ERPNext's ledger and status queries."""
	if not getattr(frappe.local, "request", None) or getattr(frappe.flags, "omni_stock_transaction", False):
		return
	if frappe.db.transaction_writes:
		frappe.throw("Giao dịch đã có thay đổi trước khi ghi kho. Vui lòng gửi lại yêu cầu nhập kho riêng.")
	# Session checks may already have opened a REPEATABLE READ snapshot. Start the
	# write transaction at READ COMMITTED before locking or reading any stock documents.
	frappe.db.sql("SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED")
	frappe.db.rollback()
	frappe.flags.omni_stock_transaction = True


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
	warehouse = frappe.get_doc("Warehouse", central) if central else None
	pending_po_count = len(_receivable_purchase_orders(warehouse)) if warehouse and warehouse.has_permission("read") else 0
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


def _receivable_purchase_orders(warehouse):
	central = warehouse.name
	orders = frappe.get_list(
		"Purchase Order",
		filters={"company": warehouse.company, "docstatus": 1, "per_received": ["<", 100],
			"status": ["not in", ["Closed", "Cancelled", "On Hold"]]},
		fields=["name", "supplier", "supplier_name", "transaction_date", "schedule_date",
			"per_received", "grand_total", "currency"],
		order_by="schedule_date asc, creation desc",
		limit_page_length=0,
	)
	items_by_order = {}
	if orders:
		for row in frappe.get_all(
			"Purchase Order Item", filters={"parent": ["in", [po.name for po in orders]]},
			fields=["parent", "name", "idx", "item_code", "item_name", "qty", "received_qty", "rate", "uom",
				"warehouse", "delivered_by_supplier"],
			order_by="idx asc",
		):
			items_by_order.setdefault(row.parent, []).append(row)
	out_orders = []
	for po in orders:
		receipt_items = [{
			"purchase_order_item": row.name,
			"idx": row.idx,
			"item_code": row.item_code,
			"item_name": row.item_name or row.item_code,
			"ordered_qty": flt(row.qty),
			"received_qty": flt(row.received_qty),
			"pending_qty": max(0, flt(row.qty) - flt(row.received_qty)),
			"rate": flt(row.rate),
			"uom": row.uom,
		} for row in items_by_order.get(po.name, []) if not row.delivered_by_supplier
			and row.warehouse in (None, "", central)]
		pending_items = [row for row in receipt_items if row["pending_qty"] > 0]
		if pending_items:
			po.items = pending_items
			po.completed_items = [row for row in receipt_items if row["pending_qty"] == 0]
			po.transaction_date = formatdate(po.transaction_date) if po.transaction_date else ""
			po.schedule_date = formatdate(po.schedule_date) if po.schedule_date else ""
			out_orders.append(po)
	return out_orders


def _receipt_supplier_lot(receipt):
	if receipt.omni_supplier_lot:
		return receipt.omni_supplier_lot
	# Older portal and Desk receipts recorded this value in remarks.
	match = re.search(r"(?:^|\n| · )Mã lô NCC: ([^\n]*?)(?: · |\n|$)", receipt.remarks or "")
	return match[1].strip() if match else None


@frappe.whitelist()
def get_receivable_orders(receipt_search=None, receipt_start=0):
	"""Bước 2: Danh sách đơn đặt hàng NCC chờ nhận + NCC & SKU để nhập lô nhanh."""
	_require_warehouse_access()
	central = _central_warehouse()
	warehouse = frappe.get_doc("Warehouse", central)
	warehouse.check_permission("read")
	suppliers = frappe.get_list(
		"Supplier", filters={"disabled": 0}, fields=["name", "supplier_name"],
		order_by="supplier_name asc", limit_page_length=0,
	)
	quick_items = frappe.get_list(
		"Item", filters={"disabled": 0, "has_variants": 0, "is_stock_item": 1, "is_purchase_item": 1,
			"has_serial_no": 0},
		fields=["name as item_code", "item_name", "item_group", "stock_uom", "has_batch_no",
			"last_purchase_rate", "valuation_rate"],
		order_by="item_group asc, name asc", limit_page_length=0,
	)
	for row in quick_items:
		row.rate = flt(row.pop("last_purchase_rate")) or flt(row.pop("valuation_rate"))
	batch_items = frappe.get_list(
		"Item", filters={"has_batch_no": 1}, fields=["name", "item_name", "stock_uom"], limit_page_length=0,
	)
	batch_item_map = {row.name: row for row in batch_items}
	central_batches_map = batch_balances(list(batch_item_map), central)
	batch_names = {b["batch_no"] for balances in central_batches_map.values() for b in balances}
	batch_sources = {b.name: b.reference_name if b.reference_doctype == "Purchase Receipt" else None
		for b in frappe.get_list("Batch", filters={"name": ["in", list(batch_names)]},
			fields=["name", "reference_doctype", "reference_name"], limit_page_length=0)} if batch_names else {}
	receipt_names = {name for name in batch_sources.values() if name}
	supplier_lots = {receipt.name: _receipt_supplier_lot(receipt) for receipt in frappe.get_list("Purchase Receipt",
		filters={"name": ["in", list(receipt_names)]}, fields=["name", "omni_supplier_lot", "remarks"],
		limit_page_length=0)} if receipt_names else {}
	batch_rows = []
	for code, b_list in central_batches_map.items():
		for b in b_list:
			if b["batch_no"] not in batch_sources:
				continue
			source = batch_sources[b["batch_no"]]
			batch_rows.append(
				{
					"batch_no": b["batch_no"],
					"item_code": code,
					"item_name": batch_item_map[code].item_name or code,
					"uom": batch_item_map[code].stock_uom,
					"purchase_receipt": source if source in supplier_lots else None,
					"supplier_lot": supplier_lots.get(source),
					"qty": flt(b["qty"]),
					"received_on": formatdate(b["received_on"]) if b.get("received_on") else "",
					"received_iso": str(b["received_on"]) if b.get("received_on") else "",
				}
			)
	batch_rows.sort(key=lambda x: (x["received_iso"] or "0000-00-00", x["batch_no"]), reverse=True)
	receipt_start = max(0, cint(receipt_start))
	query = (receipt_search or "").strip()
	receipts = frappe.get_list(
		"Purchase Receipt", filters={"company": warehouse.company, "set_warehouse": central, "is_return": 0},
		or_filters={field: ["like", f"%{query}%"] for field in ("name", "supplier_name", "omni_supplier_lot", "remarks")}
			if query else None,
		fields=["name", "supplier", "supplier_name", "posting_date", "total_qty", "grand_total", "currency",
			"status", "docstatus", "omni_supplier_lot", "remarks"],
		order_by="posting_date desc, creation desc",
		limit_start=receipt_start, limit_page_length=21,
	)
	for receipt in receipts:
		receipt.posting_date = formatdate(receipt.posting_date)
		receipt.status = frappe._(receipt.status or "Draft")
		receipt.omni_supplier_lot = _receipt_supplier_lot(receipt)
		receipt.pop("remarks")
	return {
		"orders": _receivable_purchase_orders(warehouse),
		"suppliers": suppliers,
		"quick_items": quick_items,
		"recent_receipts": receipts[:20],
		"has_more_receipts": len(receipts) > 20,
		"central_batches": batch_rows,
		"warehouse": central,
		"currency": frappe.get_cached_value("Company", warehouse.company, "default_currency"),
		"total_batches": len(frappe.get_list("Batch", fields=["name"], limit_page_length=0)),
		"total_items": len(frappe.get_list("Item", fields=["name"], limit_page_length=0)),
	}


def _receipt_result(receipt):
	bundles = [row.serial_and_batch_bundle for row in receipt.items if row.serial_and_batch_bundle]
	batch_nos = {}
	if bundles:
		for entry in frappe.get_all("Serial and Batch Entry", filters={"parent": ["in", bundles]},
			fields=["parent", "batch_no"], order_by="idx"):
			if entry.batch_no:
				batch_nos.setdefault(entry.parent, []).append(entry.batch_no)
	lines = []
	for row in receipt.items:
		batches = batch_nos.get(row.serial_and_batch_bundle)
		if not batches:
			batches = [row.batch_no] if row.batch_no else json.loads(row.omni_received_batches or "[]")
		lines.append({
			"item_code": row.item_code, "qty": flt(row.qty), "stock_qty": flt(row.stock_qty),
			"uom": row.uom, "stock_uom": row.stock_uom, "rate": flt(row.rate),
			"purchase_order": row.purchase_order, "purchase_order_item": row.purchase_order_item,
			"batch_no": row.batch_no or (batches[0] if batches else ""),
			"batch_nos": batches,
		})
	return {
		"name": receipt.name, "docstatus": receipt.docstatus, "warehouse": receipt.set_warehouse,
		"remarks": receipt.remarks, "supplier": receipt.supplier, "supplier_lot": _receipt_supplier_lot(receipt),
		"total_qty": sum(line["qty"] for line in lines), "batches": lines,
	}


@frappe.whitelist(methods=["POST"])
def confirm_warehouse_receipt(purchase_order=None, supplier=None, supplier_lot=None, items=None, note=None,
	request_id=None):
	"""Submit one receipt. Replaying a request ID returns the original receipt."""
	_require_warehouse_access()
	_use_current_stock_transaction()
	if not request_id and getattr(frappe.local, "request", None):
		frappe.throw("Thiếu mã yêu cầu nhập kho. Tải lại trang trước khi ghi nhận.")
	try:
		request_id = str(UUID(request_id)) if request_id else None
		rows = json.loads(items) if isinstance(items, str) else items
	except (ValueError, TypeError, AttributeError):
		frappe.throw("Dữ liệu nhập kho không hợp lệ.")
	if not isinstance(rows, list) or not rows or any(not isinstance(row, dict) for row in rows):
		frappe.throw("Vui lòng nhập ít nhất một dòng hàng.")

	lines = []
	for row in rows:
		code = row.get("item_code")
		row_id = row.get("purchase_order_item") or ""
		if not isinstance(code, str) or not code or not isinstance(row_id, str):
			frappe.throw("Mã SKU hoặc mã dòng PO không hợp lệ.")
		try:
			qty = float(row.get("qty"))
			rate = float(row["rate"]) if row.get("rate") not in (None, "") and not purchase_order else None
		except (ValueError, TypeError, OverflowError):
			frappe.throw("Số lượng hoặc đơn giá không hợp lệ.")
		if not math.isfinite(qty) or qty <= 0:
			frappe.throw("Mỗi dòng phải có SKU và số lượng hữu hạn lớn hơn 0.")
		if rate is not None and (not math.isfinite(rate) or rate <= 0):
			frappe.throw("Đơn giá nhập phải lớn hơn 0.")
		lines.append((row_id, code, qty, rate))

	supplier_lot = (supplier_lot or "").strip()
	note = (note or "").strip()
	if len(supplier_lot) > 140:
		frappe.throw("Mã lô nhà cung cấp tối đa 140 ký tự.")
	payload = hashlib.sha256(json.dumps(
		[purchase_order, None if purchase_order else supplier, supplier_lot, note,
			sorted(lines, key=lambda row: (row[0], row[1], row[2], row[3] or 0))],
		ensure_ascii=False,
	).encode()).hexdigest()

	central = _central_warehouse()
	# Serialize portal receipts and adjustments at this warehouse until the transaction commits.
	warehouse = frappe.get_doc("Warehouse", central, for_update=True)
	warehouse.check_permission("read")
	if warehouse.disabled or warehouse.is_group:
		frappe.throw("Kho tổng phải là kho đang hoạt động.")
	if request_id:
		previous = frappe.db.get_value("Purchase Receipt", {"omni_receipt_request": request_id},
			["name", "omni_receipt_payload"], as_dict=True, for_update=True)
		if previous:
			receipt = frappe.get_doc("Purchase Receipt", previous.name, for_update=True)
			receipt.check_permission("read")
			if previous.omni_receipt_payload != payload:
				frappe.throw("Mã yêu cầu đã dùng cho nội dung khác. Hãy bắt đầu lượt nhập mới.")
			return _receipt_result(receipt)

	if purchase_order:
		from erpnext.buying.doctype.purchase_order.purchase_order import make_purchase_receipt

		po = frappe.get_doc("Purchase Order", purchase_order, for_update=True)
		po.check_permission("read")
		if po.docstatus != 1 or po.status in ("Closed", "Cancelled", "On Hold") or po.company != warehouse.company:
			frappe.throw("PO đã chọn không hợp lệ hoặc không được phép nhận tại kho tổng.")
		po_rows = {row.name: row for row in po.items}
		quantities = {}
		for row_id, code, qty, _ in lines:
			if not row_id:
				matches = [row.name for row in po.items if row.item_code == code]
				if len(matches) != 1:
					frappe.throw(f"Vui lòng chọn chính xác dòng PO cho SKU {code}.")
				row_id = matches[0]
			row = po_rows.get(row_id)
			if not row or row.item_code != code or row.delivered_by_supplier or row.warehouse not in (None, "", central):
				frappe.throw(f"Dòng {code} không thuộc PO hoặc không nhận tại kho tổng.")
			if row_id in quantities:
				frappe.throw(f"Dòng PO {row.idx} bị gửi trùng.")
			pending = flt(row.qty, row.precision("qty")) - flt(row.received_qty, row.precision("qty"))
			if qty - pending > 1e-9:
				frappe.throw(f"Dòng PO {row.idx} ({code}) còn {pending:g} {row.uom}.")
			quantities[row_id] = qty

		pr = make_purchase_receipt(po.name, args={"filtered_children": list(quantities)})
		if {row.purchase_order_item for row in pr.items} != set(quantities):
			frappe.throw("Các dòng chờ nhận đã thay đổi. Vui lòng tải lại PO.")
		for row in pr.items:
			row.qty = quantities[row.purchase_order_item]
			row.received_qty = row.qty
			row.warehouse = central
	else:
		if not supplier:
			frappe.throw("Vui lòng chọn nhà cung cấp.")
		supplier_doc = frappe.get_doc("Supplier", supplier)
		supplier_doc.check_permission("read")
		if supplier_doc.disabled:
			frappe.throw("Nhà cung cấp đã ngừng hoạt động.")
		pr = frappe.new_doc("Purchase Receipt")
		pr.update({"supplier": supplier, "company": warehouse.company,
			"currency": frappe.get_cached_value("Company", warehouse.company, "default_currency"),
			"conversion_rate": 1})
		seen = set()
		for row_id, code, qty, rate in lines:
			if row_id or code in seen:
				frappe.throw(f"Dòng ngoài PO không hợp lệ hoặc SKU {code} bị trùng.")
			seen.add(code)
			item = frappe.get_doc("Item", code)
			item.check_permission("read")
			if item.disabled or item.has_variants or not item.is_stock_item or not item.is_purchase_item or item.has_serial_no:
				frappe.throw(f"SKU {code} không hỗ trợ nhập nhanh.")
			rate = rate if rate is not None else (flt(item.last_purchase_rate) or flt(item.valuation_rate))
			if rate <= 0:
				frappe.throw(f"Vui lòng nhập đơn giá cho SKU {code}.")
			pr.append("items", {"item_code": code, "qty": qty, "received_qty": qty, "rate": rate,
				"warehouse": central, "uom": item.stock_uom, "conversion_factor": 1})

	for row in pr.items:
		if purchase_order:
			item = frappe.get_doc("Item", row.item_code)
			item.check_permission("read")
			if item.disabled or item.has_variants or not item.is_stock_item or not item.is_purchase_item or item.has_serial_no:
				frappe.throw(f"SKU {row.item_code} không hỗ trợ nhập nhanh.")
		if frappe.get_cached_value("UOM", row.uom, "must_be_whole_number") and row.qty != int(row.qty):
			frappe.throw(f"SKU {row.item_code} yêu cầu số lượng nguyên theo đơn vị {row.uom}.")

	pr.update({"posting_date": nowdate(), "set_warehouse": central, "omni_supplier_lot": supplier_lot,
		"omni_receipt_request": request_id, "omni_receipt_payload": payload if request_id else None})
	remarks = ["Nhập kho từ màn hình Kho & Chuỗi cung ứng"]
	if supplier_lot:
		remarks.append(f"Mã lô NCC: {supplier_lot}")
	if note:
		remarks.append(note)
	pr.remarks = " · ".join(remarks)
	pr.insert()
	pr.submit()
	return _receipt_result(pr)


@frappe.whitelist(methods=["GET", "POST"])
def get_warehouse_receipt(name):
	_require_warehouse_access()
	receipt = frappe.get_doc("Purchase Receipt", name)
	receipt.check_permission("read")
	if receipt.set_warehouse != _central_warehouse() or receipt.is_return:
		frappe.throw("Phiếu không thuộc luồng nhập kho tổng.", frappe.PermissionError)
	result = _receipt_result(receipt)
	result.update({"status": frappe._(receipt.status), "currency": receipt.currency,
		"can_cancel": bool(receipt.docstatus == 1 and receipt.omni_receipt_request
			and frappe.has_permission("Purchase Receipt", "cancel", doc=receipt))})
	return result


@frappe.whitelist(methods=["POST"])
def cancel_warehouse_receipt(name, reason):
	_require_warehouse_access()
	_use_current_stock_transaction()
	central = _central_warehouse()
	frappe.get_doc("Warehouse", central, for_update=True).check_permission("read")
	receipt = frappe.get_doc("Purchase Receipt", name, for_update=True)
	receipt.check_permission("cancel")
	if receipt.set_warehouse != central or receipt.is_return or not receipt.omni_receipt_request:
		frappe.throw("Chỉ hủy tại đây đối với phiếu được ghi từ màn hình nhập kho.")
	if receipt.docstatus == 2:
		return _receipt_result(receipt)
	if receipt.docstatus != 1 or not (reason or "").strip():
		frappe.throw("Cần phiếu đã Submit và lý do hủy.")
	receipt.cancel()
	receipt.add_comment("Info", text=frappe.utils.escape_html(f"Lý do hủy: {reason.strip()}"))
	return _receipt_result(receipt)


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
	store_rows = [st for st in stores if st.warehouse]
	store_list = []
	for st in store_rows:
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
		per_store = {
			st["store_name"]: {
				"current_qty": flt(store_qty_map.get((code, st["warehouse"]), 0.0)),
				"suggested_qty": 0.0,
				"transfer_qty": 0.0,
				"shortage": 0.0,
				"velocity": 0.0,
				"priority_score": 0.0,
			}
			for st in store_list
		}
		rows = build_transfer_rows(
			store_rows,
			{key: value for key, value in sales_map.items() if key[0] == code},
			{key: value for key, value in store_qty_map.items() if key[0] == code},
			{code: c_qty},
			central,
			coverage_days=15,
			history_days=30,
			central_location=(c_lat, c_lon),
			min_stock_by_item={code: max(5.0, flt(info.get("omni_min_stock")) or 5.0)},
			include_priority_details=True,
		)
		for row in rows:
			store_cell = next((st for st in store_list if st["warehouse"] == row["to_warehouse"]), None)
			if not store_cell:
				continue
			cell = per_store[store_cell["store_name"]]
			cell["suggested_qty"] += flt(row["transfer_qty"])
			cell["transfer_qty"] += flt(row["transfer_qty"])
			cell["shortage"] = flt(row.get("shortage"))
			cell["velocity"] = flt(row.get("velocity"))
			cell["priority_score"] = flt(row.get("priority_score"))
		shortage_cells = [
			(st, cell) for st in store_list if (cell := per_store[st["store_name"]])["shortage"] > 0
		]
		shortage_cells.sort(key=lambda pair: -pair[1]["priority_score"])
		reason = " · ".join(
			f"{st['short_name']}: thiếu {cell['shortage']:.1f}, điểm {cell['priority_score']:.3f}"
			for st, cell in shortage_cells[:2]
		) or "Các cửa hàng đang đủ tồn"
		matrix_rows.append(
			{
				"item_code": code,
				"item_name": info.item_name or code,
				"item_group": info.item_group or "",
				"image": img_map.get(code) or "/assets/omni_retail/images/product-placeholder.svg",
				"central_qty": c_qty,
				"per_store": per_store,
				"urgency": sum(cell["shortage"] for _, cell in shortage_cells),
				"reason": reason,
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
	frappe.get_doc("Warehouse", central).check_permission("read")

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
				"return_delivery_note": rr.return_delivery_note,
				"return_sales_invoice": rr.return_sales_invoice,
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

	fields = ["name", "sales_order", "customer_name", "return_method", "return_warehouse", "status",
		"reason", "return_shipper", "shipper_picked_on", "received_on", "received_by", "refund_amount",
		"return_delivery_note", "return_sales_invoice"]
	filters = {"request_type": "Trả hàng hoàn tiền"}
	scope = {"return_warehouse": central, "return_method": "Gửi vận chuyển về kho"}
	pending = frappe.get_list("Return Request", filters={**filters, "status": "Chờ nhận hàng hoàn"},
		or_filters=scope, fields=fields, order_by="shipper_picked_on asc, modified asc", limit_page_length=50)
	recent = frappe.get_list("Return Request", filters={**filters, "status": ["in", ["Chờ hoàn tiền", "Đã hoàn tiền"]]},
		or_filters=scope, fields=fields, order_by="received_on desc, modified desc", limit_page_length=15)
	failed_shipments = []
	from omni_retail.orders.actions import _delivery_note_names, _open_delivery_note_names

	failed_orders = frappe.get_list(
		"Sales Order",
		filters={"docstatus": 1, "omni_is_online": 1, "omni_status": ["in", [FAILED, CANCELLED]]},
		fields=["name", "customer"],
		order_by="modified asc",
		limit_page_length=100,
	)
	for so in failed_orders:
		open_names = set(_open_delivery_note_names(so.name))
		for dn_name in _delivery_note_names(so.name, is_return=0):
			if dn_name not in open_names:
				continue
			dn = frappe.get_doc("Delivery Note", dn_name)
			items = [{"item_code": row.item_code, "item_name": row.item_name or row.item_code, "qty": flt(row.qty)} for row in dn.items]
			warehouse = next((row.warehouse for row in dn.items if row.warehouse), "")
			failed_shipments.append({
				"kind": "failed_delivery", "name": f"{so.name}::{dn_name}", "sales_order": so.name,
				"source_delivery_note": dn_name,
				"customer_name": frappe.db.get_value("Customer", so.customer, "customer_name") or so.customer,
				"return_warehouse": warehouse, "reason": "GHN báo giao thất bại/hoàn; chờ kho xác nhận nhận kiện thực tế.",
				"items": items,
			})
	return {"pending": _serialize([row for row in pending if row.return_warehouse in (None, "", central)]) + failed_shipments,
		"recent": _serialize([row for row in recent if row.return_warehouse in (None, "", central)])}


@frappe.whitelist()
def confirm_failed_delivery_received(sales_order, source_delivery_note, note=None):
	"""Ghi nhận hàng GHN giao thất bại sau khi kho nguồn xác nhận đã nhận kiện."""
	_require_warehouse_access()
	_use_current_stock_transaction()
	so = frappe.get_doc("Sales Order", sales_order, for_update=True)
	if so.docstatus != 1 or not cint(so.omni_is_online) or so.omni_status not in (FAILED, CANCELLED):
		frappe.throw("Chỉ xác nhận nhận hàng cho đơn giao thất bại/đã hủy sau khi giao.")
	from omni_retail.orders.actions import _open_delivery_note_names, _return_delivery, as_system
	if source_delivery_note not in _open_delivery_note_names(so.name):
		frappe.throw("Phiếu giao hàng này đã được hoàn kho hoặc không còn hàng chờ nhận.")
	frappe.get_doc("Delivery Note", source_delivery_note).check_permission("read")
	with as_system():
		return_dn = _return_delivery(so, note=note, source_dn_name=source_delivery_note)
	frappe.db.set_value("Sales Order", so.name, "omni_failed_return_delivery_note", return_dn.name, update_modified=False)
	return {"delivery_note": return_dn.name, "already_received": False}


def perform_quick_stock_audit(warehouse, item_code, counted_qty, batch_no=None, reason=None,
	count_batch=False, expected_qty=None):
	"""Kiểm kê điều chỉnh tồn kho thực tế qua Stock Entry (hỗ trợ cả SKU quản lý theo lô FIFO)."""
	if not frappe.db.exists("Warehouse", warehouse) or not frappe.db.exists("Item", item_code):
		frappe.throw("Kho hoặc sản phẩm không hợp lệ.")

	wh = frappe.get_doc("Warehouse", warehouse, for_update=True)
	wh.check_permission("read")
	item_doc = frappe.get_doc("Item", item_code)
	item_doc.check_permission("read")
	if wh.disabled or wh.is_group or item_doc.disabled or item_doc.has_variants or not item_doc.is_stock_item or item_doc.has_serial_no:
		frappe.throw("Kho hoặc SKU không hỗ trợ kiểm kê nhanh.")
	try:
		target_qty = float(counted_qty)
	except (ValueError, TypeError, OverflowError):
		target_qty = math.nan
	if not math.isfinite(target_qty) or target_qty < 0:
		frappe.throw("Số lượng kiểm kê phải là số hữu hạn không âm.")
	if frappe.get_cached_value("UOM", item_doc.stock_uom, "must_be_whole_number") and target_qty != int(target_qty):
		frappe.throw(f"Đơn vị {item_doc.stock_uom} yêu cầu số lượng nguyên.")

	bin_qty = flt(frappe.db.get_value("Bin", {"item_code": item_code, "warehouse": warehouse},
		"actual_qty", for_update=True))
	has_batch = bool(item_doc.has_batch_no)
	clean_batch = (batch_no or "").strip() or None
	if clean_batch:
		batch = frappe.get_doc("Batch", clean_batch)
		batch.check_permission("read")
		if not has_batch or batch.item != item_code:
			frappe.throw(f"Lô {clean_batch} không thuộc mã hàng {item_code}.")
	batches = batch_balances([item_code], warehouse).get(item_code, []) if has_batch else []
	if has_batch and abs(sum(flt(b["qty"]) for b in batches) - bin_qty) > 1e-6:
		frappe.throw("Số dư lô đã thay đổi hoặc không khớp tồn SKU. Tải lại trước khi kiểm kê.")
	batch_qty = next((flt(b["qty"]) for b in batches if b["batch_no"] == clean_batch), 0.0)
	cur_qty = batch_qty if count_batch and clean_batch else bin_qty
	if expected_qty is not None and abs(cur_qty - flt(expected_qty)) > 1e-6:
		frappe.throw("Tồn hệ thống đã thay đổi. Tải lại trước khi cập nhật kiểm kê.")
	diff = target_qty - cur_qty
	if abs(diff) < 1e-6:
		return {"changed": False, "actual_qty": cur_qty, "message": "Số lượng khớp hệ thống, không cần điều chỉnh."}

	se_type = "Material Receipt" if diff > 0 else "Material Issue"

	se_items = []
	if diff > 0:
		basic_rate = (flt(frappe.db.get_value("Bin", {"item_code": item_code, "warehouse": warehouse}, "valuation_rate"))
			or flt(item_doc.valuation_rate) or flt(item_doc.last_purchase_rate))
		if basic_rate <= 0:
			frappe.throw("SKU chưa có giá định giá để ghi tăng tồn. Dùng chứng từ ERPNext để khai báo giá.")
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
			if clean_batch:
				if need > batch_qty + 1e-6:
					frappe.throw(f"Lô {clean_batch} tại {warehouse} chỉ còn {batch_qty:g}, không đủ trừ {need:g}.")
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
			"company": wh.company,
			"from_warehouse": warehouse if diff < 0 else None,
			"to_warehouse": warehouse if diff > 0 else None,
			"posting_date": nowdate(),
			"remarks": f"Kiểm kê {item_code}{' / ' + clean_batch if clean_batch else ''} "
				f"({cur_qty:g} → {target_qty:g}) · {(reason or '').strip() or 'Kiểm kê định kỳ'}",
			"items": se_items,
		}
	)
	se.insert()
	se.submit()
	new_qty = flt(frappe.db.get_value("Bin", {"item_code": item_code, "warehouse": warehouse}, "actual_qty"))
	return {"changed": True, "stock_entry": se.name, "previous_qty": cur_qty,
		"actual_qty": target_qty if count_batch and clean_batch else new_qty, "warehouse_qty": new_qty}


@frappe.whitelist()
def get_stock_audit_items(warehouse=None, search=""):
	"""Bước 4: Danh sách tồn kho để kiểm kê nhanh & lịch sử điều chỉnh kiểm kê gần đây."""
	_require_warehouse_access()
	central = _central_warehouse()
	stores = frappe.get_list(
		"Retail Store",
		filters={"is_active": 1},
		fields=["name", "store_name", "warehouse"],
		order_by="store_name asc",
		limit_page_length=0,
	)
	allowed_warehouses = set(frappe.get_list("Warehouse", filters={"is_group": 0, "disabled": 0},
		pluck="name", limit_page_length=0))
	wh_labels = {central: "Kho trung tâm MODAURA"} if central in allowed_warehouses else {}
	for st in stores:
		if st.warehouse in allowed_warehouses:
			wh_labels.setdefault(st.warehouse, st.store_name or st.name)

	if not wh_labels or (warehouse and warehouse not in wh_labels):
		frappe.throw("Kho không thuộc phạm vi kiểm kê.", frappe.PermissionError)
	target_wh = warehouse or next(iter(wh_labels))
	q = (search or "").strip().lower()

	frappe.get_doc("Warehouse", target_wh).check_permission("read")
	item_filters = {"disabled": 0, "has_variants": 0, "is_stock_item": 1, "has_serial_no": 0}
	filtered = frappe.get_list("Item", filters=item_filters,
		or_filters={field: ["like", f"%{q}%"] for field in ("name", "item_name", "item_group")} if q else None,
		fields=["name as item_code", "item_name", "item_group", "has_batch_no", "stock_uom"],
		order_by="name asc", limit_page_length=0)
	bins = {row.item_code: row for row in frappe.get_list("Bin", filters={"warehouse": target_wh},
		fields=["item_code", "actual_qty", "reserved_qty"], limit_page_length=0)}
	for item in filtered:
		bin_row = bins.get(item.item_code) or {}
		item.actual_qty = flt(bin_row.get("actual_qty"))
		item.reserved_qty = flt(bin_row.get("reserved_qty"))
	filtered.sort(key=lambda item: -item.actual_qty)
	batches_map = batch_balances([r.item_code for r in filtered if cint(r.has_batch_no)], target_wh)
	rows = [
		{
			"item_code": r.item_code,
			"item_name": r.item_name or r.item_code,
			"item_group": r.item_group,
			"has_batch_no": cint(r.has_batch_no),
			"uom": r.stock_uom,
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
	for se in frappe.get_list(
		"Stock Entry",
		filters={"docstatus": 1, "stock_entry_type": ["in", ["Material Receipt", "Material Issue"]], "remarks": ["like", "%Kiểm kê%"]},
		or_filters={"from_warehouse": target_wh, "to_warehouse": target_wh},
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
		"warehouses": [{"value": name, "label": label} for name, label in wh_labels.items()],
		"selected_warehouse": target_wh,
		"rows": rows,
		"recent_audits": recent_audits,
	}


@frappe.whitelist(methods=["POST"])
def warehouse_quick_stock_audit(warehouse, item_code, counted_qty, batch_no=None, reason=None, expected_qty=None):
	"""Bước 4: Quản lý kho cập nhật số lượng kiểm kê thực tế."""
	_require_warehouse_access()
	_use_current_stock_transaction()
	if warehouse != _central_warehouse() and not frappe.db.exists("Retail Store", {"warehouse": warehouse, "is_active": 1}):
		frappe.throw("Kho không thuộc phạm vi kiểm kê.", frappe.PermissionError)
	return perform_quick_stock_audit(warehouse, item_code, counted_qty, batch_no=batch_no,
		reason=reason, count_batch=bool(batch_no), expected_qty=expected_qty)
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

	target = None
	if source_type in ("pr", "po") and source_name:
		# The hub authorizes invoice creation. Keep ERPNext's read check on the source.
		target = frappe.new_doc("Purchase Invoice")
		target.flags.ignore_permissions = True

	if source_type == "pr" and source_name:
		if not frappe.db.exists("Purchase Receipt", source_name):
			frappe.throw("Không tìm thấy Phiếu nhập kho.")
		from erpnext.stock.doctype.purchase_receipt.purchase_receipt import make_purchase_invoice

		pi = make_purchase_invoice(source_name, target_doc=target)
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

		pi = make_purchase_invoice(source_name, target_doc=target)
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

	target = frappe.new_doc("Purchase Invoice")
	target.flags.ignore_permissions = True
	dn = make_debit_note(invoice_name, target_doc=target)
	if items:
		rows = {row.purchase_invoice_item: row for row in dn.items}
		kept = []
		seen = set()
		for item in items:
			rq = abs(flt(item.get("qty")))
			if rq <= 0:
				continue
			row_name = item.get("purchase_invoice_item")
			if not row_name:
				matches = [key for key, row in rows.items() if row.item_code == item.get("item_code")]
				if len(matches) != 1:
					frappe.throw("Vui lòng chọn đúng dòng hóa đơn để trả hàng.")
				row_name = matches[0]
			row = rows.get(row_name)
			if not row or row_name in seen or row.item_code != item.get("item_code"):
				frappe.throw("Dòng trả hàng bị trùng hoặc không thuộc hóa đơn đã chọn.")
			if not math.isfinite(rq) or rq - abs(flt(row.qty)) > 1e-9:
				frappe.throw(f"Số lượng trả {row.item_code} vượt số lượng còn được trả trên dòng hóa đơn.")
			seen.add(row_name)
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
