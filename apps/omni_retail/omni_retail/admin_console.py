"""API Quản trị Doanh nghiệp (/boss) cho toàn bộ 10 phân hệ ClothShop (dữ liệu thực 100% từ ERPNext/Frappe)."""

import json

import frappe
from frappe.utils import cint, flt, formatdate, getdate, nowdate

from omni_retail.constants import (
	DELIVERY_HOME,
	DONE,
	PAY_COD,
	ROLE_SALES_STAFF,
	ROLE_SHIPPER,
	ROLE_STORE_MANAGER,
	ROLE_WAREHOUSE_MANAGER,
	SHIPPING,
)
from omni_retail.omni_retail.page.omni_dashboard.revenue_analytics import (
	_build_inventory_snapshot,
	_store_warehouse_maps,
	get_allowed_store_scope,
	get_revenue_dashboard,
	resolve_date_range,
)


def _require_manager_access():
	roles = set(frappe.get_roles())
	if frappe.session.user != "Administrator" and not roles.intersection({"System Manager", ROLE_STORE_MANAGER}):
		frappe.throw("Chỉ Quản trị hệ thống hoặc Quản lý điểm bán lẻ mới có quyền truy cập.", frappe.PermissionError)


def _require_system_admin():
	roles = set(frappe.get_roles())
	if frappe.session.user != "Administrator" and "System Manager" not in roles:
		frappe.throw("Chỉ Quản trị hệ thống (System Manager / Administrator) mới có quyền thao tác mục này.", frappe.PermissionError)


def _resolve_scope_warehouses(scope, store=None):
	wh_to_store, store_to_wh = _store_warehouse_maps(scope)
	selected = scope["allowed_warehouses"]
	if store:
		mapped = store_to_wh.get(store)
		if mapped and (selected is None or mapped in selected):
			selected = [mapped]
		else:
			selected = []
	return selected, wh_to_store, store_to_wh


def _growth_pct(curr, prev):
	c, p = flt(curr), flt(prev)
	if abs(p) < 1e-6:
		return None
	return round(((c - p) / abs(p)) * 100.0, 1)


def _operating_expenses_breakdown(start, end, warehouses=None):
	"""Lấy chi phí vận hành thực tế từ Sổ cái (GL Entry), loại trừ Giá vốn COGS."""
	params = {"start": start, "end": end}
	wh_clause = ""
	if warehouses is not None:
		if not warehouses:
			return 0.0, []
		# Lọc theo Cost Center hoặc Warehouse nếu GL có gắn cost_center chi nhánh, giữ toàn công ty khi chọn chung
		cc_list = [
			cc for cc in frappe.get_all("Cost Center", filters={"disabled": 0}, pluck="name") if cc
		]
		if cc_list:
			params["ccs"] = tuple(cc_list)
			wh_clause = " AND (g.cost_center IS NULL OR g.cost_center IN %(ccs)s)"

	rows = frappe.db.sql(
		f"""
		SELECT a.name AS account, a.account_name,
			COALESCE(SUM(g.debit - g.credit), 0) AS amount
		FROM `tabGL Entry` g
		INNER JOIN `tabAccount` a ON a.name = g.account
		WHERE g.is_cancelled = 0
			AND g.posting_date BETWEEN %(start)s AND %(end)s
			AND a.root_type = 'Expense'
			AND COALESCE(a.account_type, '') NOT IN ('Cost of Goods Sold', 'Stock Adjustment', 'Expenses Included In Valuation')
			AND a.account_name NOT LIKE '%%Cost of Goods%%'
			AND a.account_name NOT LIKE '%%Giá vốn%%'
			AND a.account_name NOT LIKE '%%Stock%%'
			{wh_clause}
		GROUP BY a.name, a.account_name
		HAVING ABS(amount) > 0.01
		ORDER BY amount DESC
		""",
		params,
		as_dict=True,
	)
	total = sum(flt(r.amount) for r in rows)
	return round(total), [
		{"account": r.account, "account_name": r.account_name or r.account, "amount": round(flt(r.amount))}
		for r in rows
	]


def _build_inventory_in_out_series(start, end, warehouses=None):
	"""Biểu đồ Nhập – Xuất – Tồn đồng bộ từ Stock Ledger Entry (SLE)."""
	import math
	from frappe.utils import add_days

	params = {"start": start, "end": end}
	wh_clause = ""
	if warehouses is not None:
		if not warehouses:
			return {"labels": [], "qty_in": [], "qty_out": [], "ending_qty": []}
		params["whs"] = tuple(warehouses)
		wh_clause = " AND warehouse IN %(whs)s"

	open_row = frappe.db.sql(
		f"""
		SELECT COALESCE(SUM(actual_qty), 0) AS qty
		FROM `tabStock Ledger Entry`
		WHERE is_cancelled = 0 AND posting_date < %(start)s
			{wh_clause}
		""",
		params,
		as_dict=True,
	)
	running = flt(open_row[0].qty) if open_row else 0.0

	daily = frappe.db.sql(
		f"""
		SELECT posting_date,
			COALESCE(SUM(CASE WHEN actual_qty > 0 THEN actual_qty ELSE 0 END), 0) AS qty_in,
			COALESCE(SUM(CASE WHEN actual_qty < 0 THEN ABS(actual_qty) ELSE 0 END), 0) AS qty_out,
			COALESCE(SUM(actual_qty), 0) AS net_qty
		FROM `tabStock Ledger Entry`
		WHERE is_cancelled = 0 AND posting_date BETWEEN %(start)s AND %(end)s
			{wh_clause}
		GROUP BY posting_date
		ORDER BY posting_date ASC
		""",
		params,
		as_dict=True,
	)
	by_date = {str(r.posting_date): r for r in daily}
	out = {"labels": [], "qty_in": [], "qty_out": [], "ending_qty": []}
	span = max(1, (end - start).days + 1)
	step = 1 if span <= 35 else max(1, math.ceil(span / 31))
	cur = start
	while cur <= end:
		iso = str(cur)
		# Nếu step > 1 thì gộp trong khoảng [cur, cur + step - 1]
		qin, qout, net = 0.0, 0.0, 0.0
		for off in range(step):
			d_iso = str(add_days(cur, off))
			rec = by_date.get(d_iso)
			if rec:
				qin += flt(rec.qty_in)
				qout += flt(rec.qty_out)
				net += flt(rec.net_qty)
		running += net
		out["labels"].append(iso)
		out["qty_in"].append(round(qin, 2))
		out["qty_out"].append(round(qout, 2))
		out["ending_qty"].append(round(running, 2))
		cur = add_days(cur, step)
	return out


def _build_admin_staff_performance(start, end, warehouses=None, channel="all"):
	"""Hiệu suất bán hàng theo nhân viên (POS + Online) đồng bộ bộ lọc."""
	ch = (channel or "all").strip().lower()
	staff_map = {}
	wh_pi = ""
	wh_so = ""
	params = {"start": start, "end": end}
	if warehouses is not None:
		if not warehouses:
			return []
		params["whs"] = tuple(warehouses)
		wh_pi = " AND COALESCE(NULLIF(set_warehouse, ''), '') IN %(whs)s"
		wh_so = " AND COALESCE(NULLIF(set_warehouse, ''), '') IN %(whs)s"

	if ch in ("all", "pos"):
		for row in frappe.db.sql(
			f"""
			SELECT owner AS user, COUNT(*) AS cnt, COALESCE(SUM(base_net_total), 0) AS rev
			FROM `tabPOS Invoice`
			WHERE docstatus = 1 AND COALESCE(is_return, 0) = 0
				AND posting_date BETWEEN %(start)s AND %(end)s
				{wh_pi}
			GROUP BY owner
			""",
			params,
			as_dict=True,
		):
			b = staff_map.setdefault(row.user, {"user": row.user, "pos_orders": 0, "online_orders": 0, "revenue": 0.0})
			b["pos_orders"] += cint(row.cnt)
			b["revenue"] += flt(row.rev)

	if ch in ("all", "online"):
		for row in frappe.db.sql(
			f"""
			SELECT COALESCE(NULLIF(omni_handled_by, ''), owner) AS user, COUNT(*) AS cnt,
				COALESCE(SUM(COALESCE(NULLIF(rounded_total, 0), grand_total)), 0) AS rev
			FROM `tabSales Order`
			WHERE docstatus = 1 AND omni_is_online = 1
				AND omni_status NOT IN ('Đã hủy', 'Đã trả hàng')
				AND transaction_date BETWEEN %(start)s AND %(end)s
				{wh_so}
			GROUP BY COALESCE(NULLIF(omni_handled_by, ''), owner)
			""",
			params,
			as_dict=True,
		):
			b = staff_map.setdefault(row.user, {"user": row.user, "pos_orders": 0, "online_orders": 0, "revenue": 0.0})
			b["online_orders"] += cint(row.cnt)
			b["revenue"] += flt(row.rev)

	out = []
	for u, b in staff_map.items():
		tot = b["pos_orders"] + b["online_orders"]
		rev = round(b["revenue"])
		out.append(
			{
				"user": u,
				"full_name": frappe.utils.get_fullname(u) or u,
				"pos_orders": b["pos_orders"],
				"online_orders": b["online_orders"],
				"total_orders": tot,
				"revenue": rev,
				"aov": round(rev / tot) if tot > 0 else 0,
			}
		)
	out.sort(key=lambda r: r["revenue"], reverse=True)
	return out


def _operational_order_counts(start, end, warehouses=None, channel="all"):
	"""Đếm trạng thái xử lý đơn hàng thực tế đồng bộ kỳ & kho."""
	ch = (channel or "all").strip().lower()
	counts = {"pending": 0, "shipping": 0, "completed": 0, "cancelled_returned": 0}
	params = {"start": start, "end": end}
	wh_so = ""
	wh_pi = ""
	if warehouses is not None:
		if not warehouses:
			return counts
		params["whs"] = tuple(warehouses)
		wh_so = " AND COALESCE(NULLIF(set_warehouse, ''), '') IN %(whs)s"
		wh_pi = " AND COALESCE(NULLIF(set_warehouse, ''), '') IN %(whs)s"

	if ch in ("all", "online"):
		for r in frappe.db.sql(
			f"""
			SELECT COALESCE(NULLIF(omni_status, ''), 'Chờ xác nhận') AS st, COUNT(*) AS cnt
			FROM `tabSales Order`
			WHERE docstatus = 1 AND omni_is_online = 1
				AND transaction_date BETWEEN %(start)s AND %(end)s
				{wh_so}
			GROUP BY st
			""",
			params,
			as_dict=True,
		):
			cnt = cint(r.cnt)
			if r.st == DONE:
				counts["completed"] += cnt
			elif r.st == SHIPPING:
				counts["shipping"] += cnt
			elif r.st in ("Đã hủy", "Đã trả hàng"):
				counts["cancelled_returned"] += cnt
			else:
				counts["pending"] += cnt

	if ch in ("all", "pos"):
		for r in frappe.db.sql(
			f"""
			SELECT COALESCE(is_return, 0) AS is_ret, COUNT(*) AS cnt
			FROM `tabPOS Invoice`
			WHERE docstatus = 1 AND posting_date BETWEEN %(start)s AND %(end)s
				{wh_pi}
			GROUP BY COALESCE(is_return, 0)
			""",
			params,
			as_dict=True,
		):
			if cint(r.is_ret):
				counts["cancelled_returned"] += cint(r.cnt)
			else:
				counts["completed"] += cint(r.cnt)
	return counts


