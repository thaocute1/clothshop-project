"""API cho Màn hình Chủ doanh nghiệp (/boss) — thiết kế Zero-ERP tối giản, thao tác 1-click."""

import frappe
from frappe.utils import cint, flt, format_datetime, formatdate

from omni_retail.constants import (
	DELIVERY_HOME,
	PENDING,
	PROCESSING,
	READY_PICKUP,
	READY_SHIP,
	ROLE_STORE_MANAGER,
)


def _require_boss_access():
	roles = set(frappe.get_roles())
	if frappe.session.user != "Administrator" and not roles.intersection({"System Manager", ROLE_STORE_MANAGER}):
		frappe.throw("Chỉ Chủ doanh nghiệp hoặc Quản trị hệ thống mới có quyền xem trang này.", frappe.PermissionError)


def _active_store_ids():
	return frappe.get_all("Retail Store", filters={"is_active": 1}, pluck="name")


@frappe.whitelist()
def get_boss_overview():
	"""Tổng hợp 3 tầng dữ liệu cho màn hình Điều hành quản trị."""
	_require_boss_access()
	from omni_retail.omni_retail.page.omni_dashboard.revenue_analytics import get_revenue_dashboard
	from omni_retail.orders.dispatch import (
		get_pending_dispatch_orders,
		list_shippers_with_load,
		suggest_store_for_order,
	)

	rev = get_revenue_dashboard(preset="last_7")
	today_sum = rev.get("today_summary") or {}
	cashflow_today = ((rev.get("cod_cashflow") or {}).get("today")) or {}
	daily_rec = rev.get("daily_reconciliation") or {}

	# 1. Đơn online chờ chia / chờ giao
	pending_orders = get_pending_dispatch_orders()
	shippers = list_shippers_with_load()

	# Lịch sử xác nhận / chuyển trạng thái của các đơn đang điều phối
	order_names = [o["name"] for o in pending_orders]
	logs_by_so = {}
	if order_names and frappe.db.exists("DocType", "Order Status Log"):
		raw_logs = frappe.get_all(
			"Order Status Log",
			filters={"sales_order": ["in", order_names]},
			fields=["sales_order", "from_status", "to_status", "actor", "actor_name", "log_time", "note"],
			order_by="log_time asc, creation asc",
			limit_page_length=500,
		)
		for lg in raw_logs:
			logs_by_so.setdefault(lg.sales_order, []).append(
				{
					"from_status": lg.from_status or "",
					"to_status": lg.to_status or "",
					"actor": lg.actor or "",
					"actor_name": lg.actor_name or (frappe.utils.get_fullname(lg.actor) if lg.actor else "Hệ thống"),
					"log_time": format_datetime(lg.log_time, "dd/MM/yyyy HH:mm") if lg.log_time else "",
					"note": lg.note or "",
				}
			)

	dispatch_orders = []
	for order in pending_orders:
		suggestion = suggest_store_for_order(order["name"])
		stores = suggestion.get("stores") or []
		dispatch_orders.append(
			{
				"name": order["name"],
				"customer_name": order.get("customer_name") or "Khách hàng",
				"city": order.get("city") or "",
				"customer_address": suggestion.get("customer_address") or order.get("city") or "Chưa có địa chỉ",
				"grand_total": flt(order.get("grand_total")),
				"delivery_method": order.get("omni_delivery_method") or DELIVERY_HOME,
				"is_home": order.get("omni_delivery_method") == DELIVERY_HOME,
				"payment_method": order.get("omni_payment_method") or "",
				"payment_confirmed": cint(order.get("omni_payment_confirmed")),
				"status": order.get("omni_status") or "",
				"assigned_store": order.get("omni_assigned_store") or order.get("omni_pickup_store") or "",
				"shipper_name": order.get("omni_shipper") or "",
				"needs_manual": bool(order.get("needs_manual")),
				"routing_reason": order.get("omni_routing_reason") or "",
				"status_logs": logs_by_so.get(order["name"], []),
				"stores": [
					{
						"store_name": st.get("store_name"),
						"display_name": st.get("display_name") or st.get("store_name"),
						"stock_status": st.get("stock_status"),
						"stock_label": st.get("stock_label"),
						"distance_km": st.get("distance_km"),
						"active_orders": cint(st.get("active_orders")),
						"is_recommended": bool(st.get("is_recommended")),
						"routing_reason": st.get("routing_reason") or "",
					}
					for st in stores[:3]
				],
			}
		)

	# 2. Kế hoạch nhập hàng chờ duyệt (chỉ hiển thị dòng cần nhập: suggested_qty > 0 và approved_qty > 0)
	plan_headers = frappe.get_all(
		"Purchase Plan",
		filters={"status": "Chờ duyệt"},
		fields=["name", "title", "run_date", "total_amount", "ai_summary", "triggered_by"],
		order_by="creation desc",
		limit=10,
	)
	purchase_plans = []
	for p in plan_headers:
		raw_items = frappe.get_all(
			"Purchase Plan Item",
			filters={"parent": p.name},
			fields=[
				"item_code",
				"item_name",
				"item_group",
				"supplier",
				"current_stock",
				"suggested_qty",
				"approved_qty",
				"rate",
				"amount",
				"reason",
			],
			order_by="idx asc",
		)
		needed_items = [
			{
				"item_code": r.item_code,
				"item_name": r.item_name or r.item_code,
				"item_group": r.item_group or "",
				"supplier": r.supplier or "Chưa chọn NCC",
				"current_stock": flt(r.current_stock),
				"suggested_qty": flt(r.suggested_qty),
				"approved_qty": flt(r.approved_qty),
				"rate": flt(r.rate),
				"amount": flt(r.amount),
				"reason": r.reason or "",
			}
			for r in raw_items
			if flt(r.suggested_qty) > 0 and flt(r.approved_qty) > 0
		]
		if not needed_items:
			continue
		purchase_plans.append(
			{
				"name": p.name,
				"title": p.title or p.name,
				"run_date": formatdate(p.run_date) if p.run_date else "",
				"total_amount": sum(it["amount"] for it in needed_items),
				"item_count": len(needed_items),
				"total_qty": sum(it["approved_qty"] for it in needed_items),
				"created_by_name": frappe.utils.get_fullname(p.triggered_by) if p.triggered_by else "Quản lý kho",
				"summary": p.ai_summary or "",
				"items": needed_items,
			}
		)

	# 3. COD chờ nhận & Chốt ca 3 cửa hàng
	cod_rows = daily_rec.get("cod_remittances") or []
	draft_cod_count = sum(1 for c in cod_rows if c.get("docstatus") == 0 and c.get("remittance_name"))
	pos_closings = daily_rec.get("pos_closings") or []

	# 4. Biểu đồ doanh thu 7 ngày & bảng so sánh 3 chi nhánh
	trend = rev.get("trend") or {}
	labels = trend.get("labels") or []
	pos_vals = trend.get("pos") or []
	web_vals = trend.get("web") or []
	rev_vals = trend.get("revenue") or []
	revenue_7d = []
	for idx, iso_date in enumerate(labels):
		parts = str(iso_date).split("-")
		short_lbl = f"{parts[2]}/{parts[1]}" if len(parts) == 3 else str(iso_date)
		revenue_7d.append(
			{
				"date": str(iso_date),
				"label": short_lbl,
				"pos": flt(pos_vals[idx]) if idx < len(pos_vals) else 0.0,
				"web": flt(web_vals[idx]) if idx < len(web_vals) else 0.0,
				"total": flt(rev_vals[idx]) if idx < len(rev_vals) else 0.0,
			}
		)

	active_ids = set(_active_store_ids())
	store_comparison = [
		{
			"store_name": s.get("store_name"),
			"pos_revenue": flt(s.get("pos_revenue")),
			"web_revenue": flt(s.get("web_revenue")),
			"revenue": flt(s.get("revenue")),
			"profit": flt(s.get("profit")),
			"margin": flt(s.get("margin")),
			"orders": cint(s.get("orders")),
			"status_label": s.get("status_label") or "Ổn định",
			"status_tone": s.get("status_tone") or "info",
		}
		for s in (rev.get("store_comparison") or [])
		if s.get("store_id") in active_ids
	]

	urgent_count = len(dispatch_orders) + len(purchase_plans) + draft_cod_count

	return {
		"kpis": {
			"revenue_today": flt(today_sum.get("net_revenue")),
			"pos_today": flt(today_sum.get("pos_revenue")),
			"web_today": flt(today_sum.get("web_revenue")),
			"cash_received_today": flt(cashflow_today.get("net_cash_flow")),
			"gross_profit_today": flt(today_sum.get("gross_profit")),
			"profit_margin_today": flt(today_sum.get("profit_margin")),
			"urgent_tasks_count": urgent_count,
			"dispatch_count": len(dispatch_orders),
			"purchase_count": len(purchase_plans),
			"cod_pending_count": draft_cod_count,
		},
		"dispatch_orders": dispatch_orders,
		"shippers": [
			{
				"user": sp["user"],
				"full_name": sp["full_name"],
				"retail_store": sp.get("retail_store") or "",
				"is_active": cint(sp.get("is_active", 1)),
				"can_accept_orders": cint(sp.get("can_accept_orders", 1)),
				"active_deliveries": cint(sp.get("active_deliveries")),
				"is_recommended": bool(sp.get("is_recommended")),
			}
			for sp in shippers
		],
		"purchase_plans": purchase_plans,
		"daily_reconciliation": {
			"date": daily_rec.get("date") or "",
			"pos_closings": pos_closings,
			"cod_remittances": cod_rows,
		},
		"revenue_7d": revenue_7d,
		"store_comparison": store_comparison,
	}


