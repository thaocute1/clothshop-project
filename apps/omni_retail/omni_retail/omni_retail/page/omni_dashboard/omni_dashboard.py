import frappe
from frappe.utils import add_days, flt, getdate, nowdate

from omni_retail.constants import (
	DELIVERY_HOME,
	DONE,
	FAILED,
	PAY_COD,
	PENDING,
	ROLE_STORE_MANAGER,
)


def _require_dashboard_access():
	allowed_roles = {
		"System Manager",
		ROLE_STORE_MANAGER,
	}
	if not allowed_roles.intersection(frappe.get_roles()):
		frappe.throw("Bạn không có quyền xem Bảng điều hành.", frappe.PermissionError)


@frappe.whitelist()
def get_dashboard_data():
	_require_dashboard_access()
	today = getdate(nowdate())
	first_day = add_days(today, -6)
	week_start = add_days(today, -today.weekday())
	item_start = add_days(today, -29)
	date_labels = [str(add_days(first_day, offset)) for offset in range(7)]
	date_indexes = {label: index for index, label in enumerate(date_labels)}
	parameters = {"from_date": first_day, "to_date": today, "done": DONE}

	revenue_rows = frappe.db.sql(
		"""
		SELECT posting_date, channel, SUM(amount) AS revenue
		FROM (
			SELECT si.posting_date, 'Web' AS channel, si.base_net_total AS amount
			FROM `tabSales Invoice` si
			WHERE si.docstatus = 1 AND EXISTS (
				SELECT 1 FROM `tabSales Order` so
				WHERE so.omni_sales_invoice = COALESCE(NULLIF(si.return_against, ''), si.name)
				AND so.docstatus = 1 AND so.omni_is_online = 1
			)
				AND si.posting_date BETWEEN %(from_date)s AND %(to_date)s
			UNION ALL
			SELECT pi.posting_date, 'POS' AS channel, pi.base_net_total AS amount
			FROM `tabPOS Invoice` pi
			WHERE pi.docstatus = 1
				AND pi.posting_date BETWEEN %(from_date)s AND %(to_date)s
		) sales
		GROUP BY posting_date, channel
		""",
		parameters,
		as_dict=True,
	)
	channel_values = {"Web": [0.0] * 7, "POS": [0.0] * 7}
	for row in revenue_rows:
		date_key = str(getdate(row.posting_date))
		index = date_indexes.get(date_key)
		if index is not None and row.channel in channel_values:
			channel_values[row.channel][index] += flt(row.revenue)

	stores = frappe.get_all(
		"Retail Store",
		fields=["name", "store_name"],
		order_by="store_name asc",
	)
	# Include inactive stores so historical revenue does not disappear.
	stores.append(frappe._dict(name="__unassigned__", store_name="Chưa gán cửa hàng"))
	store_values = {store.name: [0.0] * 7 for store in stores}
	store_totals = {store.name: {"POS": 0.0, "Web": 0.0} for store in stores}
	store_rows = frappe.db.sql(
		"""
		SELECT COALESCE(rs.name, '__unassigned__') AS store,
			sales.posting_date, sales.channel, SUM(sales.amount) AS revenue
		FROM (
			SELECT pi.posting_date, 'POS' AS channel, pii.warehouse,
				pii.base_net_amount AS amount
			FROM `tabPOS Invoice` pi
			INNER JOIN `tabPOS Invoice Item` pii ON pii.parent = pi.name
			WHERE pi.docstatus = 1
				AND pi.posting_date BETWEEN %(from_date)s AND %(to_date)s
			UNION ALL
			SELECT si.posting_date, 'Web' AS channel, sii.warehouse,
				sii.base_net_amount AS amount
			FROM `tabSales Invoice` si
			INNER JOIN `tabSales Invoice Item` sii ON sii.parent = si.name
			WHERE si.docstatus = 1 AND EXISTS (
				SELECT 1 FROM `tabSales Order` so
				WHERE so.omni_sales_invoice = COALESCE(NULLIF(si.return_against, ''), si.name)
				AND so.docstatus = 1 AND so.omni_is_online = 1
			)
				AND si.posting_date BETWEEN %(from_date)s AND %(to_date)s
		) sales
		LEFT JOIN (
			SELECT warehouse, MIN(name) AS name FROM `tabRetail Store`
			GROUP BY warehouse
		) rs ON rs.warehouse = sales.warehouse
		GROUP BY rs.name, sales.posting_date, sales.channel
		""",
		parameters,
		as_dict=True,
	)
	for row in store_rows:
		index = date_indexes.get(str(getdate(row.posting_date)))
		if index is not None and row.store in store_values:
			store_values[row.store][index] += flt(row.revenue)
			store_totals[row.store][row.channel] += flt(row.revenue)

	revenue_today = sum(values[-1] for values in channel_values.values())
	revenue_week = sum(
		channel_values[channel][index]
		for channel in channel_values
		for index, date_label in enumerate(date_labels)
		if getdate(date_label) >= week_start
	)

	status_rows = frappe.db.sql(
		"""
		SELECT COALESCE(NULLIF(omni_status, ''), 'Chưa phân loại') AS status,
			COUNT(*) AS order_count
		FROM `tabSales Order`
		WHERE docstatus = 1 AND omni_is_online = 1
		GROUP BY COALESCE(NULLIF(omni_status, ''), 'Chưa phân loại')
		ORDER BY order_count DESC, status ASC
		""",
		as_dict=True,
	)

	delivery_counts = frappe.db.sql(
		"""
		SELECT COUNT(*) AS dispatched_orders,
			COALESCE(SUM(
				CASE WHEN so.omni_status = %(done)s AND NOT EXISTS (
					SELECT 1
					FROM `tabOrder Status Log` osl
					WHERE osl.sales_order = so.name AND osl.to_status = %(failed)s
				) THEN 1 ELSE 0 END
			), 0) AS first_attempt_orders
		FROM `tabSales Order` so
		WHERE so.docstatus = 1 AND so.omni_is_online = 1
			AND so.omni_status IN (%(done)s, %(failed)s)
		""",
		{"done": DONE, "failed": FAILED},
		as_dict=True,
	)
	delivery_counts = delivery_counts[0] if delivery_counts else frappe._dict()
	dispatched_orders = flt(delivery_counts.get("dispatched_orders"))
	first_attempt_orders = flt(delivery_counts.get("first_attempt_orders"))
	first_delivery_rate = (
		round(first_attempt_orders / dispatched_orders * 100, 2)
		if dispatched_orders > 0
		else 0.0
	)

	processing_rows = frappe.db.sql(
		"""
		SELECT AVG(TIMESTAMPDIFF(MINUTE, started.start_time, completed.end_time))
			AS average_minutes
		FROM (
			SELECT sales_order, MIN(log_time) AS start_time
			FROM `tabOrder Status Log`
			WHERE to_status = %(pending)s
			GROUP BY sales_order
		) started
		INNER JOIN (
			SELECT sales_order, MIN(log_time) AS end_time
			FROM `tabOrder Status Log`
			WHERE to_status = %(done)s
			GROUP BY sales_order
		) completed ON completed.sales_order = started.sales_order
		INNER JOIN `tabSales Order` so ON so.name = started.sales_order
		WHERE so.docstatus = 1 AND so.omni_is_online = 1
			AND so.omni_status = %(done)s
			AND completed.end_time >= started.start_time
		""",
		{"pending": PENDING, "done": DONE},
		as_dict=True,
	)
	average_minutes = (
		flt(processing_rows[0].average_minutes)
		if processing_rows and processing_rows[0].average_minutes is not None
		else None
	)

	cod_rows = frappe.db.sql(
		"""
		SELECT COALESCE(SUM(grand_total), 0) AS held_amount
		FROM `tabSales Order`
		WHERE docstatus = 1 AND omni_is_online = 1 AND omni_status = %(done)s
			AND omni_payment_method = %(payment_method)s
			AND omni_delivery_method = %(home)s
			AND COALESCE(omni_cod_remitted, 0) = 0
		""",
		{"done": DONE, "payment_method": PAY_COD, "home": DELIVERY_HOME},
		as_dict=True,
	)
	cod_held = flt(cod_rows[0].held_amount) if cod_rows else 0.0

	pos_cash_rows = frappe.db.sql(
		"""
		SELECT COALESCE(SUM(payment.amount), 0) AS amount
		FROM `tabPOS Invoice` invoice
		INNER JOIN `tabSales Invoice Payment` payment ON payment.parent = invoice.name
		INNER JOIN `tabMode of Payment` mode ON mode.name = payment.mode_of_payment
		WHERE invoice.docstatus = 1 AND invoice.posting_date = %(to_date)s
			AND mode.type = 'Cash'
		""",
		{"to_date": today},
		as_dict=True,
	)
	pos_cash_today = flt(pos_cash_rows[0].amount) if pos_cash_rows else 0.0
	cod_remittance_rows = frappe.db.sql(
		"""
		SELECT COALESCE(SUM(actual_amount), 0) AS amount
		FROM `tabCOD Remittance`
		WHERE docstatus = 1 AND posting_date = %(to_date)s
		""",
		{"to_date": today},
		as_dict=True,
	)
	cod_remitted_today = flt(cod_remittance_rows[0].amount) if cod_remittance_rows else 0.0

	item_rows = frappe.db.sql(
		"""
		SELECT item_code, SUM(sold_qty) AS sold_qty, SUM(revenue) AS revenue
		FROM (
			SELECT sii.item_code, SUM(sii.stock_qty) AS sold_qty,
				SUM(sii.base_net_amount) AS revenue
			FROM `tabSales Invoice Item` sii
			INNER JOIN `tabSales Invoice` si ON si.name = sii.parent
			WHERE si.docstatus = 1 AND EXISTS (
				SELECT 1 FROM `tabSales Order` so
				WHERE so.omni_sales_invoice = COALESCE(NULLIF(si.return_against, ''), si.name)
				AND so.docstatus = 1 AND so.omni_is_online = 1
			)
				AND si.posting_date BETWEEN %(item_from_date)s AND %(to_date)s
			GROUP BY sii.item_code
			UNION ALL
			SELECT pii.item_code, SUM(pii.stock_qty) AS sold_qty,
				SUM(pii.base_net_amount) AS revenue
			FROM `tabPOS Invoice Item` pii
			INNER JOIN `tabPOS Invoice` pi ON pi.name = pii.parent
			WHERE pi.docstatus = 1
				AND pi.posting_date BETWEEN %(item_from_date)s AND %(to_date)s
			GROUP BY pii.item_code
		) item_sales
		GROUP BY item_code
		HAVING SUM(sold_qty) > 0
		""",
		{"done": DONE, "item_from_date": item_start, "to_date": today},
		as_dict=True,
	)
	top_by_quantity = sorted(
		item_rows, key=lambda row: (flt(row.sold_qty), flt(row.revenue)), reverse=True
	)[:10]
	top_by_revenue = sorted(
		item_rows, key=lambda row: (flt(row.revenue), flt(row.sold_qty)), reverse=True
	)[:10]

	stock_rows = frappe.db.sql(
		"""
		SELECT bin.item_code, item.item_name, SUM(bin.actual_qty) AS stock_qty
		FROM `tabBin` bin
		LEFT JOIN `tabItem` item ON item.name = bin.item_code
		WHERE bin.actual_qty > 0
		GROUP BY bin.item_code, item.item_name
		HAVING SUM(bin.actual_qty) > 0
		ORDER BY stock_qty DESC, bin.item_code ASC
		LIMIT 10
		""",
		as_dict=True,
	)

	user_roles = set(frappe.get_roles())
	can_dispatch = bool(
		frappe.session.user == "Administrator"
		or user_roles.intersection({"System Manager", ROLE_STORE_MANAGER})
	)
	pending_dispatch = []
	if can_dispatch:
		from omni_retail.orders.dispatch import get_pending_dispatch_orders

		pending_dispatch = get_pending_dispatch_orders()

	return {
		"can_dispatch": can_dispatch,
		"pending_dispatch": pending_dispatch,
		"kpis": {
			"revenue_today": flt(revenue_today),
			"revenue_week": flt(revenue_week),
			"pos_cash_today": pos_cash_today,
			"cod_remitted_today": cod_remitted_today,
			"cash_received_today": pos_cash_today + cod_remitted_today,
			"first_delivery_rate": first_delivery_rate,
			"average_processing_minutes": average_minutes,
			"cod_held": cod_held,
		},
		"charts": {
			"revenue_by_channel": {
				"labels": date_labels,
				"datasets": [
					{"name": "Web", "values": channel_values["Web"]},
					{"name": "POS", "values": channel_values["POS"]},
				],
			},
			"store_revenue_summary": [
				{"store": store.name, "store_name": store.store_name or store.name,
				 "pos": store_totals[store.name]["POS"], "web": store_totals[store.name]["Web"],
				 "total": sum(store_totals[store.name].values())} for store in stores
			],
			"revenue_by_store": {
				"labels": date_labels,
				"datasets": [
					{
						"name": store.store_name or store.name,
						"values": store_values[store.name],
					}
					for store in stores
				],
			},
			"orders_by_status": {
				"labels": [row.status for row in status_rows],
				"values": [flt(row.order_count) for row in status_rows],
			},
			"top_items": {
				"by_quantity": {
					"labels": [row.item_code for row in top_by_quantity],
					"values": [flt(row.sold_qty) for row in top_by_quantity],
				},
				"by_revenue": {
					"labels": [row.item_code for row in top_by_revenue],
					"values": [flt(row.revenue) for row in top_by_revenue],
				},
			},
			"top_stock": {
				"labels": [row.item_code for row in stock_rows],
				"values": [flt(row.stock_qty) for row in stock_rows],
			},
		},
	}