# ---------------------------------------------------------------------------
# 1. DASHBOARD TỔNG QUAN
# ---------------------------------------------------------------------------
@frappe.whitelist()
def get_admin_dashboard(preset="last_30", from_date=None, to_date=None, store=None, channel="all"):
	"""KPI 4 nhóm (Kinh doanh, Tài chính, Kho vận, Vận hành), đối soát chuẩn kế toán, 10 biểu đồ."""
	_require_manager_access()
	ch = (channel or "all").strip().lower()
	rev = get_revenue_dashboard(preset=preset, from_date=from_date, to_date=to_date, store=store, channel=ch)
	scope = get_allowed_store_scope()
	selected_whs, _, _ = _resolve_scope_warehouses(scope, store=store)
	start, end, prev_start, prev_end = resolve_date_range(preset, from_date, to_date)

	opex_curr, _ = _operating_expenses_breakdown(start, end, selected_whs)
	opex_prev, _ = _operating_expenses_breakdown(prev_start, prev_end, selected_whs)

	k = rev["kpis"]
	pk = rev["prev_kpis"]
	inv = rev["inventory"]
	inv_sum = inv["summary"]
	total_cost = round(flt(k["cogs"]) + opex_curr)
	net_profit = round(flt(k["gross_profit"]) - opex_curr)
	prev_net_profit = round(flt(pk["gross_profit"]) - opex_prev)
	net_margin_pct = round((net_profit / flt(k["net_revenue"]) * 100.0), 2) if flt(k["net_revenue"]) > 0 else 0.0

	# Việc cần xử lý & Trạng thái vận hành
	from omni_retail.orders.dispatch import get_pending_dispatch_orders

	pending_dispatch = get_pending_dispatch_orders()
	pending_plans = frappe.db.count("Purchase Plan", {"status": "Chờ duyệt"})
	pending_po_count = frappe.db.count(
		"Purchase Order", {"docstatus": 1, "status": ["in", ["To Receive and Bill", "To Receive"]]}
	)
	draft_cod = frappe.db.count("COD Remittance", {"docstatus": 0})
	urgent_count = len(pending_dispatch) + pending_plans + draft_cod

	op_counts = _operational_order_counts(start, end, selected_whs, channel=ch)
	prev_op_counts = _operational_order_counts(prev_start, prev_end, selected_whs, channel=ch)

	cf_period = (rev.get("cod_cashflow") or {}).get("period") or {}
	cod_held_amt = round(flt(cf_period.get("cod_held_by_shipper")))
	cod_pending_verif = round(flt(cf_period.get("cod_pending_verification")))
	cod_unreconciled = cod_held_amt + cod_pending_verif

	trend = rev.get("trend") or {}
	pos_rev = round(sum(flt(x) for x in trend.get("pos") or ()))
	web_rev = round(sum(flt(x) for x in trend.get("web") or ()))

	# Chuỗi OpEx & Lợi nhuận ròng đồng bộ theo kỳ trend
	trend_labels = trend.get("labels") or []
	opex_series = [0] * len(trend_labels)
	if opex_curr > 0 and trend_labels:
		gl_rows = frappe.db.sql(
			"""
			SELECT DATE_FORMAT(g.posting_date, %(fmt)s) AS bucket,
				COALESCE(SUM(g.debit - g.credit), 0) AS amt
			FROM `tabGL Entry` g
			INNER JOIN `tabAccount` a ON a.name = g.account
			WHERE g.is_cancelled = 0 AND g.posting_date BETWEEN %(start)s AND %(end)s
				AND a.root_type = 'Expense'
				AND COALESCE(a.account_type, '') NOT IN ('Cost of Goods Sold', 'Stock Adjustment', 'Expenses Included In Valuation')
				AND a.account_name NOT LIKE '%%Cost of Goods%%'
				AND a.account_name NOT LIKE '%%Giá vốn%%'
				AND a.account_name NOT LIKE '%%Stock%%'
			GROUP BY bucket
			""",
			{
				"start": start,
				"end": end,
				"fmt": "%Y-%m" if trend.get("granularity") == "month" else "%Y-%m-%d",
			},
			as_dict=True,
		)
		opex_by_bucket = {r.bucket: round(flt(r.amt)) for r in gl_rows}
		opex_series = [opex_by_bucket.get(lbl, 0) for lbl in trend_labels]
	trend["operating_expenses"] = opex_series
	trend["net_profit"] = [
		round(flt((trend.get("profit") or [0] * len(trend_labels))[i]) - opex_series[i])
		for i in range(len(trend_labels))
	]

	kpis_payload = {
		"gross_before_discount": k.get("gross_before_discount", k["gross_revenue"]),
		"discount_total": k.get("discount_total", 0),
		"return_value": k.get("return_value", k["sales_deductions"]),
		"gross_revenue": k["gross_revenue"],
		"sales_deductions": k["sales_deductions"],
		"net_revenue": k["net_revenue"],
		"ordered_revenue": k.get("ordered_revenue", k["net_revenue"]),
		"cogs": k["cogs"],
		"operating_expenses": opex_curr,
		"has_opex_entries": opex_curr > 0,
		"total_cost": total_cost,
		"gross_profit": k["gross_profit"],
		"net_profit": net_profit,
		"profit_margin": k["profit_margin"],
		"gross_margin_pct": k["profit_margin"],
		"net_margin_pct": net_margin_pct,
		"orders_count": k["total_orders"],
		"pos_revenue": pos_rev,
		"web_revenue": web_rev,
		"aov": k["aov"],
		"collected_revenue": k["collected_revenue"],
		"receivable_amount": k["receivable_amount"],
		"inventory_qty": inv_sum["total_qty"],
		"inventory_value": inv_sum["total_value"],
		"low_stock_count": inv_sum["low_stock"],
		"out_of_stock_count": inv_sum["out_of_stock"],
		"slow_moving_count": inv_sum["slow_moving"],
		"inventory_alert_total": inv_sum["low_stock"] + inv_sum["out_of_stock"],
		"pending_orders_count": op_counts["pending"],
		"shipping_orders_count": op_counts["shipping"],
		"completed_orders_count": op_counts["completed"],
		"cancelled_returned_count": op_counts["cancelled_returned"],
		"cod_held_amount": cod_held_amt,
		"cod_pending_verification": cod_pending_verif,
		"cod_unreconciled_amount": cod_unreconciled,
		"urgent_count": urgent_count,
		"pending_dispatch_count": len(pending_dispatch),
		"pending_plans_count": pending_plans,
		"pending_po_count": pending_po_count,
		"pending_purchase_count": pending_plans + pending_po_count,
		"draft_cod_count": draft_cod,
		"revenue_growth_pct": _growth_pct(k["net_revenue"], pk["net_revenue"]),
		"profit_growth_pct": _growth_pct(net_profit, prev_net_profit),
		"gross_profit_growth_pct": _growth_pct(k["gross_profit"], pk["gross_profit"]),
		"orders_growth_pct": _growth_pct(k["total_orders"], pk["total_orders"]),
		"aov_growth_pct": _growth_pct(k["aov"], pk["aov"]),
		"cogs_growth_pct": _growth_pct(k["cogs"], pk["cogs"]),
		"opex_growth_pct": _growth_pct(opex_curr, opex_prev),
	}

	prev_summary = {
		"net_revenue": pk["net_revenue"],
		"cogs": pk["cogs"],
		"gross_profit": pk["gross_profit"],
		"operating_expenses": opex_prev,
		"net_profit": prev_net_profit,
		"orders_count": pk["total_orders"],
		"aov": pk["aov"],
		"completed_orders_count": prev_op_counts["completed"],
	}

	inventory_trend = _build_inventory_in_out_series(start, end, selected_whs)
	staff_performance = _build_admin_staff_performance(start, end, selected_whs, channel=ch)

	# Khuyến mãi & Nhà cung cấp tóm tắt cho 10 biểu đồ trên Dashboard
	promo_chart = _build_promotion_chart_data(start, end, selected_whs)
	supplier_chart = _build_supplier_chart_data(start, end)

	return {
		"period": rev["period"],
		"channel": ch,
		"scope": rev["scope"],
		"store_options": rev["filters"]["stores"],
		"kpis": kpis_payload,
		"prev_kpis": prev_summary,
		"accrual_summary": rev["accrual_summary"],
		"cashflow_summary": cf_period,
		"trend": trend,
		"store_comparison": rev["store_comparison"],
		"top_products": rev["top_10_products"],
		"inventory_by_warehouse": inv.get("by_warehouse") or [],
		"inventory_alert_rules": inv_sum.get("alert_rules") or {},
		"inventory_trend": inventory_trend,
		"top_slow_moving": (inv.get("slow_moving_rows") or [])[:10],
		"staff_performance": staff_performance[:10],
		"promotion_chart": promo_chart,
		"supplier_chart": supplier_chart,
	}


def _build_promotion_chart_data(start, end, warehouses=None):
	"""Tổng hợp lượt dùng & tiền giảm theo mã Coupon/Khuyến mãi thực tế trong kỳ."""
	params = {"start": start, "end": end}
	wh_pi = ""
	wh_so = ""
	if warehouses is not None:
		if not warehouses:
			return []
		params["whs"] = tuple(warehouses)
		wh_pi = " AND COALESCE(NULLIF(set_warehouse, ''), '') IN %(whs)s"
		wh_so = " AND COALESCE(NULLIF(set_warehouse, ''), '') IN %(whs)s"

	buckets = {}
	for r in frappe.db.sql(
		f"""
		SELECT COALESCE(NULLIF(omni_applied_coupon_code, ''), NULLIF(omni_applied_promo_label, ''), 'Khác') AS code,
			COUNT(*) AS uses,
			COALESCE(SUM(COALESCE(omni_promo_discount_amount, discount_amount, 0)), 0) AS discount_val,
			COALESCE(SUM(base_net_total), 0) AS revenue
		FROM `tabPOS Invoice`
		WHERE docstatus = 1 AND is_return = 0
			AND posting_date BETWEEN %(start)s AND %(end)s
			AND (COALESCE(omni_applied_coupon_code, '') != '' OR COALESCE(discount_amount, 0) > 0)
			{wh_pi}
		GROUP BY code
		""",
		params,
		as_dict=True,
	):
		b = buckets.setdefault(r.code, {"code": r.code, "uses": 0, "discount_amount": 0.0, "revenue": 0.0})
		b["uses"] += cint(r.uses)
		b["discount_amount"] += flt(r.discount_val)
		b["revenue"] += flt(r.revenue)

	for r in frappe.db.sql(
		f"""
		SELECT COALESCE(NULLIF(so.omni_applied_coupon_code, ''), cc.coupon_code, so.coupon_code) AS code,
			COUNT(*) AS uses,
			COALESCE(SUM(COALESCE(NULLIF(so.omni_promo_discount_amount, 0), so.discount_amount, 0)), 0) AS discount_val,
			COALESCE(SUM(COALESCE(NULLIF(so.rounded_total, 0), so.grand_total)), 0) AS revenue
		FROM `tabSales Order` so
		LEFT JOIN `tabCoupon Code` cc ON cc.name = so.coupon_code
		WHERE so.docstatus = 1 AND so.omni_is_online = 1
			AND so.omni_status NOT IN ('Đã hủy', 'Đã trả hàng')
			AND so.transaction_date BETWEEN %(start)s AND %(end)s
			AND (COALESCE(so.omni_applied_coupon_code, '') != '' OR COALESCE(so.coupon_code, '') != '' OR COALESCE(so.discount_amount, 0) > 0)
			{wh_so}
		GROUP BY code
		""",
		params,
		as_dict=True,
	):
		key = r.code or "Ưu đãi đơn"
		b = buckets.setdefault(key, {"code": key, "uses": 0, "discount_amount": 0.0, "revenue": 0.0})
		b["uses"] += cint(r.uses)
		b["discount_amount"] += flt(r.discount_val)
		b["revenue"] += flt(r.revenue)

	rows = [
		{
			"code": b["code"],
			"uses": b["uses"],
			"discount_amount": round(b["discount_amount"]),
			"revenue": round(b["revenue"]),
		}
		for b in buckets.values()
	]
	rows.sort(key=lambda x: (x["revenue"], x["uses"]), reverse=True)
	return rows[:10]


def _build_supplier_chart_data(start, end):
	"""Tổng hợp giá trị nhập hàng & công nợ theo Nhà cung cấp thực tế."""
	pr_map = {}
	for r in frappe.db.sql(
		"""
		SELECT supplier, COUNT(*) AS pr_cnt, COALESCE(SUM(base_grand_total), 0) AS total_val
		FROM `tabPurchase Receipt`
		WHERE docstatus = 1 AND posting_date BETWEEN %(start)s AND %(end)s
		GROUP BY supplier
		""",
		{"start": start, "end": end},
		as_dict=True,
	):
		pr_map[r.supplier] = {"pr_count": cint(r.pr_cnt), "purchase_value": round(flt(r.total_val))}

	# Nếu kỳ chọn chưa có PR, fallback lũy kế để phản ánh nhà cung cấp đang hợp tác
	if not pr_map:
		for r in frappe.db.sql(
			"""
			SELECT supplier, COUNT(*) AS pr_cnt, COALESCE(SUM(base_grand_total), 0) AS total_val
			FROM `tabPurchase Receipt`
			WHERE docstatus = 1
			GROUP BY supplier
			""",
			as_dict=True,
		):
			pr_map[r.supplier] = {"pr_count": cint(r.pr_cnt), "purchase_value": round(flt(r.total_val))}

	pay_map = {}
	for r in frappe.db.sql(
		"""
		SELECT supplier, COALESCE(SUM(outstanding_amount), 0) AS due
		FROM `tabPurchase Invoice`
		WHERE docstatus = 1 AND outstanding_amount > 0
		GROUP BY supplier
		""",
		as_dict=True,
	):
		pay_map[r.supplier] = round(flt(r.due))

	out = []
	for s in frappe.get_all("Supplier", fields=["name", "supplier_name"], order_by="supplier_name asc"):
		p = pr_map.get(s.name) or {"pr_count": 0, "purchase_value": 0}
		due = pay_map.get(s.name, 0)
		out.append(
			{
				"supplier": s.name,
				"supplier_name": s.supplier_name or s.name,
				"pr_count": p["pr_count"],
				"purchase_value": p["purchase_value"],
				"payable_amount": due,
			}
		)
	out.sort(key=lambda x: (x["purchase_value"], x["payable_amount"]), reverse=True)
	return out[:10]