@frappe.whitelist()
def boss_assign_order(sales_order_name, store_name, routing_reason=None):
	"""Phân bổ đơn online về chi nhánh được chọn -> chuyển sang Đang xử lý (chờ bấm Sẵn sàng giao, không tự gán Shipper)."""
	_require_boss_access()
	from omni_retail.orders.dispatch import assign_order_to_store

	return assign_order_to_store(
		sales_order_name,
		store_name,
		auto_reserve=1,
		routing_reason=routing_reason,
		auto_dispatch_shipper=0,
	)


@frappe.whitelist()
def boss_confirm_ready_to_ship(sales_order_name, store_name=None, routing_reason=None):
	"""Xác nhận đơn hàng và chuyển sang trạng thái Sẵn sàng giao hàng (lưu lịch sử Order Status Log)."""
	_require_boss_access()
	from omni_retail.orders import state_machine
	from omni_retail.orders.dispatch import assign_order_to_store

	if not frappe.db.exists("Sales Order", sales_order_name):
		frappe.throw("Không tìm thấy đơn hàng.")

	so = frappe.get_doc("Sales Order", sales_order_name)
	if not so.get("omni_assigned_store") and store_name:
		assign_order_to_store(
			sales_order_name,
			store_name,
			auto_reserve=1,
			routing_reason=routing_reason,
			auto_dispatch_shipper=0,
		)
		so.reload()

	assigned_store = so.get("omni_assigned_store") or so.get("omni_pickup_store") or ""
	if so.omni_delivery_method == DELIVERY_HOME and not assigned_store:
		frappe.throw("Vui lòng chia đơn về một chi nhánh đủ hàng trước khi xác nhận sẵn sàng giao.")

	actor = frappe.session.user
	if so.omni_status == PENDING:
		state_machine.transition(
			so.name,
			PROCESSING,
			actor=actor,
			reason=f"Đã xác nhận đơn hàng{f' tại {assigned_store}' if assigned_store else ''}",
			system=False,
		)
		so.reload()

	target_ready = READY_SHIP if so.omni_delivery_method == DELIVERY_HOME else READY_PICKUP
	if so.omni_status == PROCESSING:
		state_machine.transition(
			so.name,
			target_ready,
			actor=actor,
			reason=f"Đã xác nhận & sẵn sàng giao hàng{f' từ {assigned_store}' if assigned_store else ''}",
			system=False,
		)
		so.reload()

	return {"sales_order": so.name, "status": so.omni_status, "assigned_store": assigned_store}