@frappe.whitelist()
def get_dashboard_home_data():
	"""Return permission-checked records used by the dashboard landing view."""
	_require_dashboard_access()
	recent_orders = frappe.get_list(
		"Sales Order",
		filters={"docstatus": 1},
		fields=["name", "customer", "customer_name", "grand_total", "omni_status", "omni_is_online", "status"],
		order_by="modified desc",
		page_length=5,
	)

	can_view_transfer_plans = frappe.has_permission("Transfer Plan", "read")
	transfer_plans = []
	if can_view_transfer_plans:
		transfer_plans = frappe.get_list(
			"Transfer Plan",
			filters={"docstatus": ["!=", 2]},
			fields=["name", "central_warehouse", "posting_date", "modified", "stock_entry", "docstatus"],
			order_by="modified desc",
			page_length=4,
		)
		plan_names = [plan.name for plan in transfer_plans]
		if plan_names:
			items = frappe.get_all(
				"Transfer Plan Item",
				filters={"parent": ["in", plan_names], "parenttype": "Transfer Plan", "parentfield": "items"},
				fields=["parent", "from_warehouse", "to_warehouse", "item_code"],
			)
			warehouse_names = {
				warehouse
				for row in items
				for warehouse in (row.from_warehouse, row.to_warehouse)
				if warehouse
			}
			warehouse_labels = {
				row.name: row.warehouse_name or row.name
				for row in frappe.get_all(
					"Warehouse", filters={"name": ["in", list(warehouse_names)]}, fields=["name", "warehouse_name"]
				)
			} if warehouse_names else {}
			items_by_plan = {}
			for row in items:
				group = items_by_plan.setdefault(row.parent, {"item_codes": set(), "routes": []})
				group["item_codes"].add(row.item_code)
				route = f"{warehouse_labels.get(row.from_warehouse, row.from_warehouse)} → {warehouse_labels.get(row.to_warehouse, row.to_warehouse)}"
				if route not in group["routes"]:
					group["routes"].append(route)
			for plan in transfer_plans:
				group = items_by_plan.get(plan.name, {})
				plan.item_count = len(group.get("item_codes", set()))
				plan.route_label = ", ".join(group.get("routes", [])[:2]) or plan.central_warehouse
				plan.modified_label = str(plan.posting_date or plan.modified or "")

	return {
		"recent_orders": recent_orders,
		"transfer_plans": transfer_plans,
		"can_view_transfer_plans": bool(can_view_transfer_plans),
	}