@frappe.whitelist()
def get_kpi_drilldown(metric="net_revenue", preset="last_30", from_date=None, to_date=None, store=None, channel="all", page=1, page_size=25):
	"""Trả bảng chứng từ / bản ghi chi tiết khi người dùng nhấn vào thẻ KPI trên Dashboard."""
	_require_manager_access()
	scope = get_allowed_store_scope()
	selected_whs, wh_to_store, _ = _resolve_scope_warehouses(scope, store=store)
	start, end, _, _ = resolve_date_range(preset, from_date, to_date)
	ch = (channel or "all").strip().lower()
	m = (metric or "net_revenue").strip().lower()

	headers = []
	rows = []
	title = "Chi tiết chỉ số"

	if m in ("net_revenue", "pos_revenue", "web_revenue", "orders_count", "aov", "cogs", "gross_profit", "collected_revenue"):
		target_ch = "pos" if m == "pos_revenue" else ("online" if m == "web_revenue" else ch)
		title = {
			"net_revenue": "Chi tiết hóa đơn ghi nhận Doanh thu thuần",
			"pos_revenue": "Chi tiết hóa đơn bán tại quầy (POS)",
			"web_revenue": "Chi tiết hóa đơn kênh Online",
			"orders_count": "Danh sách đơn hàng/hóa đơn hợp lệ",
			"cogs": "Chi tiết Giá vốn hàng bán (COGS) theo hóa đơn",
			"gross_profit": "Chi tiết Lợi nhuận gộp theo hóa đơn",
			"collected_revenue": "Chi tiết Thực thu từ hóa đơn",
			"aov": "Chi tiết Giá trị đơn hàng trung bình (AOV)",
		}.get(m, "Chi tiết bán hàng")
		headers = ["Mã chứng từ", "Kênh", "Ngày", "Chi nhánh / Kho", "Doanh thu thuần", "Giá vốn (COGS)", "Lợi nhuận gộp"]
		from omni_retail.omni_retail.page.omni_dashboard.revenue_analytics import _fetch_sales_lines

		lines, inv_meta = _fetch_sales_lines(start, end, warehouses=selected_whs, channel=target_ch)
		inv_agg = {}
		for l in lines:
			k = (l.voucher_type, l.invoice_name)
			b = inv_agg.setdefault(
				k,
				{
					"name": l.invoice_name,
					"channel": l.channel,
					"date": str(l.posting_date),
					"store": wh_to_store.get(l.warehouse, ("", l.warehouse or "Khác"))[1],
					"net": 0.0,
					"cogs": 0.0,
					"profit": 0.0,
				},
			)
			b["net"] += flt(l.net_amount)
			b["cogs"] += flt(l.cogs)
			b["profit"] += flt(l.profit)
		for b in sorted(inv_agg.values(), key=lambda x: (x["date"], x["name"]), reverse=True):
			rows.append([b["name"], b["channel"], b["date"], b["store"], round(b["net"]), round(b["cogs"]), round(b["profit"])])
	elif m in ("operating_expenses", "net_profit"):
		title = "Chi tiết Chi phí vận hành từ Sổ cái (GL Entry)"
		headers = ["Tài khoản kế toán", "Tên tài khoản", "Số tiền phát sinh"]
		_, opex_rows = _operating_expenses_breakdown(start, end, selected_whs)
		rows = [[r["account"], r["account_name"], r["amount"]] for r in opex_rows]
	elif m in ("inventory_qty", "inventory_value", "low_stock", "out_of_stock", "slow_moving"):
		title_map = {
			"inventory_qty": "Chi tiết tồn kho theo SKU & Kho",
			"inventory_value": "Chi tiết giá trị tồn kho theo giá vốn",
			"low_stock": "Danh sách SKU sắp hết hàng",
			"out_of_stock": "Danh sách SKU đã hết hàng",
			"slow_moving": "Danh sách SKU tồn lâu (>= 30 ngày không xuất)",
		}
		title = title_map[m]
		headers = ["Mã SKU", "Tên sản phẩm", "Kho / Chi nhánh", "Số lượng tồn", "Đơn giá vốn", "Giá trị tồn", "Tình trạng"]
		snap = _build_inventory_snapshot(warehouses=selected_whs, wh_to_store=wh_to_store)
		for r in snap["rows"]:
			codes = {a["code"] for a in r["alerts"]}
			if m == "low_stock" and "low" not in codes:
				continue
			if m == "out_of_stock" and "out" not in codes:
				continue
			if m == "slow_moving" and "slow" not in codes:
				continue
			rows.append([
				r["item_code"], r["item_name"], r["store_name"],
				r["actual_qty"], r["valuation_rate"], r["stock_value"],
				", ".join(a["label"] for a in r["alerts"]) or "Ổn định",
			])
	elif m in ("pending_orders", "shipping_orders", "completed_orders", "cancelled_returned", "ordered_revenue"):
		title_map = {
			"pending_orders": "Đơn hàng đang chờ xử lý",
			"shipping_orders": "Đơn hàng đang giao",
			"completed_orders": "Đơn hàng giao thành công",
			"cancelled_returned": "Đơn hoàn / hủy",
			"ordered_revenue": "Chi tiết Doanh thu đặt hàng",
		}
		title = title_map[m]
		headers = ["Mã đơn hàng", "Ngày", "Khách hàng", "Chi nhánh", "Trạng thái", "Tổng tiền"]
		params = {"start": start, "end": end}
		wh_so = ""
		if selected_whs is not None:
			params["whs"] = tuple(selected_whs) if selected_whs else ("__none__",)
			wh_so = " AND COALESCE(NULLIF(set_warehouse, ''), '') IN %(whs)s"
		st_filter = {
			"pending_orders": " AND omni_status NOT IN ('Thành công', 'Đang giao hàng', 'Đã hủy', 'Đã trả hàng')",
			"shipping_orders": " AND omni_status = 'Đang giao hàng'",
			"completed_orders": " AND omni_status = 'Thành công'",
			"cancelled_returned": " AND omni_status IN ('Đã hủy', 'Đã trả hàng')",
			"ordered_revenue": " AND omni_status NOT IN ('Đã hủy', 'Đã trả hàng')",
		}[m]
		if ch in ("all", "online"):
			for so in frappe.db.sql(
				f"""
				SELECT name, transaction_date, customer_name, set_warehouse, omni_assigned_store, omni_status,
					COALESCE(NULLIF(rounded_total, 0), grand_total) AS total
				FROM `tabSales Order`
				WHERE docstatus = 1 AND omni_is_online = 1
					AND transaction_date BETWEEN %(start)s AND %(end)s
					{wh_so} {st_filter}
				ORDER BY transaction_date DESC, creation DESC
				LIMIT 150
				""",
				params,
				as_dict=True,
			):
				st_lbl = so.omni_assigned_store or wh_to_store.get(so.set_warehouse, ("", so.set_warehouse or "Chưa chia"))[1]
				rows.append([so.name, str(so.transaction_date), so.customer_name, st_lbl, so.omni_status, round(flt(so.total))])
	elif m == "cod_unreconciled":
		title = "Đơn COD đã giao nhưng chưa tất toán đối soát"
		headers = ["Mã đơn hàng", "Ngày giao", "Khách hàng", "Shipper", "Trạng thái đối soát", "Số tiền COD"]
		for so in frappe.db.sql(
			"""
			SELECT so.name, DATE(COALESCE(so.omni_delivered_at, so.modified)) AS dt,
				so.customer_name, so.omni_shipper,
				COALESCE(NULLIF(so.rounded_total, 0), so.grand_total) AS amt,
				EXISTS (
					SELECT 1 FROM `tabCOD Remittance Item` cri
					INNER JOIN `tabCOD Remittance` cr ON cr.name = cri.parent
					WHERE cri.sales_order = so.name AND cr.docstatus = 0
				) AS in_draft
			FROM `tabSales Order` so
			WHERE so.docstatus = 1 AND so.omni_is_online = 1
				AND so.omni_status = %(done)s AND so.omni_payment_method = %(cod)s
				AND COALESCE(so.omni_cod_remitted, 0) = 0
			ORDER BY dt DESC
			""",
			{"done": DONE, "cod": PAY_COD},
			as_dict=True,
		):
			rows.append([
				so.name, str(so.dt), so.customer_name,
				frappe.utils.get_fullname(so.omni_shipper) if so.omni_shipper else "Chưa gán",
				"Chờ duyệt phiếu nộp COD" if cint(so.in_draft) else "Shipper đang giữ",
				round(flt(so.amt)),
			])
	elif m == "pending_purchase":
		title = "Kế hoạch mua hàng & Đơn đặt hàng NCC chờ xử lý"
		headers = ["Mã chứng từ", "Loại", "Đối tượng / Tiêu đề", "Ngày", "Trạng thái", "Giá trị"]
		for pp in frappe.get_all(
			"Purchase Plan", filters={"status": "Chờ duyệt"}, fields=["name", "title", "run_date", "total_amount"]
		):
			rows.append([pp.name, "Kế hoạch mua hàng", pp.title or pp.name, str(pp.run_date), "Chờ duyệt", round(flt(pp.total_amount))])
		for po in frappe.get_all(
			"Purchase Order",
			filters={"docstatus": 1, "status": ["in", ["To Receive and Bill", "To Receive"]]},
			fields=["name", "supplier_name", "transaction_date", "status", "grand_total"],
		):
			rows.append([po.name, "Đơn đặt hàng (PO)", po.supplier_name, str(po.transaction_date), po.status, round(flt(po.grand_total))])

	p = max(1, cint(page) or 1)
	ps = min(100, max(1, cint(page_size) or 25))
	total = len(rows)
	start_idx = (p - 1) * ps
	return {
		"title": title,
		"metric": m,
		"headers": headers,
		"rows": rows[start_idx : start_idx + ps],
		"total": total,
		"page": p,
		"page_size": ps,
	}