@frappe.whitelist()
def boss_assign_shipper(sales_order_name, shipper_user):
	"""Phân công nhân viên giao hàng cho đơn online."""
	_require_boss_access()
	from omni_retail.orders.dispatch import assign_shipper_to_order

	return assign_shipper_to_order(sales_order_name, shipper_user, dispatch_immediately=1)


@frappe.whitelist()
def boss_approve_purchase_plan(plan_name, items_json=None):
	"""Phê duyệt kế hoạch nhập hàng và tạo đơn đặt hàng nhà cung cấp."""
	_require_boss_access()
	if not frappe.db.exists("Purchase Plan", plan_name):
		frappe.throw("Không tìm thấy phiếu đề xuất nhập hàng.")
	if items_json:
		from omni_retail.omni_retail.doctype.purchase_plan.purchase_plan import save_plan_items

		save_plan_items(plan_name, items_json)
	plan = frappe.get_doc("Purchase Plan", plan_name)
	po_names = plan.approve_and_create_pos()
	return {"plan": plan.name, "status": plan.status, "created_orders": po_names}


@frappe.whitelist()
def boss_reject_purchase_plan(plan_name):
	"""Từ chối kế hoạch nhập hàng."""
	_require_boss_access()
	if not frappe.db.exists("Purchase Plan", plan_name):
		frappe.throw("Không tìm thấy phiếu đề xuất nhập hàng.")
	plan = frappe.get_doc("Purchase Plan", plan_name)
	plan.reject()
	return {"plan": plan.name, "status": plan.status}


@frappe.whitelist()
def boss_confirm_cod_remittance(remittance_name):
	"""Duyệt phiếu nộp tiền COD từ nhân viên giao hàng."""
	_require_boss_access()
	from omni_retail.omni_retail.page.omni_dashboard.revenue_analytics import approve_cod_remittance

	return approve_cod_remittance(remittance_name)
