"""Idempotent full-cycle supply-chain demo for a running ClothShop site."""

import frappe
from frappe.utils import flt, nowdate


def complete_supply_chain_demo_today():
	marker_date = nowdate().replace("-", "")
	plan_marker = f"supply_chain_demo_{marker_date}"
	item_code = "AKH02-M-DO"
	central = frappe.db.get_single_value("Omni Retail Settings", "central_warehouse")
	company = frappe.defaults.get_global_default("company")
	if not central or not company:
		frappe.throw("Configure the company and central warehouse before running the demo.")

	plan_name = frappe.db.get_value("Purchase Plan", {"triggered_by": plan_marker}, "name")
	if plan_name:
		purchase_plan = frappe.get_doc("Purchase Plan", plan_name)
		if not purchase_plan.items and not purchase_plan.purchase_orders:
			purchase_plan.delete(ignore_permissions=True)
			purchase_plan = None
	else:
		purchase_plan = None
	for candidate_name in frappe.get_all("Purchase Plan", pluck="name", order_by="creation desc"):
		candidate = frappe.get_doc("Purchase Plan", candidate_name)
		candidate_line = next((row for row in candidate.items if row.item_code == item_code), None)
		if candidate_line and flt(candidate_line.suggested_qty) > 0 and candidate.purchase_orders:
			purchase_plan = candidate
			break
	if not purchase_plan:
		from omni_retail.forecasting.planner import run

		plan_name = run(triggered_by=plan_marker, use_ai=False)
		purchase_plan = frappe.get_doc("Purchase Plan", plan_name)
		line = next((row for row in purchase_plan.items if row.item_code == item_code), None)
		if not line or flt(line.net_requirement) <= 0:
			frappe.throw(f"The statistical Purchase Plan did not find a positive need for {item_code}.")

	line = next((row for row in purchase_plan.items if row.item_code == item_code), None)
	if not line or (not purchase_plan.purchase_orders and flt(line.net_requirement) <= 0):
		frappe.throw(f"The statistical Purchase Plan did not find a positive need for {item_code}.")

	po_names = [name for name in (purchase_plan.purchase_orders or "").splitlines() if name]
	if not po_names:
		for row in purchase_plan.items:
			row.approved_qty = 10 if row.item_code == item_code else 0
		purchase_plan.save(ignore_permissions=True)
		po_names = purchase_plan.approve_and_create_pos()
	po_name = next(
		(
			name for name in po_names
			if frappe.db.exists("Purchase Order Item", {"parent": name, "item_code": item_code})
		),
		None,
	)
	if not po_name:
		frappe.throw(f"No Purchase Order was found for {item_code} in Purchase Plan {purchase_plan.name}.")
	po = frappe.get_doc("Purchase Order", po_name)
	if po.docstatus == 0:
		po.submit()

	pr_name = frappe.db.get_value(
		"Purchase Receipt Item",
		{"purchase_order": po.name, "item_code": item_code},
		"parent",
	)
	if pr_name and frappe.db.get_value("Purchase Receipt", pr_name, "docstatus") == 1:
		purchase_receipt = frappe.get_doc("Purchase Receipt", pr_name)
	else:
		from erpnext.buying.doctype.purchase_order.purchase_order import make_purchase_receipt

		purchase_receipt = make_purchase_receipt(po.name)
		purchase_receipt.set_warehouse = central
		target_row = next((row for row in purchase_receipt.items if row.item_code == item_code), None)
		if not target_row:
			frappe.throw(f"Purchase Order {po.name} has no line for {item_code}.")
		row_data = target_row.as_dict()
		row_data.update({"qty": 10, "warehouse": central})
		purchase_receipt.set("items", [row_data])
		purchase_receipt.insert(ignore_permissions=True)
		purchase_receipt.submit()
		pr_name = purchase_receipt.name

	if not any(row.item_code == item_code and row.batch_no for row in purchase_receipt.items):
		frappe.throw(f"Purchase Receipt {purchase_receipt.name} has no generated Batch for {item_code}.")

	low_stock_marker = f"OMNI-DEMO-SUPPLYCHAIN-LOW-{marker_date}"
	low_stock_name = frappe.db.get_value("Stock Entry", {"remarks": low_stock_marker, "docstatus": 1}, "name")
	if not low_stock_name:
		stock_entry = frappe.get_doc(
			{
				"doctype": "Stock Entry",
				"stock_entry_type": "Material Transfer",
				"company": company,
				"posting_date": nowdate(),
				"remarks": low_stock_marker,
				"items": [
					{
						"item_code": item_code,
						"qty": 2,
						"s_warehouse": store_warehouse,
						"t_warehouse": central,
						"use_serial_batch_fields": 1,
					}
					for store_warehouse in ("ClothShop Hải Châu - CS", "ClothShop Cầu Giấy - CS")
				],
			}
		)
		stock_entry.insert(ignore_permissions=True)
		stock_entry.submit()
		low_stock_name = stock_entry.name

	transfer_plan_name = frappe.db.get_value(
		"Transfer Plan", {"source_purchase_receipt": purchase_receipt.name}, "name"
	)
	if not transfer_plan_name:
		from omni_retail.omni_retail.doctype.transfer_plan.transfer_plan import create_transfer_plan

		transfer_plan_name = create_transfer_plan(source_purchase_receipt=purchase_receipt.name)
	transfer_plan = frappe.get_doc("Transfer Plan", transfer_plan_name)
	if transfer_plan.docstatus == 0:
		transfer_plan.submit()
	if transfer_plan.docstatus == 1 and not transfer_plan.stock_entry and transfer_plan.items:
		first_line = transfer_plan.items[0]
		existing_entry = frappe.db.get_value(
			"Stock Entry Detail",
			{
				"item_code": first_line.item_code,
				"s_warehouse": first_line.from_warehouse,
				"t_warehouse": first_line.to_warehouse,
				"batch_no": first_line.batch_no,
				"qty": first_line.transfer_qty,
			},
			"parent",
			order_by="creation desc",
		)
		if existing_entry and frappe.db.get_value("Stock Entry", existing_entry, "docstatus") == 1:
			transfer_plan.db_set("stock_entry", existing_entry, update_modified=False)
			transfer_plan.stock_entry = existing_entry
	frappe.db.commit()

	return {
		"purchase_plan": purchase_plan.name,
		"purchase_order": po.name,
		"purchase_receipt": purchase_receipt.name,
		"batches": [row.batch_no for row in purchase_receipt.items if row.item_code == item_code],
		"low_stock_stock_entry": low_stock_name,
		"transfer_plan": transfer_plan.name,
		"transfer_plan_docstatus": transfer_plan.docstatus,
		"transfer_stock_entry": transfer_plan.stock_entry,
		"allocations": [
			{
				"item_code": row.item_code,
				"batch_no": row.batch_no,
				"to_warehouse": row.to_warehouse,
				"qty": row.transfer_qty,
				"distance_km": row.distance_km,
				"priority_score": row.priority_score,
				"reason": row.allocation_reason,
			}
			for row in transfer_plan.items
		],
	}