# ---------------------------------------------------------------------------
# 2. KINH DOANH (Đơn hàng, POS, Khách hàng, Khuyến mãi)
# ---------------------------------------------------------------------------
@frappe.whitelist()
def get_sales_module(preset="last_30", from_date=None, to_date=None, store=None, search="", channel="all"):
	_require_manager_access()
	scope = get_allowed_store_scope()
	selected_whs, wh_to_store, _ = _resolve_scope_warehouses(scope, store=store)
	start, end, _, _ = resolve_date_range(preset, from_date, to_date)
	q = (search or "").strip().lower()

	orders = []
	if selected_whs is None or selected_whs:
		wh_filter = ["in", selected_whs] if selected_whs is not None else None
		if channel in ("all", "online"):
			so_filters = {"docstatus": ["<", 2], "omni_is_online": 1, "transaction_date": ["between", [start, end]]}
			if wh_filter:
				so_filters["set_warehouse"] = wh_filter
			for so in frappe.get_all(
				"Sales Order",
				filters=so_filters,
				fields=[
					"name", "transaction_date", "customer", "customer_name",
					"set_warehouse", "omni_assigned_store", "omni_pickup_store",
					"omni_delivery_method", "omni_payment_method", "omni_payment_confirmed",
					"omni_status", "grand_total", "rounded_total", "docstatus",
				],
				order_by="creation desc",
				limit_page_length=80,
			):
				st_label = so.omni_assigned_store or so.omni_pickup_store or wh_to_store.get(so.set_warehouse, ("", so.set_warehouse or "Chưa chia"))[1]
				if q and q not in (so.name or "").lower() and q not in (so.customer_name or "").lower():
					continue
				orders.append(
					{
						"name": so.name,
						"channel": "Online",
						"date": str(so.transaction_date),
						"customer_name": so.customer_name or so.customer,
						"store_name": st_label or "Chưa chia",
						"delivery_method": so.omni_delivery_method or DELIVERY_HOME,
						"payment_method": so.omni_payment_method or "",
						"status": so.omni_status or ("Nháp" if so.docstatus == 0 else "Đã duyệt"),
						"grand_total": round(flt(so.rounded_total or so.grand_total)),
					}
				)

		if channel in ("all", "pos"):
			pi_filters = {"docstatus": 1, "posting_date": ["between", [start, end]]}
			if wh_filter:
				pi_filters["set_warehouse"] = wh_filter
			for pi in frappe.get_all(
				"POS Invoice",
				filters=pi_filters,
				fields=[
					"name", "posting_date", "customer", "customer_name",
					"set_warehouse", "pos_profile", "grand_total", "rounded_total",
					"is_return", "omni_applied_promo_label",
				],
				order_by="creation desc",
				limit_page_length=80,
			):
				st_label = wh_to_store.get(pi.set_warehouse, ("", pi.pos_profile or pi.set_warehouse or ""))[1]
				if q and q not in (pi.name or "").lower() and q not in (pi.customer_name or "").lower():
					continue
				orders.append(
					{
						"name": pi.name,
						"channel": "POS tại quầy",
						"date": str(pi.posting_date),
						"customer_name": pi.customer_name or pi.customer,
						"store_name": st_label,
						"delivery_method": "Mua tại quầy",
						"payment_method": pi.omni_applied_promo_label or "Tại quầy",
						"status": "Hóa đơn trả hàng" if cint(pi.is_return) else "Hoàn tất",
						"grand_total": round(flt(pi.rounded_total or pi.grand_total)),
					}
				)

	orders.sort(key=lambda r: (r["date"], r["name"]), reverse=True)

	# Khách hàng & Điểm tích lũy
	cust_spend = {}
	for row in frappe.db.sql(
		"""
		SELECT customer, COUNT(*) AS cnt, COALESCE(SUM(grand_total), 0) AS total
		FROM `tabPOS Invoice` WHERE docstatus = 1 AND is_return = 0
		GROUP BY customer
		""",
		as_dict=True,
	):
		b = cust_spend.setdefault(row.customer, {"orders": 0, "spent": 0.0})
		b["orders"] += cint(row.cnt)
		b["spent"] += flt(row.total)
	for row in frappe.db.sql(
		"""
		SELECT customer, COUNT(*) AS cnt, COALESCE(SUM(grand_total), 0) AS total
		FROM `tabSales Invoice` WHERE docstatus = 1 AND is_return = 0 AND COALESCE(is_pos, 0) = 0
		GROUP BY customer
		""",
		as_dict=True,
	):
		b = cust_spend.setdefault(row.customer, {"orders": 0, "spent": 0.0})
		b["orders"] += cint(row.cnt)
		b["spent"] += flt(row.total)

	points_map = {}
	if frappe.db.exists("DocType", "Loyalty Point Entry"):
		for lp in frappe.db.sql(
			"SELECT customer, COALESCE(SUM(loyalty_points), 0) AS pts FROM `tabLoyalty Point Entry` GROUP BY customer",
			as_dict=True,
		):
			points_map[lp.customer] = cint(lp.pts)

	from omni_retail.customers import get_internal_customer_names

	internal_customers = get_internal_customer_names()
	customers = []
	for c in frappe.get_all(
		"Customer",
		filters={"disabled": 0},
		fields=["name", "customer_name", "mobile_no", "email_id", "loyalty_program", "loyalty_program_tier"],
		order_by="customer_name asc",
		limit_page_length=300,
	):
		if c.name in internal_customers:
			continue
		if q and q not in (c.customer_name or "").lower() and q not in (c.mobile_no or "").lower():
			continue
		sp = cust_spend.get(c.name, {"orders": 0, "spent": 0.0})
		customers.append(
			{
				"name": c.name,
				"customer_name": c.customer_name or c.name,
				"mobile_no": c.mobile_no or "",
				"email_id": c.email_id or "",
				"loyalty_tier": c.loyalty_program_tier or ("Bạc" if c.loyalty_program else "Khách lẻ"),
				"loyalty_points": points_map.get(c.name, 0),
				"orders_count": sp["orders"],
				"total_spent": round(sp["spent"]),
			}
		)
	customers.sort(key=lambda r: r["total_spent"], reverse=True)

	# Khuyến mãi, Coupon & Voucher tập trung
	from omni_retail.promotions import get_promotions_module

	promos = get_promotions_module(start, end, warehouses=selected_whs)
	return {
		"orders": orders[:120],
		"customers": customers[:150],
		"promo_summary": promos["summary"],
		"pricing_rules": promos["pricing_rules"],
		"coupons": promos["coupons"],
		"item_groups": frappe.get_all("Item Group", filters={"is_group": 0}, pluck="name", order_by="name asc"),
		"items_lookup": frappe.get_all("Item", filters={"disabled": 0, "has_variants": 0}, fields=["name", "item_name"], limit_page_length=200),
	}


@frappe.whitelist()
def save_promotion_bundle(payload_json):
	_require_manager_access()
	from omni_retail.promotions import save_promotion_bundle as _save_promo

	return _save_promo(payload_json)


@frappe.whitelist()
def toggle_pricing_rule(name, disable):
	_require_manager_access()
	if not frappe.db.exists("Pricing Rule", name):
		frappe.throw("Không tìm thấy quy tắc khuyến mãi.")
	frappe.db.set_value("Pricing Rule", name, "disable", cint(disable))
	return {"name": name, "disable": cint(disable)}


@frappe.whitelist()
def create_quick_coupon(coupon_name, coupon_code, pricing_rule, maximum_use=100, valid_upto=None):
	_require_manager_access()
	code = (coupon_code or "").strip().upper()
	if not code or not coupon_name or not pricing_rule:
		frappe.throw("Vui lòng nhập đầy đủ Tên, Mã coupon và Quy tắc khuyến mãi áp dụng.")
	if not frappe.db.exists("Pricing Rule", pricing_rule):
		frappe.throw("Quy tắc khuyến mãi không tồn tại.")
	doc = frappe.get_doc(
		{
			"doctype": "Coupon Code",
			"coupon_name": coupon_name.strip(),
			"coupon_code": code,
			"coupon_type": "Promotional",
			"pricing_rule": pricing_rule,
			"maximum_use": max(1, cint(maximum_use) or 100),
			"valid_from": nowdate(),
			"valid_upto": valid_upto or None,
		}
	)
	doc.flags.ignore_permissions = True
	doc.insert()
	return {"name": doc.name, "coupon_code": doc.coupon_code}


# ---------------------------------------------------------------------------
# 3. SẢN PHẨM (Danh mục, SKU, Biến thể, Giá vốn, Giá bán)
# ---------------------------------------------------------------------------
@frappe.whitelist()
def get_products_module(store=None, item_group=None, search=""):
	_require_manager_access()
	scope = get_allowed_store_scope()
	selected_whs, _, _ = _resolve_scope_warehouses(scope, store=store)
	q = (search or "").strip().lower()

	filters = {"disabled": 0, "has_variants": 0}
	if item_group:
		filters["item_group"] = item_group

	items = frappe.get_all(
		"Item",
		filters=filters,
		fields=[
			"name", "item_name", "item_group", "variant_of", "image",
			"valuation_rate", "last_purchase_rate", "standard_rate", "omni_min_stock",
		],
		order_by="item_group asc, name asc",
		limit_page_length=300,
	)

	# Giá bán niêm yết (Standard Selling) & Ảnh template
	tpl_codes = list({it.variant_of for it in items if it.variant_of and not it.image})
	tpl_imgs = {}
	if tpl_codes:
		for t in frappe.get_all("Item", filters={"name": ["in", tpl_codes]}, fields=["name", "image"]):
			tpl_imgs[t.name] = t.image or ""

	price_map = {}
	for ip in frappe.get_all(
		"Item Price",
		filters={"selling": 1, "price_list": "Standard Selling"},
		fields=["item_code", "price_list_rate"],
		order_by="modified desc",
		limit_page_length=1000,
	):
		price_map.setdefault(ip.item_code, flt(ip.price_list_rate))

	# Thuộc tính Màu / Size
	attr_map = {}
	item_names = [it.name for it in items]
	if item_names:
		for a in frappe.get_all(
			"Item Variant Attribute",
			filters={"parent": ["in", item_names]},
			fields=["parent", "attribute", "attribute_value"],
			limit_page_length=1000,
		):
			attr_map.setdefault(a.parent, {})[a.attribute] = a.attribute_value

	# Tồn kho & Giá vốn bình quân theo Bin
	bin_filters = {}
	if selected_whs is not None:
		bin_filters["warehouse"] = ["in", selected_whs] if selected_whs else ["in", ["__none__"]]
	stock_map = {}
	cost_map = {}
	for b in frappe.get_all("Bin", filters=bin_filters, fields=["item_code", "actual_qty", "valuation_rate", "stock_value"], limit_page_length=2000):
		stock_map[b.item_code] = stock_map.get(b.item_code, 0.0) + flt(b.actual_qty)
		if flt(b.valuation_rate) > 0:
			c = cost_map.setdefault(b.item_code, {"val": 0.0, "qty": 0.0, "rate": 0.0})
			if flt(b.actual_qty) > 0:
				c["val"] += flt(b.stock_value)
				c["qty"] += flt(b.actual_qty)
			else:
				c["rate"] = flt(b.valuation_rate)

	out_items = []
	for it in items:
		attrs = attr_map.get(it.name, {})
		color = attrs.get("Màu") or attrs.get("Color") or ""
		size = attrs.get("Kích cỡ") or attrs.get("Size") or ""
		if q and q not in it.name.lower() and q not in (it.item_name or "").lower() and q not in (it.item_group or "").lower():
			continue

		c_info = cost_map.get(it.name) or {}
		avg_cost = (c_info["val"] / c_info["qty"]) if c_info.get("qty", 0) > 0 else (c_info.get("rate") or flt(it.valuation_rate) or flt(it.last_purchase_rate))
		sell = price_map.get(it.name) or flt(it.standard_rate)
		margin = round(((sell - avg_cost) / sell * 100.0), 1) if sell > 0 else 0.0
		out_items.append(
			{
				"item_code": it.name,
				"item_name": it.item_name or it.name,
				"item_group": it.item_group or "",
				"variant_of": it.variant_of or "",
				"color": color,
				"size": size,
				"image": it.image or tpl_imgs.get(it.variant_of) or "/assets/omni_retail/images/product-placeholder.svg",
				"cost_rate": round(avg_cost),
				"selling_price": round(sell),
				"margin_pct": margin,
				"stock_qty": round(stock_map.get(it.name, 0.0), 2),
			}
		)

	groups = frappe.get_all("Item Group", filters={"is_group": 0}, pluck="name", order_by="name asc")
	templates_count = frappe.db.count("Item", {"disabled": 0, "has_variants": 1})
	avg_margin = round(sum(r["margin_pct"] for r in out_items) / len(out_items), 1) if out_items else 0.0
	return {
		"summary": {
			"total_templates": templates_count,
			"total_skus": len(out_items),
			"avg_margin": avg_margin,
		},
		"item_groups": groups,
		"items": out_items,
	}


@frappe.whitelist()
def update_item_selling_price(item_code, new_rate):
	_require_manager_access()
	rate = flt(new_rate)
	if rate <= 0:
		frappe.throw("Giá bán mới phải lớn hơn 0.")
	if not frappe.db.exists("Item", item_code):
		frappe.throw("Không tìm thấy sản phẩm.")

	existing = frappe.db.get_value(
		"Item Price", {"item_code": item_code, "price_list": "Standard Selling", "selling": 1}, "name"
	)
	if existing:
		frappe.db.set_value("Item Price", existing, "price_list_rate", rate)
	else:
		frappe.get_doc(
			{
				"doctype": "Item Price",
				"item_code": item_code,
				"price_list": "Standard Selling",
				"selling": 1,
				"price_list_rate": rate,
			}
		).insert(ignore_permissions=True)
	frappe.db.set_value("Item", item_code, "standard_rate", rate)
	return {"item_code": item_code, "selling_price": round(rate)}


# ---------------------------------------------------------------------------
# 4. KHO VẬN (Tồn kho, Nhập/Xuất, Điều chuyển, Kiểm kê, Cảnh báo)
# ---------------------------------------------------------------------------
@frappe.whitelist()
def get_inventory_module(store=None, search="", only_alerts=0):
	_require_manager_access()
	scope = get_allowed_store_scope()
	selected_whs, wh_to_store, _ = _resolve_scope_warehouses(scope, store=store)
	snap = _build_inventory_snapshot(warehouses=selected_whs, wh_to_store=wh_to_store)
	q = (search or "").strip().lower()

	rows = []
	for r in snap["rows"]:
		if cint(only_alerts) and not r["alerts"]:
			continue
		if q and q not in r["item_code"].lower() and q not in r["item_name"].lower() and q not in r["store_name"].lower():
			continue
		rows.append(r)

	stock_entries = [
		{
			"name": se.name,
			"posting_date": formatdate(se.posting_date) if se.posting_date else "",
			"type": se.stock_entry_type,
			"from_wh": se.from_warehouse or "",
			"to_wh": se.to_warehouse or "",
			"remarks": se.remarks or "",
			"docstatus": cint(se.docstatus),
		}
		for se in frappe.get_all(
			"Stock Entry",
			filters={"docstatus": 1},
			fields=["name", "posting_date", "stock_entry_type", "from_warehouse", "to_warehouse", "remarks", "docstatus"],
			order_by="posting_date desc, creation desc",
			limit_page_length=25,
		)
	]

	warehouses = [
		{"name": wh, "label": wh_to_store.get(wh, (wh, wh))[1]}
		for wh in (selected_whs if selected_whs is not None else sorted(wh_to_store.keys()))
	]
	pending_plans = frappe.get_all(
		"Purchase Plan",
		filters={"status": "Chờ duyệt"},
		fields=["name", "title", "run_date", "total_amount"],
		order_by="creation desc",
		limit_page_length=15,
	)

	return {
		"summary": snap["summary"],
		"rows": rows[:150],
		"stock_entries": stock_entries,
		"warehouses": warehouses,
		"pending_plans": pending_plans,
	}


@frappe.whitelist()
def get_stock_transfers():
	"""Chỉ trả các dòng chuyển hàng liên quan đến kho được quản lý."""
	_require_manager_access()
	allowed = get_allowed_store_scope()["allowed_warehouses"]
	if allowed is not None and not allowed:
		return []
	scope_filter = ""
	if allowed is not None:
		scope_filter = "AND (d.s_warehouse IN %(warehouses)s OR d.t_warehouse IN %(warehouses)s)"
	rows = frappe.db.sql(
		f"""SELECT e.name, e.posting_date, e.docstatus, d.item_code, d.item_name,
			d.qty, d.uom, d.s_warehouse, d.t_warehouse
		FROM `tabStock Entry` e
		JOIN `tabStock Entry Detail` d ON d.parent = e.name
		WHERE e.purpose = 'Material Transfer' {scope_filter}
		ORDER BY e.posting_date DESC, e.creation DESC, d.idx""",
		{"warehouses": tuple(allowed or [])},
		as_dict=True,
	)
	transfers = {}
	for row in rows:
		if row.name not in transfers:
			transfers[row.name] = {
				"name": row.name,
				"date": formatdate(row.posting_date),
				"status": cint(row.docstatus),
				"lines": [],
			}
		transfers[row.name]["lines"].append({
			"code": row.item_code, "name": row.item_name, "qty": row.qty, "uom": row.uom,
			"source": row.s_warehouse, "target": row.t_warehouse,
		})
	return list(transfers.values())


@frappe.whitelist()
def get_transfer_plans_module():
	"""Trả về danh sách Transfer Plan (kèm chi tiết từng dòng) và lịch sử Stock Entry chuyển kho."""
	_require_manager_access()
	allowed = get_allowed_store_scope()["allowed_warehouses"]
	wh_labels = {}
	central_wh = frappe.db.get_single_value("Omni Retail Settings", "central_warehouse") or ""
	if central_wh:
		wh_labels[central_wh] = "Kho trung tâm"
	for st in frappe.get_all("Retail Store", fields=["name", "store_name", "warehouse"]):
		if st.warehouse:
			wh_labels[st.warehouse] = (st.store_name or st.name).replace("ClothShop ", "")

	plans_raw = frappe.get_all(
		"Transfer Plan",
		fields=[
			"name",
			"posting_date",
			"docstatus",
			"central_warehouse",
			"coverage_days",
			"source_purchase_plan",
			"source_purchase_receipt",
			"stock_entry",
		],
		order_by="posting_date desc, creation desc",
		limit_page_length=100,
	)
	plan_names = [p.name for p in plans_raw]
	items_by_plan = {}
	if plan_names:
		item_rows = frappe.get_all(
			"Transfer Plan Item",
			filters={"parent": ["in", plan_names]},
			fields=[
				"name",
				"parent",
				"item_code",
				"from_warehouse",
				"to_warehouse",
				"current_qty",
				"target_qty",
				"suggested_qty",
				"transfer_qty",
				"batch_no",
				"distance_km",
				"allocation_reason",
			],
			order_by="idx asc",
			limit_page_length=2000,
		)
		item_codes = list({r.item_code for r in item_rows if r.item_code})
		item_names = {}
		if item_codes:
			for it in frappe.get_all("Item", filters={"name": ["in", item_codes]}, fields=["name", "item_name"]):
				item_names[it.name] = it.item_name or it.name
		for r in item_rows:
			if allowed is not None and r.from_warehouse not in allowed and r.to_warehouse not in allowed:
				continue
			items_by_plan.setdefault(r.parent, []).append(
				{
					"name": r.name,
					"code": r.item_code,
					"item_name": item_names.get(r.item_code, r.item_code),
					"from_wh": r.from_warehouse,
					"from_label": wh_labels.get(r.from_warehouse, r.from_warehouse),
					"to_wh": r.to_warehouse,
					"to_label": wh_labels.get(r.to_warehouse, r.to_warehouse),
					"current_qty": flt(r.current_qty),
					"target_qty": flt(r.target_qty),
					"suggested_qty": flt(r.suggested_qty),
					"transfer_qty": flt(r.transfer_qty),
					"batch_no": r.batch_no or "",
					"distance_km": round(flt(r.distance_km), 1) if r.distance_km else None,
					"reason": r.allocation_reason or "",
				}
			)

	plans = []
	for p in plans_raw:
		lines = items_by_plan.get(p.name, [])
		if allowed is not None and not lines:
			continue
		plans.append(
			{
				"name": p.name,
				"date": formatdate(p.posting_date),
				"status": cint(p.docstatus),
				"central_label": wh_labels.get(p.central_warehouse, p.central_warehouse or "Kho trung tâm"),
				"coverage_days": cint(p.coverage_days),
				"source_purchase_plan": p.source_purchase_plan or "",
				"source_purchase_receipt": p.source_purchase_receipt or "",
				"stock_entry": p.stock_entry or "",
				"total_qty": round(sum(flt(l["transfer_qty"]) for l in lines), 2),
				"sku_count": len({l["code"] for l in lines}),
				"target_labels": sorted({l["to_label"] for l in lines if l["to_label"]}),
				"lines": lines,
			}
		)

	return {
		"plans": plans,
		"stock_entries": get_stock_transfers(),
	}


@frappe.whitelist()
def create_quick_stock_audit(warehouse, item_code, counted_qty, reason=None):
	"""Kiểm kê điều chỉnh tồn kho thực tế qua Stock Entry (hỗ trợ cả SKU quản lý theo lô)."""
	_require_manager_access()
	scope = get_allowed_store_scope()
	if scope["allowed_warehouses"] is not None and warehouse not in scope["allowed_warehouses"]:
		frappe.throw("Bạn không có quyền kiểm kê kho này.", frappe.PermissionError)
	if not frappe.db.exists("Warehouse", warehouse) or not frappe.db.exists("Item", item_code):
		frappe.throw("Kho hoặc sản phẩm không hợp lệ.")

	target_qty = flt(counted_qty)
	if target_qty < 0:
		frappe.throw("Số lượng kiểm kê không được âm.")

	cur_qty = flt(frappe.db.get_value("Bin", {"item_code": item_code, "warehouse": warehouse}, "actual_qty"))
	diff = target_qty - cur_qty
	if abs(diff) < 1e-6:
		return {"changed": False, "actual_qty": cur_qty, "message": "Số lượng khớp hệ thống, không cần điều chỉnh."}

	company = frappe.db.get_value("Warehouse", warehouse, "company") or "ClothShop"
	item_doc = frappe.get_cached_doc("Item", item_code)
	se_type = "Material Receipt" if diff > 0 else "Material Issue"
	item_row = {
		"item_code": item_code,
		"qty": abs(diff),
		"use_serial_batch_fields": 0,
	}
	if diff > 0:
		item_row["t_warehouse"] = warehouse
		item_row["basic_rate"] = flt(item_doc.valuation_rate) or flt(item_doc.last_purchase_rate) or 100000
	else:
		item_row["s_warehouse"] = warehouse

	se = frappe.get_doc(
		{
			"doctype": "Stock Entry",
			"stock_entry_type": se_type,
			"company": company,
			"posting_date": nowdate(),
			"remarks": reason or f"Kiểm kê điều chỉnh tồn ({cur_qty:g} -> {target_qty:g})",
			"items": [item_row],
		}
	)
	se.flags.ignore_permissions = True
	se.insert()
	se.submit()
	new_qty = flt(frappe.db.get_value("Bin", {"item_code": item_code, "warehouse": warehouse}, "actual_qty"))
	return {"changed": True, "stock_entry": se.name, "previous_qty": cur_qty, "actual_qty": new_qty}


# ---------------------------------------------------------------------------
# 5. GIAO HÀNG & ĐỐI SOÁT COD
# ---------------------------------------------------------------------------
@frappe.whitelist()
def get_delivery_cod_module(preset="last_30", from_date=None, to_date=None, store=None):
	_require_manager_access()
	from omni_retail import boss_hub

	boss = boss_hub.get_boss_overview()
	scope = get_allowed_store_scope()
	selected_whs, wh_to_store, _ = _resolve_scope_warehouses(scope, store=store)
	start, end, _, _ = resolve_date_range(preset, from_date, to_date)

	so_filters = {"docstatus": 1, "omni_is_online": 1, "transaction_date": ["between", [start, end]]}
	if selected_whs is not None:
		so_filters["set_warehouse"] = ["in", selected_whs] if selected_whs else ["in", ["__none__"]]

	tracking = frappe.get_all(
		"Sales Order",
		filters=so_filters,
		fields=[
			"name", "transaction_date", "customer_name", "omni_status",
			"omni_delivery_method", "omni_assigned_store", "omni_pickup_store",
			"omni_shipper", "omni_payment_method", "omni_payment_confirmed",
			"omni_cod_remitted", "grand_total", "rounded_total",
		],
		order_by="modified desc",
		limit_page_length=100,
	)

	status_counts = {}
	unremitted_cod = 0.0
	for r in tracking:
		st = r.omni_status or "Khác"
		status_counts[st] = status_counts.get(st, 0) + 1
		if r.omni_status == DONE and r.omni_payment_method == PAY_COD and not cint(r.omni_cod_remitted):
			unremitted_cod += flt(r.rounded_total or r.grand_total)

	remittances = [
		{
			"name": cr.name,
			"shipper": cr.shipper,
			"shipper_name": frappe.utils.get_fullname(cr.shipper) if cr.shipper else "",
			"remittance_date": formatdate(cr.posting_date) if cr.posting_date else "",
			"expected_amount": round(flt(cr.expected_amount)),
			"actual_amount": round(flt(cr.actual_amount)),
			"difference_amount": round(flt(cr.difference_amount)),
			"docstatus": cint(cr.docstatus),
			"status": "Đã xác nhận" if cr.docstatus == 1 else "Chờ duyệt",
		}
		for cr in frappe.get_all(
			"COD Remittance",
			filters={"docstatus": ["<", 2]},
			fields=["name", "shipper", "posting_date", "expected_amount", "actual_amount", "difference_amount", "docstatus"],
			order_by="docstatus asc, posting_date desc, creation desc",
			limit_page_length=40,
		)
	]

	return {
		"dispatch_orders": boss["dispatch_orders"],
		"shippers": boss["shippers"],
		"status_counts": status_counts,
		"tracking_orders": [
			{
				"name": t.name,
				"date": str(t.transaction_date),
				"customer_name": t.customer_name,
				"status": t.omni_status,
				"delivery_method": t.omni_delivery_method,
				"store": t.omni_assigned_store or t.omni_pickup_store or "Chưa chia",
				"shipper_name": frappe.utils.get_fullname(t.omni_shipper) if t.omni_shipper else "Chưa gán",
				"payment_method": t.omni_payment_method,
				"cod_remitted": cint(t.omni_cod_remitted),
				"grand_total": round(flt(t.rounded_total or t.grand_total)),
			}
			for t in tracking
		],
		"remittances": remittances,
		"cod_summary": {
			"unremitted_cod": round(unremitted_cod),
			"draft_count": sum(1 for r in remittances if r["docstatus"] == 0),
			"confirmed_total": sum(r["actual_amount"] for r in remittances if r["docstatus"] == 1),
		},
	}


# ---------------------------------------------------------------------------
# 6. TÀI CHÍNH (Doanh thu, Chi phí, Lợi nhuận, Công nợ, Chốt ca)
# ---------------------------------------------------------------------------
@frappe.whitelist()
def get_finance_module(preset="last_30", from_date=None, to_date=None, store=None):
	_require_manager_access()
	rev = get_revenue_dashboard(preset=preset, from_date=from_date, to_date=to_date, store=store)
	scope = get_allowed_store_scope()
	selected_whs, _, _ = _resolve_scope_warehouses(scope, store=store)
	start, end, _, _ = resolve_date_range(preset, from_date, to_date)
	opex_total, opex_rows = _operating_expenses_breakdown(start, end, selected_whs)

	acc = rev["accrual_summary"]
	net_profit = round(flt(acc["gross_profit"]) - opex_total)

	receivables = frappe.get_all(
		"Sales Invoice",
		filters={"docstatus": 1, "outstanding_amount": [">", 0]},
		fields=["name", "customer_name", "posting_date", "grand_total", "outstanding_amount"],
		order_by="posting_date desc",
		limit_page_length=30,
	)
	payables = frappe.get_all(
		"Purchase Invoice",
		filters={"docstatus": 1, "outstanding_amount": [">", 0]},
		fields=["name", "supplier_name", "posting_date", "grand_total", "outstanding_amount"],
		order_by="posting_date desc",
		limit_page_length=30,
	)

	return {
		"period": rev["period"],
		"accrual": {
			**acc,
			"operating_expenses": opex_total,
			"total_cost": round(flt(acc["cogs"]) + opex_total),
			"net_profit": net_profit,
		},
		"opex_breakdown": opex_rows,
		"cashflow": rev["cod_cashflow"]["period"],
		"daily_reconciliation": rev["daily_reconciliation"],
		"receivables": receivables,
		"payables": payables,
	}