def supply_chain_demo_verification():
	"""Return submitted demo documents and live Bin/Batch balances for review."""
	item_code = "AKH02-M-DO"
	central = frappe.db.get_single_value("Omni Retail Settings", "central_warehouse")
	transfer_plan = frappe.db.get_value(
		"Transfer Plan", {"source_purchase_receipt": "MAT-PRE-2026-00007"}, "name"
	)
	plan = frappe.get_doc("Transfer Plan", transfer_plan) if transfer_plan else None
	warehouses = [central] + sorted({row.to_warehouse for row in plan.items} if plan else set())
	purchase_plan = frappe.get_doc("Purchase Plan", "KHMH-2026-00005") if frappe.db.exists("Purchase Plan", "KHMH-2026-00005") else None
	purchase_order = frappe.get_doc("Purchase Order", "PUR-ORD-2026-00002") if frappe.db.exists("Purchase Order", "PUR-ORD-2026-00002") else None
	purchase_receipt = frappe.get_doc("Purchase Receipt", "MAT-PRE-2026-00007") if frappe.db.exists("Purchase Receipt", "MAT-PRE-2026-00007") else None
	return {
		"item_code": item_code,
		"documents": {
			"purchase_plan": purchase_plan.name if purchase_plan else None,
			"purchase_plan_status": purchase_plan.status if purchase_plan else None,
			"purchase_order": purchase_order.name if purchase_order else None,
			"purchase_order_status": purchase_order.status if purchase_order else None,
			"purchase_receipt": purchase_receipt.name if purchase_receipt else None,
			"purchase_receipt_docstatus": purchase_receipt.docstatus if purchase_receipt else None,
			"transfer_plan": plan.name if plan else None,
			"transfer_plan_docstatus": plan.docstatus if plan else None,
			"transfer_stock_entry": plan.stock_entry if plan else None,
		},
		"purchase_plan_items": [
			{
				"item_code": row.item_code,
				"suggested_qty": row.suggested_qty,
				"approved_qty": row.approved_qty,
				"forecast_qty": row.ai_forecast,
				"sold_recent": row.sold_recent,
				"current_stock": row.current_stock,
				"on_order": row.on_order,
				"net_requirement": row.net_requirement,
				"moq_step": row.moq_step,
			}
			for row in (purchase_plan.items if purchase_plan else [])
		],
		"purchase_order_items": [
			{"item_code": row.item_code, "qty": row.qty, "received_qty": row.received_qty, "rate": row.rate}
			for row in (purchase_order.items if purchase_order else [])
		],
		"purchase_receipt_items": [
			{"item_code": row.item_code, "qty": row.qty, "warehouse": row.warehouse, "batch_no": row.batch_no}
			for row in (purchase_receipt.items if purchase_receipt else [])
		],
		"bin_balances": frappe.db.sql(
			"""select warehouse, actual_qty, reserved_qty
			from `tabBin` where item_code=%s and warehouse in %s order by warehouse""",
			(item_code, tuple(warehouses)), as_dict=True,
		),
		"transfer_items": [
			{
				"warehouse": row.to_warehouse,
				"qty": row.transfer_qty,
				"batch_no": row.batch_no,
				"distance_km": row.distance_km,
			}
			for row in (plan.items if plan else [])
		],
		"batch_balances": __import__("omni_retail.stock.batch_utils", fromlist=["batch_balances"])
			.batch_balances([item_code], central).get(item_code, []),
	}