# ---------------------------------------------------------------------------
# 7. CHI NHÁNH (Cửa hàng, POS, Kho, Nhân viên từng chi nhánh)
# ---------------------------------------------------------------------------
@frappe.whitelist()
def get_branches_module(preset="last_30", from_date=None, to_date=None):
	_require_manager_access()
	rev = get_revenue_dashboard(preset=preset, from_date=from_date, to_date=to_date)
	scope = get_allowed_store_scope()
	store_perf = {s.get("store_id"): s for s in (rev.get("store_comparison") or [])}

	# Tồn kho tổng hợp theo kho
	wh_stock = {}
	for b in frappe.db.sql(
		"SELECT warehouse, COALESCE(SUM(actual_qty), 0) AS qty, COALESCE(SUM(stock_value), 0) AS val FROM `tabBin` GROUP BY warehouse",
		as_dict=True,
	):
		wh_stock[b.warehouse] = {"qty": round(flt(b.qty)), "value": round(flt(b.val))}

	branches = []
	for st in scope["allowed_stores"]:
		doc = frappe.get_doc("Retail Store", st.name)
		pos_prof = frappe.db.get_value("POS Profile", {"warehouse": doc.warehouse}, "name") if doc.warehouse else None
		staff = []
		if pos_prof:
			for u in frappe.get_all("POS Profile User", filters={"parent": pos_prof}, fields=["user", "default"]):
				staff.append({"user": u.user, "full_name": frappe.utils.get_fullname(u.user), "default": cint(u.default)})
		open_shift = None
		if pos_prof:
			open_shift = frappe.db.get_value(
				"POS Opening Entry", {"pos_profile": pos_prof, "docstatus": 1, "status": "Open"}, "name"
			)
		perf = store_perf.get(doc.name) or {}
		stk = wh_stock.get(doc.warehouse, {"qty": 0, "value": 0})
		branches.append(
			{
				"name": doc.name,
				"store_name": doc.store_name or doc.name,
				"warehouse": doc.warehouse or "",
				"city": doc.city or "",
				"district": doc.district or "",
				"phone": doc.phone or "",
				"is_active": cint(doc.is_active),
				"manager": doc.manager or "",
				"manager_name": frappe.utils.get_fullname(doc.manager) if doc.manager else "Chưa gán",
				"pos_profile": pos_prof or "",
				"staff": staff,
				"open_shift": open_shift or "",
				"revenue": round(flt(perf.get("revenue"))),
				"profit": round(flt(perf.get("profit"))),
				"orders": cint(perf.get("orders")),
				"stock_qty": stk["qty"],
				"stock_value": stk["value"],
			}
		)

	staff_candidates = [
		{"user": u.name, "full_name": u.full_name or u.name}
		for u in frappe.get_all(
			"User",
			filters={"enabled": 1, "user_type": "System User", "name": ["not in", ["Guest", "Administrator"]]},
			fields=["name", "full_name"],
			order_by="full_name asc",
		)
	]

	return {
		"branches": branches,
		"staff_candidates": staff_candidates,
		"can_manage_branches": True,
	}


@frappe.whitelist()
def update_branch_assignment(store_name, manager=None, staff_users=None, is_active=None):
	_require_manager_access()
	scope = get_allowed_store_scope()
	if scope["is_restricted"] and store_name not in [s.name for s in scope["allowed_stores"]]:
		frappe.throw("Bạn không có quyền chỉnh sửa chi nhánh ngoài phạm vi được phân quyền.", frappe.PermissionError)
	if not frappe.db.exists("Retail Store", store_name):
		frappe.throw("Không tìm thấy chi nhánh.")

	store_doc = frappe.get_doc("Retail Store", store_name)
	if manager is not None:
		store_doc.manager = manager or None
	if is_active is not None:
		store_doc.is_active = cint(is_active)
	store_doc.flags.ignore_permissions = True
	store_doc.save()

	if staff_users is not None and store_doc.warehouse:
		if isinstance(staff_users, str):
			staff_users = json.loads(staff_users or "[]")
		pos_prof = frappe.db.get_value("POS Profile", {"warehouse": store_doc.warehouse}, "name")
		if pos_prof:
			pp = frappe.get_doc("POS Profile", pos_prof)
			pp.set("applicable_for_users", [])
			for idx, u in enumerate([x for x in staff_users if x and frappe.db.exists("User", x)]):
				pp.append("applicable_for_users", {"user": u, "default": 1 if idx == 0 else 0})
			pp.flags.ignore_permissions = True
			pp.save()

	return {"store_name": store_doc.name, "manager": store_doc.manager, "is_active": cint(store_doc.is_active)}


# ---------------------------------------------------------------------------
# 8. NGƯỜI DÙNG & PHÂN QUYỀN (Chỉ System Manager / Administrator)
# ---------------------------------------------------------------------------
@frappe.whitelist()
def get_users_module():
	_require_system_admin()
	from omni_retail.setup.install import ROLE_PROFILES

	users = []
	for u in frappe.get_all(
		"User",
		filters={"name": ["not in", ["Guest"]]},
		fields=["name", "full_name", "email", "enabled", "user_type", "role_profile_name", "last_login"],
		order_by="enabled desc, user_type asc, full_name asc",
	):
		roles = [r for r in frappe.get_roles(u.name) if r not in ("All", "Guest")]
		allowed_stores = frappe.get_all(
			"User Permission", filters={"user": u.name, "allow": "Retail Store"}, pluck="for_value"
		)
		users.append(
			{
				"name": u.name,
				"full_name": u.full_name or u.name,
				"email": u.email or u.name,
				"enabled": cint(u.enabled),
				"user_type": u.user_type,
				"role_profile": u.role_profile_name or "",
				"roles": roles[:6],
				"last_login": str(u.last_login)[:16] if u.last_login else "Chưa đăng nhập",
				"allowed_stores": allowed_stores,
			}
		)

	stores = frappe.get_all("Retail Store", fields=["name", "store_name", "warehouse"], order_by="store_name asc")
	return {
		"users": users,
		"role_profiles": list(ROLE_PROFILES.keys()) + ["System Manager"],
		"stores": stores,
	}


@frappe.whitelist()
def update_user_access(user_email, enabled=None, role_profile=None, allowed_stores=None):
	_require_system_admin()
	if not frappe.db.exists("User", user_email):
		frappe.throw("Không tìm thấy tài khoản người dùng.")
	if user_email == "Administrator" and enabled is not None and not cint(enabled):
		frappe.throw("Không thể vô hiệu hóa tài khoản Administrator.")

	u = frappe.get_doc("User", user_email)
	if enabled is not None:
		u.enabled = cint(enabled)
	if role_profile and user_email != "Administrator":
		from omni_retail.setup.install import ROLE_PROFILES

		if role_profile == "System Manager":
			u.role_profile_name = ""
			u.user_type = "System User"
			u.set("roles", [{"role": "System Manager"}])
		elif role_profile in ROLE_PROFILES:
			u.user_type = "Website User" if role_profile == ROLE_SHIPPER else "System User"
			u.role_profile_name = role_profile
			u.set("roles", [{"role": r} for r in ROLE_PROFILES[role_profile] if frappe.db.exists("Role", r)])
	u.flags.ignore_permissions = True
	u.save()

	if allowed_stores is not None and user_email != "Administrator":
		if isinstance(allowed_stores, str):
			allowed_stores = json.loads(allowed_stores or "[]")
		for up_name in frappe.get_all(
			"User Permission",
			filters={"user": user_email, "allow": ["in", ["Retail Store", "Warehouse"]]},
			pluck="name",
		):
			frappe.delete_doc("User Permission", up_name, ignore_permissions=True)
		for st_name in [s for s in (allowed_stores or []) if s and frappe.db.exists("Retail Store", s)]:
			frappe.get_doc(
				{"doctype": "User Permission", "user": user_email, "allow": "Retail Store", "for_value": st_name, "apply_to_all_doctypes": 1}
			).insert(ignore_permissions=True)
			wh = frappe.db.get_value("Retail Store", st_name, "warehouse")
			if wh and frappe.db.exists("Warehouse", wh):
				frappe.get_doc(
					{"doctype": "User Permission", "user": user_email, "allow": "Warehouse", "for_value": wh, "apply_to_all_doctypes": 1}
				).insert(ignore_permissions=True)
	frappe.clear_cache(user=user_email)
	return {"user": u.name, "enabled": cint(u.enabled), "role_profile": u.role_profile_name or ""}


@frappe.whitelist()
def create_staff_user(email, first_name, password, role_profile, allowed_stores=None):
	_require_system_admin()
	from omni_retail.setup.install import ROLE_PROFILES

	email = (email or "").strip().lower()
	if not email or not first_name or not password:
		frappe.throw("Vui lòng nhập đầy đủ Email, Họ tên và Mật khẩu.")
	if frappe.db.exists("User", email):
		frappe.throw("Email tài khoản đã tồn tại.")

	roles = ["System Manager"] if role_profile == "System Manager" else ROLE_PROFILES.get(role_profile, [])
	if not roles:
		frappe.throw("Vai trò không hợp lệ.")

	user = frappe.get_doc(
		{
			"doctype": "User",
			"email": email,
			"first_name": first_name.strip(),
			"user_type": "Website User" if role_profile == ROLE_SHIPPER else "System User",
			"send_welcome_email": 0,
			"new_password": password,
			"role_profile_name": role_profile if role_profile in ROLE_PROFILES else "",
			"roles": [{"role": r} for r in roles if frappe.db.exists("Role", r)],
		}
	)
	user.flags.ignore_permissions = True
	user.insert()
	if allowed_stores:
		update_user_access(user.name, allowed_stores=allowed_stores)
	return {"name": user.name, "full_name": user.full_name}


# ---------------------------------------------------------------------------
# 9. HỆ THỐNG (Nhật ký hoạt động, Thông báo, Cấu hình)
# ---------------------------------------------------------------------------
@frappe.whitelist()
def get_system_module():
	_require_system_admin()
	logs = [
		{
			"name": l.name,
			"user": l.user,
			"subject": frappe.utils.strip_html(l.subject or "")[:160],
			"status": l.status or "",
			"operation": l.operation or "",
			"creation": str(l.creation)[:19],
		}
		for l in frappe.get_all(
			"Activity Log",
			fields=["name", "user", "subject", "status", "operation", "creation"],
			order_by="creation desc",
			limit_page_length=40,
		)
	]
	notifications = [
		{
			"name": n.name,
			"subject": frappe.utils.strip_html(n.subject or "")[:160],
			"for_user": n.for_user,
			"read": cint(n.read),
			"creation": str(n.creation)[:19],
		}
		for n in frappe.get_all(
			"Notification Log",
			fields=["name", "subject", "for_user", "read", "creation"],
			order_by="creation desc",
			limit_page_length=25,
		)
	]
	s = frappe.get_cached_doc("Omni Retail Settings")
	settings = {
		"central_warehouse": s.central_warehouse or "",
		"pickup_expiry_days": cint(s.pickup_expiry_days),
		"max_delivery_attempts": cint(s.max_delivery_attempts),
		"return_window_days": cint(s.return_window_days),
		"cod_hold_limit": flt(s.cod_hold_limit),
		"cod_overdue_days": cint(s.cod_overdue_days),
		"cod_reminder_enabled": cint(s.cod_reminder_enabled),
		"cover_days": cint(s.cover_days),
		"safety_days": cint(s.safety_days),
		"payos_enabled": cint(s.payos_enabled),
		"ai_enabled": cint(s.ai_enabled),
	}
	return {"activity_logs": logs, "notifications": notifications, "settings": settings}


@frappe.whitelist()
def save_system_settings(settings_json):
	_require_system_admin()
	payload = json.loads(settings_json) if isinstance(settings_json, str) else (settings_json or {})
	doc = frappe.get_doc("Omni Retail Settings")
	int_fields = ("pickup_expiry_days", "max_delivery_attempts", "return_window_days", "cod_overdue_days", "cover_days", "safety_days")
	chk_fields = ("cod_reminder_enabled", "payos_enabled", "ai_enabled")
	for f in int_fields:
		if f in payload:
			doc.set(f, max(0, cint(payload[f])))
	for f in chk_fields:
		if f in payload:
			doc.set(f, cint(payload[f]))
	if "cod_hold_limit" in payload:
		doc.cod_hold_limit = max(0.0, flt(payload["cod_hold_limit"]))
	doc.flags.ignore_permissions = True
	doc.save()
	return {"saved": True}


# ---------------------------------------------------------------------------
# 10. QUẢN LÝ NHÀ CUNG CẤP (Supplier Management)
# ---------------------------------------------------------------------------
@frappe.whitelist()
def get_suppliers_module(preset="last_30", from_date=None, to_date=None, search="", status_filter="all"):
	"""Quản lý nhà cung cấp: hồ sơ, giá trị mua, số đơn, công nợ, lịch sử & 5 báo cáo NCC."""
	_require_manager_access()
	start, end, _, _ = resolve_date_range(preset, from_date, to_date)
	q = (search or "").strip().lower()
	sf = (status_filter or "all").strip()

	fields = ["name", "supplier_name", "supplier_group", "disabled", "mobile_no", "email_id", "primary_address"]
	optional_cols = [
		"omni_order_email", "omni_contact_person", "omni_phone",
		"omni_address_text", "omni_product_categories", "omni_cooperation_status", "omni_rating",
	]
	for col in optional_cols:
		if frappe.db.has_column("Supplier", col):
			fields.append(col)

	raw_suppliers = frappe.get_all("Supplier", fields=fields, order_by="supplier_name asc", limit_page_length=500)

	# Nhóm hàng cung cấp suy từ Item Supplier & Purchase Receipt Item
	cat_map = {}
	for row in frappe.db.sql(
		"""
		SELECT sup.supplier, GROUP_CONCAT(DISTINCT it.item_group SEPARATOR ', ') AS cats
		FROM `tabItem Supplier` sup
		INNER JOIN `tabItem` it ON it.name = sup.parent
		WHERE COALESCE(it.item_group, '') != ''
		GROUP BY sup.supplier
		""",
		as_dict=True,
	):
		cat_map[row.supplier] = row.cats or ""
	for row in frappe.db.sql(
		"""
		SELECT pr.supplier, GROUP_CONCAT(DISTINCT it.item_group SEPARATOR ', ') AS cats
		FROM `tabPurchase Receipt Item` pri
		INNER JOIN `tabPurchase Receipt` pr ON pr.name = pri.parent
		INNER JOIN `tabItem` it ON it.name = pri.item_code
		WHERE pr.docstatus = 1 AND COALESCE(it.item_group, '') != ''
		GROUP BY pr.supplier
		""",
		as_dict=True,
	):
		if row.supplier not in cat_map and row.cats:
			cat_map[row.supplier] = row.cats

	# PO stats
	po_rows = frappe.get_all(
		"Purchase Order",
		filters={"docstatus": 1},
		fields=["name", "supplier", "supplier_name", "transaction_date", "schedule_date", "status", "per_received", "base_grand_total"],
		order_by="transaction_date desc, creation desc",
		limit_page_length=200,
	)
	po_stats = {}
	po_sched_map = {}
	for po in po_rows:
		po_sched_map[po.name] = po.schedule_date
		b = po_stats.setdefault(po.supplier, {"po_count": 0, "period_po_count": 0, "po_value": 0.0, "fill_sum": 0.0})
		b["po_count"] += 1
		b["po_value"] += flt(po.base_grand_total)
		b["fill_sum"] += flt(po.per_received)
		if po.transaction_date and getdate(start) <= getdate(po.transaction_date) <= getdate(end):
			b["period_po_count"] += 1

	# PR stats (nhập kho)
	pr_rows = frappe.get_all(
		"Purchase Receipt",
		filters={"docstatus": 1},
		fields=["name", "supplier", "supplier_name", "posting_date", "status", "base_grand_total", "total_qty"],
		order_by="posting_date desc, creation desc",
		limit_page_length=200,
	)
	pr_po_links = {}
	if pr_rows:
		for pri in frappe.db.sql(
			"""
			SELECT DISTINCT parent, purchase_order
			FROM `tabPurchase Receipt Item`
			WHERE parent IN %(parents)s AND COALESCE(purchase_order, '') != ''
			""",
			{"parents": tuple(p.name for p in pr_rows)},
			as_dict=True,
		):
			pr_po_links.setdefault(pri.parent, pri.purchase_order)

	pr_stats = {}
	for pr in pr_rows:
		b = pr_stats.setdefault(pr.supplier, {"pr_count": 0, "total_val": 0.0, "period_val": 0.0, "on_time": 0, "checked": 0})
		b["pr_count"] += 1
		b["total_val"] += flt(pr.base_grand_total)
		if pr.posting_date and getdate(start) <= getdate(pr.posting_date) <= getdate(end):
			b["period_val"] += flt(pr.base_grand_total)
		po_name = pr_po_links.get(pr.name)
		if po_name and po_sched_map.get(po_name) and pr.posting_date:
			b["checked"] += 1
			if getdate(pr.posting_date) <= getdate(po_sched_map[po_name]):
				b["on_time"] += 1

	# Purchase Invoice (công nợ phải trả)
	pi_rows = frappe.get_all(
		"Purchase Invoice",
		filters={"docstatus": 1},
		fields=["name", "supplier", "supplier_name", "posting_date", "due_date", "status", "base_grand_total", "outstanding_amount"],
		order_by="posting_date desc, creation desc",
		limit_page_length=200,
	)
	pi_stats = {}
	today_d = getdate(nowdate())
	for pi in pi_rows:
		b = pi_stats.setdefault(pi.supplier, {"billed": 0.0, "payable": 0.0, "overdue": 0.0, "inv_count": 0})
		b["inv_count"] += 1
		b["billed"] += flt(pi.base_grand_total)
		out_amt = flt(pi.outstanding_amount)
		if out_amt > 0:
			b["payable"] += out_amt
			if pi.due_date and getdate(pi.due_date) < today_d:
				b["overdue"] += out_amt

	suppliers = []
	for s in raw_suppliers:
		coop = s.get("omni_cooperation_status") or ("Ngừng hợp tác" if cint(s.disabled) else "Đang hợp tác")
		if sf != "all" and coop != sf:
			continue
		pos = po_stats.get(s.name, {"po_count": 0, "period_po_count": 0, "po_value": 0.0, "fill_sum": 0.0})
		prs = pr_stats.get(s.name, {"pr_count": 0, "total_val": 0.0, "period_val": 0.0, "on_time": 0, "checked": 0})
		pis = pi_stats.get(s.name, {"billed": 0.0, "payable": 0.0, "overdue": 0.0, "inv_count": 0})

		total_purchase_val = round(prs["total_val"] or pos["po_value"])
		orders_total = pos["po_count"] + prs["pr_count"]
		fill_rate = round(pos["fill_sum"] / pos["po_count"], 1) if pos["po_count"] > 0 else (100.0 if prs["pr_count"] > 0 else None)
		on_time_rate = round((prs["on_time"] / prs["checked"]) * 100.0, 1) if prs["checked"] > 0 else (100.0 if prs["pr_count"] > 0 else None)
		rating = flt(s.get("omni_rating"))
		if rating <= 0 and fill_rate is not None:
			rating = round(min(5.0, max(3.0, 3.0 + (fill_rate / 100.0) * 2.0)), 1)

		item = {
			"name": s.name,
			"supplier_name": s.supplier_name or s.name,
			"supplier_group": s.supplier_group or "",
			"contact_person": s.get("omni_contact_person") or "—",
			"phone": s.get("omni_phone") or s.mobile_no or "",
			"email": s.get("omni_order_email") or s.email_id or "",
			"address": s.get("omni_address_text") or (frappe.utils.strip_html(s.primary_address or "") if s.primary_address else ""),
			"product_categories": s.get("omni_product_categories") or cat_map.get(s.name) or "Thời trang",
			"cooperation_status": coop,
			"disabled": cint(s.disabled),
			"po_count": pos["po_count"],
			"pr_count": prs["pr_count"],
			"orders_total": orders_total,
			"total_purchase_value": total_purchase_val,
			"period_purchase_value": round(prs["period_val"]),
			"payable_amount": round(pis["payable"]),
			"overdue_payable": round(pis["overdue"]),
			"fill_rate": fill_rate,
			"on_time_rate": on_time_rate,
			"rating": rating if rating > 0 else None,
		}
		if q and q not in item["name"].lower() and q not in item["supplier_name"].lower() and q not in item["phone"].lower() and q not in item["product_categories"].lower():
			continue
		suppliers.append(item)

	suppliers.sort(key=lambda r: (r["total_purchase_value"], r["payable_amount"]), reverse=True)
	supplier_groups = frappe.get_all("Supplier Group", filters={"is_group": 0}, pluck="name", order_by="name asc")

	return {
		"period": {"from_date": str(start), "to_date": str(end)},
		"summary": {
			"total_suppliers": len(suppliers),
			"active_suppliers": sum(1 for r in suppliers if r["cooperation_status"] == "Đang hợp tác"),
			"total_purchase_value": sum(r["total_purchase_value"] for r in suppliers),
			"total_payable": sum(r["payable_amount"] for r in suppliers),
			"overdue_payable": sum(r["overdue_payable"] for r in suppliers),
			"open_po_count": sum(1 for po in po_rows if flt(po.per_received) < 99.9),
		},
		"supplier_groups": supplier_groups,
		"suppliers": suppliers,
		"reports": {
			"top_by_value": sorted(suppliers, key=lambda r: r["total_purchase_value"], reverse=True)[:10],
			"top_by_orders": sorted(suppliers, key=lambda r: r["orders_total"], reverse=True)[:10],
			"payables_by_supplier": sorted([r for r in suppliers if r["payable_amount"] > 0], key=lambda r: r["payable_amount"], reverse=True),
			"receipt_history": [
				{
					"name": pr.name,
					"supplier": pr.supplier,
					"supplier_name": pr.supplier_name or pr.supplier,
					"posting_date": formatdate(pr.posting_date) if pr.posting_date else "",
					"total_qty": round(flt(pr.total_qty), 2),
					"grand_total": round(flt(pr.base_grand_total)),
					"status": pr.status,
				}
				for pr in pr_rows[:40]
			],
			"po_tracking": [
				{
					"name": po.name,
					"supplier": po.supplier,
					"supplier_name": po.supplier_name or po.supplier,
					"transaction_date": formatdate(po.transaction_date) if po.transaction_date else "",
					"schedule_date": formatdate(po.schedule_date) if po.schedule_date else "",
					"per_received": round(flt(po.per_received), 1),
					"grand_total": round(flt(po.base_grand_total)),
					"status": po.status,
				}
				for po in po_rows[:40]
			],
		},
	}


@frappe.whitelist()
def get_supplier_transactions(supplier):
	"""Lịch sử giao dịch mua hàng chi tiết (PO, PR, PI, Payment Entry) của 1 nhà cung cấp."""
	_require_manager_access()
	if not supplier or not frappe.db.exists("Supplier", supplier):
		frappe.throw("Không tìm thấy nhà cung cấp.")
	sup_name = frappe.db.get_value("Supplier", supplier, "supplier_name") or supplier
	pos = frappe.get_all(
		"Purchase Order",
		filters={"supplier": supplier, "docstatus": ["<", 2]},
		fields=["name", "transaction_date", "schedule_date", "status", "per_received", "base_grand_total", "docstatus"],
		order_by="transaction_date desc",
		limit_page_length=30,
	)
	prs = frappe.get_all(
		"Purchase Receipt",
		filters={"supplier": supplier, "docstatus": ["<", 2]},
		fields=["name", "posting_date", "status", "total_qty", "base_grand_total", "docstatus"],
		order_by="posting_date desc",
		limit_page_length=30,
	)
	pis = frappe.get_all(
		"Purchase Invoice",
		filters={"supplier": supplier, "docstatus": ["<", 2]},
		fields=["name", "posting_date", "due_date", "status", "base_grand_total", "outstanding_amount", "docstatus"],
		order_by="posting_date desc",
		limit_page_length=30,
	)
	pes = frappe.get_all(
		"Payment Entry",
		filters={"party_type": "Supplier", "party": supplier, "docstatus": 1},
		fields=["name", "posting_date", "mode_of_payment", "paid_amount", "reference_no"],
		order_by="posting_date desc",
		limit_page_length=30,
	)
	return {
		"supplier": supplier,
		"supplier_name": sup_name,
		"purchase_orders": pos,
		"purchase_receipts": prs,
		"purchase_invoices": pis,
		"payment_entries": pes,
	}


@frappe.whitelist()
def save_supplier_profile(
	supplier_name,
	name=None,
	supplier_group=None,
	contact_person=None,
	phone=None,
	email=None,
	address=None,
	product_categories=None,
	cooperation_status="Đang hợp tác",
	rating=None,
):
	"""Tạo mới hoặc cập nhật thông tin Nhà cung cấp chuẩn ERPNext."""
	_require_manager_access()
	sname = (supplier_name or "").strip()
	if not sname:
		frappe.throw("Vui lòng nhập tên nhà cung cấp.")

	if name and frappe.db.exists("Supplier", name):
		doc = frappe.get_doc("Supplier", name)
		doc.supplier_name = sname
	else:
		doc = frappe.get_doc(
			{
				"doctype": "Supplier",
				"supplier_name": sname,
				"supplier_group": supplier_group
				or frappe.db.get_value("Supplier Group", {"is_group": 0}, "name")
				or "Local",
				"supplier_type": "Company",
			}
		)

	if supplier_group and frappe.db.exists("Supplier Group", supplier_group):
		doc.supplier_group = supplier_group
	if phone is not None:
		doc.mobile_no = phone.strip()
		if frappe.db.has_column("Supplier", "omni_phone"):
			doc.omni_phone = phone.strip()
	if email is not None:
		doc.email_id = email.strip()
		if frappe.db.has_column("Supplier", "omni_order_email"):
			doc.omni_order_email = email.strip()
	if contact_person is not None and frappe.db.has_column("Supplier", "omni_contact_person"):
		doc.omni_contact_person = contact_person.strip()
	if address is not None and frappe.db.has_column("Supplier", "omni_address_text"):
		doc.omni_address_text = address.strip()
	if product_categories is not None and frappe.db.has_column("Supplier", "omni_product_categories"):
		doc.omni_product_categories = product_categories.strip()
	if cooperation_status:
		if frappe.db.has_column("Supplier", "omni_cooperation_status"):
			doc.omni_cooperation_status = cooperation_status
		doc.disabled = 1 if cooperation_status == "Ngừng hợp tác" else 0
	if rating not in (None, "") and frappe.db.has_column("Supplier", "omni_rating"):
		doc.omni_rating = min(5.0, max(1.0, flt(rating)))

	doc.flags.ignore_permissions = True
	if doc.is_new():
		doc.insert()
	else:
		doc.save()
	return {"name": doc.name, "supplier_name": doc.supplier_name, "cooperation_status": cooperation_status}


# ---------------------------------------------------------------------------
# 11. AI ĐỀ XUẤT NHẬP HÀNG (AI Replenishment)
# ---------------------------------------------------------------------------
@frappe.whitelist()
def get_ai_replenishment_module(store=None, supplier=None, priority="all", search="", include_all=0):
	_require_manager_access()
	from omni_retail.ai_replenishment import build_replenishment_recommendations

	return build_replenishment_recommendations(
		store=store or None,
		supplier=supplier or None,
		priority=priority or "all",
		search=search,
		include_all=include_all,
	)


@frappe.whitelist()
def create_po_from_replenishment(items_json, submit_po=0):
	_require_manager_access()
	from omni_retail.ai_replenishment import create_purchase_orders_from_ai

	return create_purchase_orders_from_ai(items_json, submit_po=submit_po)


# ---------------------------------------------------------------------------
# 12. BÁO CÁO & XUẤT EXCEL (.xlsx) / PDF (.pdf)
# ---------------------------------------------------------------------------
def _build_report_table(report_type, preset, from_date, to_date, store):
	report_type = (report_type or "summary").strip().lower()
	if report_type == "stores":
		dash = get_admin_dashboard(preset=preset, from_date=from_date, to_date=to_date, store=store)
		title = "Báo cáo Hiệu quả Chi nhánh MODAURA"
		headers = ["Chi nhánh", "POS tại quầy", "Online", "Tổng doanh thu", "Giá vốn", "Lợi nhuận gộp", "Biên LN (%)", "Số đơn"]
		rows = [
			[
				r["store_name"], round(r["pos_revenue"]), round(r["web_revenue"]),
				round(r["revenue"]), round(r["cogs"]), round(r["profit"]), r["margin"], r["orders"],
			]
			for r in dash["store_comparison"]
		]
		period = dash["period"]
	elif report_type == "products":
		rev = get_revenue_dashboard(preset=preset, from_date=from_date, to_date=to_date, store=store)
		title = "Báo cáo Top Sản phẩm & Biên lợi nhuận"
		headers = ["Mã SKU", "Tên sản phẩm", "Nhóm hàng", "SL bán", "Doanh thu thuần", "Giá vốn", "Lợi nhuận", "Biên LN (%)"]
		rows = [
			[
				r["item_code"], r["item_name"], r["item_group"], r["sold_qty"],
				round(r["revenue"]), round(r["cogs"]), round(r["profit"]), r["margin"],
			]
			for r in rev["product_analysis"][:100]
		]
		period = rev["period"]
	elif report_type == "inventory":
		inv = get_inventory_module(store=store)
		title = "Báo cáo Tồn kho theo Chi nhánh"
		headers = ["Mã SKU", "Tên sản phẩm", "Chi nhánh / Kho", "Số lượng tồn", "Đơn giá vốn", "Giá trị tồn", "Tình trạng"]
		rows = [
			[
				r["item_code"], r["item_name"], r["store_name"], r["actual_qty"],
				r["valuation_rate"], r["stock_value"],
				", ".join(a["label"] for a in r["alerts"]) or "Bình thường",
			]
			for r in inv["rows"]
		]
		start, end, _, _ = resolve_date_range(preset, from_date, to_date)
		period = {"from_date": str(start), "to_date": str(end)}
	elif report_type == "cod":
		deliv = get_delivery_cod_module(preset=preset, from_date=from_date, to_date=to_date, store=store)
		title = "Báo cáo Đối soát Phiếu nộp tiền COD"
		headers = ["Mã phiếu", "Nhân viên giao", "Ngày nộp", "Phải thu COD", "Thực nộp", "Chênh lệch", "Trạng thái"]
		rows = [
			[
				r["name"], r["shipper_name"], r["remittance_date"],
				r["expected_amount"], r["actual_amount"], r["difference_amount"], r["status"],
			]
			for r in deliv["remittances"]
		]
		start, end, _, _ = resolve_date_range(preset, from_date, to_date)
		period = {"from_date": str(start), "to_date": str(end)}
	elif report_type == "suppliers":
		sup = get_suppliers_module(preset=preset, from_date=from_date, to_date=to_date)
		title = "Báo cáo Hiệu quả & Công nợ Nhà cung cấp MODAURA"
		headers = ["Mã NCC", "Tên doanh nghiệp", "Nhóm hàng", "Trạng thái", "Số PO", "Số phiếu nhập", "Tổng giá trị mua", "Công nợ phải trả", "Đánh giá"]
		rows = [
			[
				r["name"], r["supplier_name"], r["product_categories"], r["cooperation_status"],
				r["po_count"], r["pr_count"], r["total_purchase_value"], r["payable_amount"],
				r["rating"] if r["rating"] is not None else "—",
			]
			for r in sup["suppliers"]
		]
		period = sup["period"]
	elif report_type == "promotions":
		from omni_retail.promotions import get_promotions_module

		start, end, _, _ = resolve_date_range(preset, from_date, to_date)
		scope = get_allowed_store_scope()
		selected_whs, _, _ = _resolve_scope_warehouses(scope, store=store)
		prom = get_promotions_module(start, end, warehouses=selected_whs)
		title = "Báo cáo Hiệu quả Khuyến mãi, Coupon & Voucher MODAURA"
		headers = ["Mã ưu đãi", "Tên chương trình", "Loại", "Kênh áp dụng", "Lượt dùng (POS)", "Lượt dùng (Online)", "Tổng tiền giảm", "Doanh thu phát sinh", "Trạng thái"]
		rows = [
			[
				c["coupon_code"], c["coupon_name"], c["promo_kind"], c["apply_channel"],
				c["pos_uses"], c["online_uses"], c["total_discount_value"], c["attributed_revenue"], c["status_label"],
			]
			for c in prom["coupons"]
		]
		period = {"from_date": str(start), "to_date": str(end)}
	elif report_type == "replenishment":
		rep = get_ai_replenishment_module(store=store)
		title = "Báo cáo Đề xuất Nhập hàng (AI Replenishment) MODAURA"
		headers = ["Mã SKU", "Tên sản phẩm", "Tồn hiện tại", "Đang về PO", "Nhu cầu dự báo", "Đề xuất nhập", "Nhà cung cấp", "Ưu tiên", "Độ tin cậy", "Thành tiền dự kiến"]
		rows = [
			[
				r["item_code"], r["item_name"], r["current_stock"], r["on_order"],
				r["forecast_demand"], r["suggested_qty"], r["supplier"], r["priority"],
				r["confidence"], r["estimated_amount"],
			]
			for r in rep["recommendations"]
		]
		start, end, _, _ = resolve_date_range(preset, from_date, to_date)
		period = {"from_date": str(start), "to_date": str(end)}
	elif report_type == "staff":
		dash = get_admin_dashboard(preset=preset, from_date=from_date, to_date=to_date, store=store)
		title = "Báo cáo Hiệu suất Bán hàng theo Nhân viên MODAURA"
		headers = ["Tài khoản", "Họ và tên", "Đơn POS", "Đơn Online", "Tổng đơn", "Doanh thu", "Giá trị TB/đơn"]
		rows = [
			[
				r["user"], r["full_name"], r["pos_orders"], r["online_orders"],
				r["total_orders"], r["revenue"], r["aov"],
			]
			for r in dash.get("staff_performance") or []
		]
		period = dash["period"]
	else:
		dash = get_admin_dashboard(preset=preset, from_date=from_date, to_date=to_date, store=store)
		k = dash["kpis"]
		title = "Báo cáo Tổng hợp Kinh doanh & Tài chính MODAURA"
		headers = ["Chỉ tiêu", "Giá trị", "Đơn vị"]
		rows = [
			["Doanh thu gộp", k["gross_revenue"], "VND"],
			["Giảm trừ / Hàng trả", k["sales_deductions"], "VND"],
			["Doanh thu thuần", k["net_revenue"], "VND"],
			["Giá vốn hàng bán (COGS)", k["cogs"], "VND"],
			["Chi phí vận hành (GL)", k["operating_expenses"], "VND"],
			["Tổng chi phí", k["total_cost"], "VND"],
			["Lợi nhuận gộp", k["gross_profit"], "VND"],
			["Lợi nhuận ròng", k["net_profit"], "VND"],
			["Tổng số đơn hàng", k["orders_count"], "Đơn"],
			["Giá trị tồn kho hiện tại", k["inventory_value"], "VND"],
		]
		period = dash["period"]

	return title, headers, rows, period


@frappe.whitelist()
def get_report_preview(report_type="summary", preset="last_30", from_date=None, to_date=None, store=None):
	_require_manager_access()
	title, headers, rows, period = _build_report_table(report_type, preset, from_date, to_date, store)
	return {"title": title, "headers": headers, "rows": rows, "period": period}


@frappe.whitelist()
def export_admin_report_xlsx(report_type="summary", preset="last_30", from_date=None, to_date=None, store=None):
	_require_manager_access()
	from frappe.utils.xlsxutils import make_xlsx

	title, headers, rows, period = _build_report_table(report_type, preset, from_date, to_date, store)
	sheet_data = [[title], [f"Từ {period['from_date']} đến {period['to_date']}"], [], headers] + rows
	xlsx_file = make_xlsx(sheet_data, "BaoCaoMODAURA")
	frappe.response["filename"] = f"modaura-{report_type}-{period['from_date']}-to-{period['to_date']}.xlsx"
	frappe.response["filecontent"] = xlsx_file.getvalue()
	frappe.response["type"] = "download"


@frappe.whitelist()
def export_admin_report_pdf(report_type="summary", preset="last_30", from_date=None, to_date=None, store=None):
	_require_manager_access()
	from frappe.utils.pdf import get_pdf

	title, headers, rows, period = _build_report_table(report_type, preset, from_date, to_date, store)
	th = "".join(f"<th>{frappe.utils.escape_html(str(h))}</th>" for h in headers)
	trs_list = []
	for row in rows:
		tds = []
		for c in row:
			is_num = isinstance(c, (int, float)) and not isinstance(c, bool)
			align = "right" if is_num else "left"
			val = f"{c:,.0f}" if is_num else frappe.utils.escape_html(str(c))
			tds.append(f"<td style='text-align:{align}'>{val}</td>")
		trs_list.append("<tr>" + "".join(tds) + "</tr>")
	trs = "".join(trs_list)
	html = f"""
	<!DOCTYPE html>
	<html><head><meta charset="utf-8"><style>
		body {{ font-family: DejaVu Sans, Arial, sans-serif; color: #0F172A; font-size: 11px; }}
		h1 {{ font-size: 16px; color: #1E3A5F; margin-bottom: 4px; }}
		.sub {{ color: #475569; margin-bottom: 14px; }}
		table {{ width: 100%; border-collapse: collapse; }}
		th, td {{ border: 1px solid #CBD5E1; padding: 6px 8px; }}
		th {{ background: #1E3A5F; color: #FFFFFF; text-align: left; }}
		tr:nth-child(even) {{ background: #F8FAFC; }}
	</style></head><body>
		<h1>{frappe.utils.escape_html(title)}</h1>
		<div class="sub">Kỳ báo cáo: {period['from_date']} đến {period['to_date']} · MODAURA</div>
		<table><thead><tr>{th}</tr></thead><tbody>{trs}</tbody></table>
	</body></html>
	"""
	frappe.response["filename"] = f"modaura-{report_type}-{period['from_date']}-to-{period['to_date']}.pdf"
	frappe.response["filecontent"] = get_pdf(html)
	frappe.response["type"] = "download"
