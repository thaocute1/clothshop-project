"""Revenue, COGS, Price Comparison, Inventory & POS Performance Analytics (ERPNext real data)."""

import csv
import io
from datetime import date

import frappe
from frappe.utils import add_days, cint, flt, getdate, nowdate

from omni_retail.constants import (
	CANCELLED,
	DELIVERY_HOME,
	DONE,
	FAILED,
	PAY_COD,
	PAY_TRANSFER,
	PENDING,
	PROCESSING,
	READY_PICKUP,
	READY_SHIP,
	RETURNED,
	ROLE_STORE_MANAGER,
	SHIPPING,
)


def _require_dashboard_access():
	allowed_roles = {"System Manager", ROLE_STORE_MANAGER}
	if frappe.session.user != "Administrator" and not allowed_roles.intersection(frappe.get_roles()):
		frappe.throw("Bạn không có quyền xem Bảng điều hành doanh thu.", frappe.PermissionError)


def get_allowed_store_scope():
	"""Trả về phạm vi điểm bán lẻ/kho user được phép xem theo phân quyền.

	- Administrator / System Manager: toàn hệ thống.
	- Quản lý điểm bán lẻ: nếu có User Permission cho Retail Store / Warehouse / POS Profile
	  thì khóa chặt trong phạm vi được phân quyền; nếu không cấu hình User Permission thì xem toàn hệ thống.
	"""
	user = frappe.session.user
	roles = set(frappe.get_roles(user))
	is_admin = user == "Administrator" or "System Manager" in roles

	all_stores = frappe.get_all(
		"Retail Store",
		fields=["name", "store_name", "warehouse", "is_active"],
		order_by="store_name asc",
	)
	central_wh = frappe.db.get_single_value("Omni Retail Settings", "central_warehouse") or ""

	if is_admin:
		return {
			"is_admin": True,
			"is_restricted": False,
			"allowed_stores": all_stores,
			"allowed_warehouses": None,  # None = không giới hạn
			"central_warehouse": central_wh,
		}

	perms = frappe.get_all(
		"User Permission",
		filters={"user": user, "allow": ["in", ["Retail Store", "Warehouse", "POS Profile"]]},
		fields=["allow", "for_value"],
	)
	if not perms:
		return {
			"is_admin": False,
			"is_restricted": False,
			"allowed_stores": all_stores,
			"allowed_warehouses": None,
			"central_warehouse": central_wh,
		}

	allowed_store_names = set()
	allowed_whs = set()
	pos_profile_names = set()
	for p in perms:
		if p.allow == "Retail Store":
			allowed_store_names.add(p.for_value)
		elif p.allow == "Warehouse":
			allowed_whs.add(p.for_value)
		elif p.allow == "POS Profile":
			pos_profile_names.add(p.for_value)

	if pos_profile_names:
		for wh in frappe.get_all(
			"POS Profile", filters={"name": ["in", list(pos_profile_names)]}, pluck="warehouse"
		):
			if wh:
				allowed_whs.add(wh)

	filtered_stores = []
	for st in all_stores:
		if st.name in allowed_store_names or (st.warehouse and st.warehouse in allowed_whs):
			filtered_stores.append(st)
			if st.warehouse:
				allowed_whs.add(st.warehouse)

	return {
		"is_admin": False,
		"is_restricted": True,
		"allowed_stores": filtered_stores,
		"allowed_warehouses": sorted(allowed_whs),
		"central_warehouse": central_wh if central_wh in allowed_whs else "",
	}


def resolve_date_range(preset="last_30", from_date=None, to_date=None):
	"""Chuẩn hóa khoảng ngày hiện tại và kỳ so sánh liền trước."""
	today = getdate(nowdate())
	preset = (preset or "last_30").strip().lower()

	if preset == "custom" and from_date and to_date:
		start = getdate(from_date)
		end = getdate(to_date)
		if start > end:
			start, end = end, start
	elif preset == "today":
		start = end = today
	elif preset == "last_7":
		start = add_days(today, -6)
		end = today
	elif preset == "week":
		start = add_days(today, -today.weekday())
		end = today
	elif preset == "month":
		start = date(today.year, today.month, 1)
		end = today
	elif preset == "quarter":
		q_month = ((today.month - 1) // 3) * 3 + 1
		start = date(today.year, q_month, 1)
		end = today
	elif preset == "year":
		start = date(today.year, 1, 1)
		end = today
	else:
		# Mặc định 30 ngày gần nhất
		start = add_days(today, -29)
		end = today

	span_days = max(1, (end - start).days + 1)
	prev_end = add_days(start, -1)
	prev_start = add_days(prev_end, -(span_days - 1))
	return start, end, prev_start, prev_end


def _store_warehouse_maps(scope):
	"""Ánh xạ warehouse -> (store_id, store_label)."""
	wh_to_store = {}
	store_to_wh = {}
	for st in scope["allowed_stores"]:
		if st.warehouse:
			wh_to_store[st.warehouse] = (st.name, st.store_name or st.name)
			store_to_wh[st.name] = st.warehouse
	if scope["central_warehouse"]:
		wh_to_store.setdefault(scope["central_warehouse"], ("__central__", "Kho trung tâm (Online)"))
		store_to_wh["__central__"] = scope["central_warehouse"]
	return wh_to_store, store_to_wh


def _build_valuation_maps():
	"""Tải giá vốn bình quân từ Bin (theo kho & toàn hệ thống) và Item.valuation_rate.

	TUYỆT ĐỐI không dùng giá nhập gần nhất làm giá vốn tính lợi nhuận.
	"""
	bin_rows = frappe.db.sql(
		"""
		SELECT item_code, warehouse, actual_qty, valuation_rate, stock_value
		FROM `tabBin`
		WHERE valuation_rate > 0 OR stock_value > 0
		""",
		as_dict=True,
	)
	by_wh = {}
	agg_val = {}
	agg_qty = {}
	for r in bin_rows:
		if flt(r.valuation_rate) > 0:
			by_wh[(r.item_code, r.warehouse)] = flt(r.valuation_rate)
		if flt(r.actual_qty) > 0 and flt(r.stock_value) > 0:
			agg_val[r.item_code] = agg_val.get(r.item_code, 0.0) + flt(r.stock_value)
			agg_qty[r.item_code] = agg_qty.get(r.item_code, 0.0) + flt(r.actual_qty)

	avg_by_item = {}
	for code, qty in agg_qty.items():
		if qty > 0:
			avg_by_item[code] = agg_val[code] / qty

	# Fallback Item.valuation_rate nếu Bin chưa có
	item_vals = frappe.get_all(
		"Item",
		filters={"valuation_rate": [">", 0]},
		fields=["name", "valuation_rate"],
	)
	for iv in item_vals:
		avg_by_item.setdefault(iv.name, flt(iv.valuation_rate))

	return by_wh, avg_by_item


def _build_sle_cogs_map(dn_names, si_names, pi_names):
	"""Lấy giá vốn thực tế xuất kho từ Stock Ledger Entry (không dùng giá nhập gần nhất)."""
	vouchers = list({x for x in (dn_names + si_names + pi_names) if x})
	if not vouchers:
		return {}
	rows = frappe.db.sql(
		"""
		SELECT voucher_type, voucher_no, item_code, warehouse,
			SUM(actual_qty) AS sle_qty,
			SUM(stock_value_difference) AS val_diff
		FROM `tabStock Ledger Entry`
		WHERE is_cancelled = 0 AND voucher_no IN %(vouchers)s
		GROUP BY voucher_type, voucher_no, item_code, warehouse
		""",
		{"vouchers": tuple(vouchers)},
		as_dict=True,
	)
	out = {}
	for r in rows:
		# Xuất kho có actual_qty < 0 và stock_value_difference < 0 -> COGS dương = -val_diff
		# Trả hàng nhập kho có actual_qty > 0 và stock_value_difference > 0 -> COGS âm = -val_diff
		key = (r.voucher_type, r.voucher_no, r.item_code)
		out[key] = out.get(key, 0.0) + (-flt(r.val_diff))
	return out


def _fetch_sales_lines(from_date, to_date, warehouses=None, item_group=None, item_code=None, payment_method=None, channel="all"):
	"""Lấy toàn bộ dòng bán hàng thực từ POS Invoice & Sales Invoice (tránh tính trùng consolidated)."""
	params = {"from_date": from_date, "to_date": to_date}
	ch = (channel or "all").strip().lower()

	wh_clause_pi = ""
	wh_clause_si = ""
	if warehouses is not None:
		if not warehouses:
			return [], {}
		params["warehouses"] = tuple(warehouses)
		wh_clause_pi = " AND COALESCE(NULLIF(pii.warehouse, ''), pi.set_warehouse) IN %(warehouses)s"
		wh_clause_si = " AND COALESCE(NULLIF(sii.warehouse, ''), si.set_warehouse) IN %(warehouses)s"

	ig_clause = ""
	if item_group:
		params["item_group"] = item_group
		ig_clause = " AND item.item_group = %(item_group)s"

	ic_clause = ""
	if item_code:
		params["item_code"] = item_code
		ic_clause = " AND line_item_code = %(item_code)s"

	pm_clause_pi = ""
	pm_clause_si = ""
	if payment_method:
		params["payment_method"] = payment_method
		pm_clause_pi = """
			AND EXISTS (
				SELECT 1 FROM `tabSales Invoice Payment` sip
				WHERE sip.parent = pi.name AND sip.parenttype = 'POS Invoice'
					AND sip.mode_of_payment = %(payment_method)s AND sip.amount != 0
			)
		"""
		pm_clause_si = """
			AND (
				EXISTS (
					SELECT 1 FROM `tabSales Order` so_pm
					WHERE so_pm.omni_sales_invoice = COALESCE(NULLIF(si.return_against, ''), si.name)
						AND so_pm.omni_payment_method = %(payment_method)s
				)
				OR EXISTS (
					SELECT 1 FROM `tabPayment Entry Reference` per
					INNER JOIN `tabPayment Entry` pe ON pe.name = per.parent
					WHERE per.reference_doctype = 'Sales Invoice' AND per.reference_name = si.name
						AND pe.docstatus = 1 AND pe.mode_of_payment = %(payment_method)s
				)
			)
		"""

	# 1. POS Invoice lines (chỉ docstatus = 1)
	pos_sql = f"""
		SELECT
			'POS' AS channel,
			'POS Invoice' AS voucher_type,
			pi.name AS invoice_name,
			pi.posting_date,
			pi.is_return,
			pi.pos_profile,
			COALESCE(NULLIF(pii.warehouse, ''), pi.set_warehouse, '') AS warehouse,
			pii.item_code AS item_code,
			COALESCE(item.item_name, pii.item_name) AS item_name,
			COALESCE(item.item_group, pii.item_group, 'Chưa phân loại') AS item_group,
			pii.stock_qty,
			pii.base_net_amount AS net_amount,
			pii.incoming_rate,
			'' AS delivery_note,
			pi.base_net_total AS inv_net_total,
			COALESCE(pi.base_discount_amount, pi.discount_amount, 0) AS inv_discount,
			pi.grand_total AS inv_grand_total,
			(COALESCE(pi.paid_amount, 0) - COALESCE(pi.change_amount, 0)) AS inv_collected,
			0 AS inv_outstanding
		FROM `tabPOS Invoice` pi
		INNER JOIN `tabPOS Invoice Item` pii ON pii.parent = pi.name
		LEFT JOIN `tabItem` item ON item.name = pii.item_code
		WHERE pi.docstatus = 1
			AND pi.posting_date BETWEEN %(from_date)s AND %(to_date)s
			{wh_clause_pi}
			{ig_clause}
			{pm_clause_pi}
			{"AND pii.item_code = %(item_code)s" if item_code else ""}
	"""

	# 2. Sales Invoice lines (loại bỏ is_consolidated=1 & is_pos=1 để không tính trùng POS Invoice)
	si_sql = f"""
		SELECT
			'Web' AS channel,
			'Sales Invoice' AS voucher_type,
			si.name AS invoice_name,
			si.posting_date,
			si.is_return,
			'' AS pos_profile,
			COALESCE(NULLIF(sii.warehouse, ''), si.set_warehouse, '') AS warehouse,
			sii.item_code AS item_code,
			COALESCE(item.item_name, sii.item_name) AS item_name,
			COALESCE(item.item_group, sii.item_group, 'Chưa phân loại') AS item_group,
			sii.stock_qty,
			sii.base_net_amount AS net_amount,
			sii.incoming_rate,
			COALESCE(sii.delivery_note, '') AS delivery_note,
			si.base_net_total AS inv_net_total,
			COALESCE(si.base_discount_amount, si.discount_amount, 0) AS inv_discount,
			si.grand_total AS inv_grand_total,
			(COALESCE(si.grand_total, 0) - COALESCE(si.outstanding_amount, 0)) AS inv_collected,
			COALESCE(si.outstanding_amount, 0) AS inv_outstanding
		FROM `tabSales Invoice` si
		INNER JOIN `tabSales Invoice Item` sii ON sii.parent = si.name
		LEFT JOIN `tabItem` item ON item.name = sii.item_code
		WHERE si.docstatus = 1
			AND COALESCE(si.is_consolidated, 0) = 0
			AND COALESCE(si.is_pos, 0) = 0
			AND si.posting_date BETWEEN %(from_date)s AND %(to_date)s
			{wh_clause_si}
			{ig_clause}
			{pm_clause_si}
			{"AND sii.item_code = %(item_code)s" if item_code else ""}
	"""

	lines = []
	if ch in ("all", "pos"):
		lines.extend(frappe.db.sql(pos_sql, params, as_dict=True))
	if ch in ("all", "online"):
		lines.extend(frappe.db.sql(si_sql, params, as_dict=True))

	# Gán giá vốn (COGS): ưu tiên SLE thực tế -> incoming_rate -> Bin.valuation_rate (bình quân)
	by_wh_val, avg_item_val = _build_valuation_maps()
	dn_names = [l.delivery_note for l in lines if l.delivery_note]
	si_names = [l.invoice_name for l in lines if l.voucher_type == "Sales Invoice"]
	pi_names = [l.invoice_name for l in lines if l.voucher_type == "POS Invoice"]
	sle_cogs = _build_sle_cogs_map(dn_names, si_names, pi_names)

	# Đếm số dòng trùng (voucher, item_code) để tránh nhân đôi SLE nếu 1 hóa đơn có 2 dòng cùng SKU
	sle_used = set()
	inv_meta = {}
	for l in lines:
		qty = flt(l.stock_qty)
		cogs = None
		cogs_source = "valuation"
		if l.delivery_note and ("Delivery Note", l.delivery_note, l.item_code) in sle_cogs:
			k = ("Delivery Note", l.delivery_note, l.item_code)
			if k not in sle_used:
				cogs = sle_cogs[k]
				sle_used.add(k)
				cogs_source = "sle"
		elif (l.voucher_type, l.invoice_name, l.item_code) in sle_cogs:
			k = (l.voucher_type, l.invoice_name, l.item_code)
			if k not in sle_used:
				cogs = sle_cogs[k]
				sle_used.add(k)
				cogs_source = "sle"

		if cogs is None:
			unit_cost = (
				flt(l.incoming_rate)
				if flt(l.incoming_rate) > 0
				else by_wh_val.get((l.item_code, l.warehouse)) or avg_item_val.get(l.item_code, 0.0)
			)
			cogs = qty * unit_cost
			cogs_source = "incoming_rate" if flt(l.incoming_rate) > 0 else "bin_valuation"

		l["cogs"] = flt(cogs)
		l["cogs_source"] = cogs_source
		l["profit"] = flt(l.net_amount) - flt(cogs)

		inv_key = (l.voucher_type, l.invoice_name)
		if inv_key not in inv_meta:
			inv_meta[inv_key] = {
				"voucher_type": l.voucher_type,
				"invoice_name": l.invoice_name,
				"channel": l.channel,
				"is_return": cint(l.is_return),
				"posting_date": l.posting_date,
				"inv_net_total": flt(l.inv_net_total),
				"inv_discount": flt(l.get("inv_discount")),
				"inv_grand_total": flt(l.inv_grand_total),
				"inv_collected": flt(l.inv_collected),
				"inv_outstanding": flt(l.inv_outstanding),
				"filtered_net_sum": 0.0,
			}
		inv_meta[inv_key]["filtered_net_sum"] += flt(l.net_amount)

	return lines, inv_meta


def _compute_period_metrics(lines, inv_meta, from_date, to_date, warehouses=None, channel="all"):
	"""Tính các chỉ số KPI tài chính tách bạch Doanh thu, Giảm giá, Trả hàng, Thực thu, Công nợ, Giá vốn, Lợi nhuận."""
	ch = (channel or "all").strip().lower()
	gross_revenue = 0.0
	return_revenue = 0.0
	net_revenue = 0.0
	cogs_total = 0.0

	for l in lines:
		amt = flt(l.net_amount)
		net_revenue += amt
		cogs_total += flt(l.cogs)
		if cint(l.is_return) or amt < 0:
			return_revenue += abs(amt)
		else:
			gross_revenue += amt

	gross_profit = net_revenue - cogs_total
	profit_margin = round((gross_profit / net_revenue * 100.0), 2) if net_revenue > 0 else 0.0

	order_count = 0
	return_count = 0
	collected_cash = 0.0
	receivable_amount = 0.0
	discount_total = 0.0

	for meta in inv_meta.values():
		ratio = 1.0
		if abs(meta["inv_net_total"]) > 0.01:
			ratio = min(1.0, abs(meta["filtered_net_sum"] / meta["inv_net_total"]))
		collected_cash += meta["inv_collected"] * ratio
		if meta["inv_outstanding"] > 0:
			receivable_amount += meta["inv_outstanding"] * ratio

		if meta["is_return"]:
			return_count += 1
		else:
			order_count += 1
			discount_total += max(0.0, flt(meta.get("inv_discount"))) * ratio

	# Đếm thêm đơn online bị hủy & tính Doanh thu đặt hàng hợp lệ trong kỳ
	cancel_params = {"from_date": from_date, "to_date": to_date, "cancelled": CANCELLED}
	cancelled_orders_count, cancelled_orders_value = 0, 0.0
	ordered_revenue = 0.0
	if warehouses is None or warehouses:
		wh_so_clause = ""
		wh_pi_clause = ""
		if warehouses is not None:
			cancel_params["warehouses"] = tuple(warehouses)
			wh_so_clause = " AND COALESCE(NULLIF(so.set_warehouse, ''), '') IN %(warehouses)s"
			wh_pi_clause = " AND COALESCE(NULLIF(pi.set_warehouse, ''), '') IN %(warehouses)s"
		if ch in ("all", "online"):
			crow = frappe.db.sql(
				f"""
				SELECT COUNT(*) AS cnt, COALESCE(SUM(COALESCE(NULLIF(so.rounded_total, 0), so.grand_total)), 0) AS val
				FROM `tabSales Order` so
				WHERE so.docstatus = 1 AND so.omni_is_online = 1
					AND so.omni_status = %(cancelled)s
					AND so.transaction_date BETWEEN %(from_date)s AND %(to_date)s
					{wh_so_clause}
				""",
				cancel_params,
				as_dict=True,
			)
			cancelled_orders_count = cint(crow[0].cnt) if crow else 0
			cancelled_orders_value = flt(crow[0].val) if crow else 0.0
			orow = frappe.db.sql(
				f"""
				SELECT COALESCE(SUM(COALESCE(NULLIF(so.rounded_total, 0), so.grand_total)), 0) AS val
				FROM `tabSales Order` so
				WHERE so.docstatus = 1 AND so.omni_is_online = 1
					AND so.omni_status NOT IN ('Đã hủy', 'Đã trả hàng')
					AND so.transaction_date BETWEEN %(from_date)s AND %(to_date)s
					{wh_so_clause}
				""",
				cancel_params,
				as_dict=True,
			)
			ordered_revenue += flt(orow[0].val) if orow else 0.0
		if ch in ("all", "pos"):
			prow = frappe.db.sql(
				f"""
				SELECT COALESCE(SUM(COALESCE(NULLIF(pi.rounded_total, 0), pi.grand_total)), 0) AS val
				FROM `tabPOS Invoice` pi
				WHERE pi.docstatus = 1 AND COALESCE(pi.is_return, 0) = 0
					AND pi.posting_date BETWEEN %(from_date)s AND %(to_date)s
					{wh_pi_clause}
				""",
				cancel_params,
				as_dict=True,
			)
			ordered_revenue += flt(prow[0].val) if prow else 0.0

	aov = round(net_revenue / order_count) if order_count > 0 else 0.0

	return {
		"gross_before_discount": round(gross_revenue + discount_total),
		"discount_total": round(discount_total),
		"return_value": round(return_revenue),
		"total_deductions": round(discount_total + return_revenue),
		"gross_revenue": round(gross_revenue),
		"sales_deductions": round(return_revenue),
		"net_revenue": round(net_revenue),
		"ordered_revenue": round(ordered_revenue),
		"collected_revenue": round(collected_cash),
		"receivable_amount": round(receivable_amount),
		"cogs": round(cogs_total),
		"gross_profit": round(gross_profit),
		"profit_margin": profit_margin,
		"total_orders": order_count,
		"aov": aov,
		"return_count": return_count,
		"cancelled_count": cancelled_orders_count,
		"cancelled_value": round(cancelled_orders_value),
		"cancel_return_count": return_count + cancelled_orders_count,
		"cancel_return_value": round(return_revenue + cancelled_orders_value),
	}


def _build_trend_series(lines, start, end, scope, wh_to_store):
	"""Chuỗi thời gian đồng bộ: Xu hướng (DT/COGS/LN), Theo kênh (POS/Online), và Theo cửa hàng.

	Luôn giữ đầy đủ mọi ngày/tháng kể cả ngày không phát sinh doanh thu (= 0).
	"""
	span_days = (end - start).days + 1
	by_month = span_days > 45

	buckets = []
	if by_month:
		y, m = start.year, start.month
		while (y, m) <= (end.year, end.month):
			buckets.append(f"{y:04d}-{m:02d}")
			m += 1
			if m > 12:
				m = 1
				y += 1
	else:
		for i in range(span_days):
			buckets.append(str(add_days(start, i)))

	n = len(buckets)
	idx = {k: i for i, k in enumerate(buckets)}
	rev = [0.0] * n
	cogs = [0.0] * n
	profit = [0.0] * n
	pos_rev = [0.0] * n
	web_rev = [0.0] * n

	store_order = [(st.name, st.store_name or st.name) for st in scope["allowed_stores"]]
	if scope["central_warehouse"]:
		store_order.append(("__central__", "Kho trung tâm (Online)"))
	store_series = {sid: [0.0] * n for sid, _ in store_order}
	store_labels = {sid: label for sid, label in store_order}
	unassigned_series = [0.0] * n
	has_unassigned = False

	for l in lines:
		d = getdate(l.posting_date)
		key = f"{d.year:04d}-{d.month:02d}" if by_month else str(d)
		pos = idx.get(key)
		if pos is None:
			continue
		amt = flt(l.net_amount)
		rev[pos] += amt
		cogs[pos] += flt(l.cogs)
		profit[pos] += flt(l.profit)
		if l.channel == "POS":
			pos_rev[pos] += amt
		else:
			web_rev[pos] += amt

		sid, _ = wh_to_store.get(l.warehouse, ("__unassigned__", "Chưa gán cửa hàng"))
		if sid in store_series:
			store_series[sid][pos] += amt
		else:
			unassigned_series[pos] += amt
			has_unassigned = True

	by_store_datasets = [
		{"name": store_labels[sid], "values": [round(v) for v in store_series[sid]]}
		for sid, _ in store_order
	]
	if has_unassigned:
		by_store_datasets.append({"name": "Chưa gán cửa hàng", "values": [round(v) for v in unassigned_series]})

	return {
		"granularity": "month" if by_month else "day",
		"labels": buckets,
		"revenue": [round(v) for v in rev],
		"cogs": [round(v) for v in cogs],
		"profit": [round(v) for v in profit],
		"pos": [round(v) for v in pos_rev],
		"web": [round(v) for v in web_rev],
		"by_store": by_store_datasets,
	}


def _build_product_analysis(lines, wh_to_store, sort_by="revenue"):
	"""Bảng phân tích doanh thu, giá vốn, lợi nhuận, biên LN và điểm bán phát sinh theo từng SKU."""
	by_item = {}
	for l in lines:
		code = l.item_code
		entry = by_item.setdefault(
			code,
			{
				"item_code": code,
				"item_name": l.item_name or code,
				"item_group": l.item_group or "Chưa phân loại",
				"sold_qty": 0.0,
				"revenue": 0.0,
				"cogs": 0.0,
				"profit": 0.0,
				"stores": set(),
			},
		)
		entry["sold_qty"] += flt(l.stock_qty)
		entry["revenue"] += flt(l.net_amount)
		entry["cogs"] += flt(l.cogs)
		entry["profit"] += flt(l.profit)
		_, store_label = wh_to_store.get(l.warehouse, ("__other__", l.warehouse or "Khác"))
		entry["stores"].add(store_label)

	rows = []
	for e in by_item.values():
		margin = round((e["profit"] / e["revenue"] * 100.0), 2) if e["revenue"] > 0 else 0.0
		rows.append(
			{
				"item_code": e["item_code"],
				"item_name": e["item_name"],
				"item_group": e["item_group"],
				"sold_qty": round(e["sold_qty"], 2),
				"revenue": round(e["revenue"]),
				"cogs": round(e["cogs"]),
				"profit": round(e["profit"]),
				"margin": margin,
				"pos_sources": ", ".join(sorted(e["stores"])),
			}
		)

	sort_key_map = {
		"revenue": lambda r: (r["revenue"], r["profit"]),
		"profit": lambda r: (r["profit"], r["revenue"]),
		"sold_qty": lambda r: (r["sold_qty"], r["revenue"]),
		"margin": lambda r: (r["margin"], r["profit"]),
	}
	rows.sort(key=sort_key_map.get(sort_by, sort_key_map["revenue"]), reverse=True)
	return rows


def _build_price_comparison(product_rows, item_group=None, item_code=None):
	"""So sánh giá nhập gần nhất, giá vốn bình quân (Bin), giá vốn thực tế bán và giá bán."""
	by_wh_val, avg_item_val = _build_valuation_maps()

	# Giá nhập gần nhất từ Purchase Receipt Item đã submit (hiển thị so sánh, KHÔNG dùng làm COGS)
	pr_rows = frappe.db.sql(
		"""
		SELECT pri.item_code, pri.base_rate, pr.posting_date, pr.creation
		FROM `tabPurchase Receipt Item` pri
		INNER JOIN `tabPurchase Receipt` pr ON pr.name = pri.parent
		WHERE pr.docstatus = 1 AND pri.base_rate > 0
		ORDER BY pr.posting_date DESC, pr.creation DESC
		""",
		as_dict=True,
	)
	last_purchase_map = {}
	for r in pr_rows:
		last_purchase_map.setdefault(r.item_code, flt(r.base_rate))

	# Fallback từ Item.last_purchase_rate
	for it in frappe.get_all(
		"Item", filters={"last_purchase_rate": [">", 0]}, fields=["name", "last_purchase_rate"]
	):
		last_purchase_map.setdefault(it.name, flt(it.last_purchase_rate))

	# Giá bán niêm yết từ Item Price (selling=1)
	price_list = (
		frappe.db.get_single_value("Webshop Settings", "price_list")
		or frappe.db.get_value("Price List", {"selling": 1, "enabled": 1}, "name")
		or "Standard Selling"
	)
	ip_rows = frappe.get_all(
		"Item Price",
		filters={"price_list": price_list, "selling": 1},
		fields=["item_code", "price_list_rate"],
		order_by="modified desc",
		limit_page_length=2000,
	)
	selling_price_map = {}
	for ip in ip_rows:
		selling_price_map.setdefault(ip.item_code, flt(ip.price_list_rate))

	sold_map = {r["item_code"]: r for r in product_rows}

	# Gom tất cả SKU đã bán trong kỳ; nếu lọc theo item_group/item_code và ít dòng bán, bổ sung thêm SKU đang kinh doanh
	target_codes = list(sold_map.keys())
	if not target_codes:
		item_filters = {"disabled": 0, "has_variants": 0, "is_sales_item": 1}
		if item_group:
			item_filters["item_group"] = item_group
		if item_code:
			item_filters["name"] = item_code
		target_codes = frappe.get_all("Item", filters=item_filters, pluck="name", limit_page_length=40)

	item_info = {}
	if target_codes:
		for it in frappe.get_all(
			"Item",
			filters={"name": ["in", target_codes]},
			fields=["name", "item_name", "item_group", "standard_rate"],
		):
			item_info[it.name] = it

	out = []
	for code in target_codes:
		sold = sold_map.get(code)
		info = item_info.get(code) or frappe._dict(item_name=code, item_group="Chưa phân loại", standard_rate=0)
		avg_val_rate = round(avg_item_val.get(code, 0.0))
		last_purchase = round(last_purchase_map.get(code, 0.0))
		list_price = round(selling_price_map.get(code) or flt(info.standard_rate))

		if sold and sold["sold_qty"] > 0:
			actual_cogs_unit = round(sold["cogs"] / sold["sold_qty"])
			avg_sell_unit = round(sold["revenue"] / sold["sold_qty"])
			unit_profit = avg_sell_unit - actual_cogs_unit
			unit_margin = round((unit_profit / avg_sell_unit * 100.0), 2) if avg_sell_unit > 0 else 0.0
			sold_qty = sold["sold_qty"]
			total_profit = sold["profit"]
		else:
			actual_cogs_unit = avg_val_rate
			avg_sell_unit = list_price
			unit_profit = list_price - avg_val_rate if list_price > 0 else 0
			unit_margin = round((unit_profit / list_price * 100.0), 2) if list_price > 0 else 0.0
			sold_qty = 0
			total_profit = 0

		out.append(
			{
				"item_code": code,
				"item_name": (sold["item_name"] if sold else info.item_name) or code,
				"item_group": (sold["item_group"] if sold else info.item_group) or "Chưa phân loại",
				"last_purchase_rate": last_purchase,
				"avg_valuation_rate": avg_val_rate,
				"actual_cogs_unit": actual_cogs_unit,
				"list_selling_price": list_price,
				"avg_selling_rate": avg_sell_unit,
				"unit_profit": unit_profit,
				"unit_margin": unit_margin,
				"sold_qty": sold_qty,
				"total_profit": total_profit,
			}
		)

	out.sort(key=lambda r: (r["total_profit"], r["unit_profit"]), reverse=True)
	return out


def _build_store_comparison(curr_lines, prev_lines, scope, wh_to_store):
	"""So sánh hiệu quả kinh doanh giữa các điểm bán lẻ (tách POS vs Online, không gộp nhầm đơn chưa gán)."""
	def agg(lines):
		by_store = {}
		for l in lines:
			st_id, st_label = wh_to_store.get(l.warehouse, ("__unassigned__", "Chưa gán cửa hàng"))
			bucket = by_store.setdefault(
				st_id,
				{
					"store_id": st_id,
					"store_name": st_label,
					"pos_revenue": 0.0,
					"web_revenue": 0.0,
					"revenue": 0.0,
					"cogs": 0.0,
					"profit": 0.0,
					"orders": set(),
				},
			)
			amt = flt(l.net_amount)
			bucket["revenue"] += amt
			if l.channel == "POS":
				bucket["pos_revenue"] += amt
			else:
				bucket["web_revenue"] += amt
			bucket["cogs"] += flt(l.cogs)
			bucket["profit"] += flt(l.profit)
			if not cint(l.is_return):
				bucket["orders"].add((l.voucher_type, l.invoice_name))
		return by_store

	curr_map = agg(curr_lines)
	prev_map = agg(prev_lines)

	all_store_ids = []
	for st in scope["allowed_stores"]:
		all_store_ids.append((st.name, st.store_name or st.name))
	if scope["central_warehouse"]:
		all_store_ids.append(("__central__", "Kho trung tâm (Online)"))
	seen = {sid for sid, _ in all_store_ids}
	for sid, b in curr_map.items():
		if sid not in seen:
			all_store_ids.append((sid, b["store_name"]))
			seen.add(sid)

	rows = []
	for sid, sname in all_store_ids:
		c = curr_map.get(sid) or {"pos_revenue": 0.0, "web_revenue": 0.0, "revenue": 0.0, "cogs": 0.0, "profit": 0.0, "orders": set()}
		p = prev_map.get(sid) or {"revenue": 0.0}
		rev = round(c["revenue"])
		prev_rev = round(p["revenue"])
		profit = round(c["profit"])
		orders = len(c["orders"])
		aov = round(rev / orders) if orders > 0 else 0
		margin = round((profit / rev * 100.0), 2) if rev > 0 else 0.0
		if prev_rev > 0:
			growth_pct = round(((rev - prev_rev) / prev_rev) * 100.0, 1)
		else:
			growth_pct = None

		rows.append(
			{
				"store_id": sid,
				"store_name": sname,
				"pos_revenue": round(c["pos_revenue"]),
				"web_revenue": round(c["web_revenue"]),
				"revenue": rev,
				"prev_revenue": prev_rev,
				"growth_pct": growth_pct,
				"cogs": round(c["cogs"]),
				"profit": profit,
				"margin": margin,
				"orders": orders,
				"aov": aov,
			}
		)

	active_revs = [r["revenue"] for r in rows if r["revenue"] > 0]
	avg_rev = (sum(active_revs) / len(active_revs)) if active_revs else 0.0
	for r in rows:
		if r["revenue"] == 0:
			r["status_label"] = "Cần cải thiện"
			r["status_tone"] = "danger"
		elif r["revenue"] >= avg_rev and r["margin"] >= 20 and (r["growth_pct"] is None or r["growth_pct"] >= 0):
			r["status_label"] = "Hiệu quả tốt"
			r["status_tone"] = "success"
		elif (r["growth_pct"] is not None and r["growth_pct"] < -15) or r["margin"] < 15:
			r["status_label"] = "Cần cải thiện"
			r["status_tone"] = "warning"
		else:
			r["status_label"] = "Ổn định"
			r["status_tone"] = "info"

	rows.sort(key=lambda r: (r["store_id"] == "__unassigned__", -r["revenue"], -r["profit"]))
	return rows


def _build_order_analytics(from_date, to_date, warehouses=None):
	"""Phân tích trạng thái đơn Online (đồng bộ theo bộ lọc ngày & kho), tách đơn đang xử lý vs hoàn tất."""
	params = {"from_date": from_date, "to_date": to_date, "done": DONE, "failed": FAILED, "pending": PENDING}
	wh_clause = ""
	if warehouses is not None:
		if not warehouses:
			return {
				"total": 0, "in_progress": 0, "completed": 0, "cancelled_returned": 0,
				"first_delivery_rate": 0.0, "average_processing_minutes": None, "by_status": [],
			}
		params["warehouses"] = tuple(warehouses)
		wh_clause = " AND COALESCE(NULLIF(so.set_warehouse, ''), '') IN %(warehouses)s"

	rows = frappe.db.sql(
		f"""
		SELECT COALESCE(NULLIF(so.omni_status, ''), 'Chưa phân loại') AS status,
			COUNT(*) AS order_count,
			COALESCE(SUM(COALESCE(NULLIF(so.rounded_total, 0), so.grand_total)), 0) AS total_amount
		FROM `tabSales Order` so
		WHERE so.docstatus = 1 AND so.omni_is_online = 1
			AND so.transaction_date BETWEEN %(from_date)s AND %(to_date)s
			{wh_clause}
		GROUP BY COALESCE(NULLIF(so.omni_status, ''), 'Chưa phân loại')
		ORDER BY order_count DESC, status ASC
		""",
		params,
		as_dict=True,
	)

	total = sum(cint(r.order_count) for r in rows)
	in_progress_set = {PENDING, PROCESSING, READY_SHIP, READY_PICKUP, SHIPPING, FAILED}
	cancel_return_set = {CANCELLED, RETURNED}

	in_progress = 0
	completed = 0
	cancelled_returned = 0
	by_status = []
	for r in rows:
		cnt = cint(r.order_count)
		if r.status == DONE:
			completed += cnt
		elif r.status in cancel_return_set:
			cancelled_returned += cnt
		else:
			in_progress += cnt
		by_status.append(
			{
				"status": r.status,
				"count": cnt,
				"amount": round(flt(r.total_amount)),
				"pct": round((cnt / total * 100.0), 1) if total > 0 else 0.0,
			}
		)

	# Tỷ lệ giao thành công lần đầu trong kỳ
	del_row = frappe.db.sql(
		f"""
		SELECT COUNT(*) AS dispatched,
			COALESCE(SUM(
				CASE WHEN so.omni_status = %(done)s AND NOT EXISTS (
					SELECT 1 FROM `tabOrder Status Log` osl
					WHERE osl.sales_order = so.name AND osl.to_status = %(failed)s
				) THEN 1 ELSE 0 END
			), 0) AS first_ok
		FROM `tabSales Order` so
		WHERE so.docstatus = 1 AND so.omni_is_online = 1
			AND so.omni_status IN (%(done)s, %(failed)s)
			AND so.transaction_date BETWEEN %(from_date)s AND %(to_date)s
			{wh_clause}
		""",
		params,
		as_dict=True,
	)
	dispatched = flt(del_row[0].dispatched) if del_row else 0.0
	first_ok = flt(del_row[0].first_ok) if del_row else 0.0
	first_rate = round((first_ok / dispatched * 100.0), 1) if dispatched > 0 else 0.0

	# Thời gian xử lý trung bình từ timestamp thực tế (Order Status Log -> fallback creation/omni_delivered_at)
	proc_row = frappe.db.sql(
		f"""
		SELECT AVG(TIMESTAMPDIFF(MINUTE,
			COALESCE(started.start_time, so.creation),
			COALESCE(completed.end_time, so.omni_delivered_at)
		)) AS avg_mins
		FROM `tabSales Order` so
		LEFT JOIN (
			SELECT sales_order, MIN(log_time) AS start_time
			FROM `tabOrder Status Log`
			WHERE to_status = %(pending)s
			GROUP BY sales_order
		) started ON started.sales_order = so.name
		LEFT JOIN (
			SELECT sales_order, MIN(log_time) AS end_time
			FROM `tabOrder Status Log`
			WHERE to_status = %(done)s
			GROUP BY sales_order
		) completed ON completed.sales_order = so.name
		WHERE so.docstatus = 1 AND so.omni_is_online = 1
			AND so.omni_status = %(done)s
			AND so.transaction_date BETWEEN %(from_date)s AND %(to_date)s
			{wh_clause}
			AND COALESCE(completed.end_time, so.omni_delivered_at) >= COALESCE(started.start_time, so.creation)
		""",
		params,
		as_dict=True,
	)
	avg_mins = flt(proc_row[0].avg_mins) if (proc_row and proc_row[0].avg_mins is not None) else None

	return {
		"total": total,
		"in_progress": in_progress,
		"completed": completed,
		"cancelled_returned": cancelled_returned,
		"first_delivery_rate": first_rate,
		"average_processing_minutes": avg_mins,
		"by_status": by_status,
	}


def _build_cod_and_cashflow(from_date, to_date, warehouses=None):
	"""Đối soát dòng tiền & công nợ chuẩn kế toán — tách bạch Thực thu POS, PayOS, COD đã nộp, Chi BORIS và Công nợ phải thu."""
	params = {"from_date": from_date, "to_date": to_date, "done": DONE, "cod": PAY_COD, "transfer": PAY_TRANSFER}
	wh_pi = ""
	wh_so = ""
	wh_rr = ""
	if warehouses is not None:
		if not warehouses:
			return {
				"pos_cash_collected": 0, "pos_bank_collected": 0, "pos_collected": 0,
				"payos_online_collected": 0, "transfer_collected": 0,
				"cod_collected_by_shipper": 0, "cod_remitted_confirmed": 0,
				"cod_pending_verification": 0, "cod_held_by_shipper": 0,
				"boris_cash_refund_paid": 0, "boris_transfer_refund_paid": 0, "boris_refund_paid": 0,
				"online_unpaid_receivable": 0, "receivable_total": 0,
				"company_actual_received": 0, "net_cash_flow": 0, "cod_held_count": 0,
			}
		params["warehouses"] = tuple(warehouses)
		wh_pi = " AND COALESCE(NULLIF(pi.set_warehouse, ''), '') IN %(warehouses)s"
		wh_so = " AND COALESCE(NULLIF(so.set_warehouse, ''), '') IN %(warehouses)s"
		wh_rr = " AND COALESCE(NULLIF(rr.return_warehouse, ''), '') IN %(warehouses)s"

	# 1. Tiền mặt thu tại quầy POS (ĐÃ TRỪ tiền thừa change_amount)
	pos_cash_row = frappe.db.sql(
		f"""
		SELECT COALESCE(SUM(
			CASE
				WHEN COALESCE(pi.paid_amount, 0) > 0
				THEN (sip.amount / pi.paid_amount) * (pi.paid_amount - COALESCE(pi.change_amount, 0))
				ELSE sip.amount
			END
		), 0) AS amt
		FROM `tabPOS Invoice` pi
		INNER JOIN `tabSales Invoice Payment` sip ON sip.parent = pi.name AND sip.parenttype = 'POS Invoice'
		INNER JOIN `tabMode of Payment` mop ON mop.name = sip.mode_of_payment
		WHERE pi.docstatus = 1 AND pi.posting_date BETWEEN %(from_date)s AND %(to_date)s
			AND mop.type = 'Cash'
			{wh_pi}
		""",
		params,
		as_dict=True,
	)
	pos_cash_collected = round(flt(pos_cash_row[0].amt)) if pos_cash_row else 0

	# 2a. PayOS / Chuyển khoản thu tại quầy POS
	pos_bank_row = frappe.db.sql(
		f"""
		SELECT COALESCE(SUM(
			CASE
				WHEN COALESCE(pi.paid_amount, 0) > 0
				THEN (sip.amount / pi.paid_amount) * (pi.paid_amount - COALESCE(pi.change_amount, 0))
				ELSE sip.amount
			END
		), 0) AS amt
		FROM `tabPOS Invoice` pi
		INNER JOIN `tabSales Invoice Payment` sip ON sip.parent = pi.name AND sip.parenttype = 'POS Invoice'
		INNER JOIN `tabMode of Payment` mop ON mop.name = sip.mode_of_payment
		WHERE pi.docstatus = 1 AND pi.posting_date BETWEEN %(from_date)s AND %(to_date)s
			AND mop.type != 'Cash'
			{wh_pi}
		""",
		params,
		as_dict=True,
	)
	pos_bank_collected = round(flt(pos_bank_row[0].amt)) if pos_bank_row else 0
	pos_collected = pos_cash_collected + pos_bank_collected

	# 2b. Thực thu PayOS / Chuyển khoản Online đã xác nhận nhận tiền
	web_bank_row = frappe.db.sql(
		f"""
		SELECT COALESCE(SUM(COALESCE(NULLIF(so.rounded_total, 0), so.grand_total)), 0) AS amt
		FROM `tabSales Order` so
		WHERE so.docstatus = 1 AND so.omni_is_online = 1
			AND so.omni_payment_method = %(transfer)s AND COALESCE(so.omni_payment_confirmed, 0) = 1
			AND so.omni_status NOT IN ('Đã hủy', 'Đã trả hàng')
			AND so.transaction_date BETWEEN %(from_date)s AND %(to_date)s
			{wh_so}
		""",
		params,
		as_dict=True,
	)
	payos_online_collected = round(flt(web_bank_row[0].amt)) if web_bank_row else 0
	transfer_collected = pos_bank_collected + payos_online_collected

	# 3. Tiền COD shipper đã thu từ khách trong kỳ (đơn COD online đã giao Thành công)
	cod_shipper_row = frappe.db.sql(
		f"""
		SELECT COALESCE(SUM(COALESCE(NULLIF(so.rounded_total, 0), so.grand_total)), 0) AS amt
		FROM `tabSales Order` so
		WHERE so.docstatus = 1 AND so.omni_is_online = 1
			AND so.omni_status = %(done)s AND so.omni_payment_method = %(cod)s
			AND DATE(COALESCE(so.omni_delivered_at, so.modified)) BETWEEN %(from_date)s AND %(to_date)s
			{wh_so}
		""",
		params,
		as_dict=True,
	)
	cod_collected_by_shipper = round(flt(cod_shipper_row[0].amt)) if cod_shipper_row else 0

	# 4. Tiền COD đã nộp về công ty (COD Remittance docstatus = 1 trong kỳ -> ĐÃ XÁC NHẬN)
	remit_ok_row = frappe.db.sql(
		"""
		SELECT COALESCE(SUM(actual_amount), 0) AS amt
		FROM `tabCOD Remittance`
		WHERE docstatus = 1 AND posting_date BETWEEN %(from_date)s AND %(to_date)s
		""",
		params,
		as_dict=True,
	)
	cod_remitted_confirmed = round(flt(remit_ok_row[0].amt)) if remit_ok_row else 0

	# 5. Tiền COD chờ đối soát (phiếu COD Remittance đang ở trạng thái nháp docstatus = 0)
	remit_draft_row = frappe.db.sql(
		"""
		SELECT COALESCE(SUM(expected_amount), 0) AS amt
		FROM `tabCOD Remittance`
		WHERE docstatus = 0
		""",
		as_dict=True,
	)
	cod_pending_verification = round(flt(remit_draft_row[0].amt)) if remit_draft_row else 0

	# 6. Tiền COD còn shipper giữ (đơn COD Thành công chưa nộp và CHƯA nằm trong phiếu nháp chờ đối soát)
	cod_held_row = frappe.db.sql(
		f"""
		SELECT COALESCE(SUM(COALESCE(NULLIF(so.rounded_total, 0), so.grand_total)), 0) AS amt,
			COUNT(*) AS cnt
		FROM `tabSales Order` so
		WHERE so.docstatus = 1 AND so.omni_is_online = 1
			AND so.omni_status = %(done)s AND so.omni_payment_method = %(cod)s
			AND COALESCE(so.omni_cod_remitted, 0) = 0
			AND NOT EXISTS (
				SELECT 1 FROM `tabCOD Remittance Item` cri
				INNER JOIN `tabCOD Remittance` cr ON cr.name = cri.parent
				WHERE cri.sales_order = so.name AND cr.docstatus = 0
			)
			{wh_so}
		""",
		params,
		as_dict=True,
	)
	cod_held_by_shipper = round(flt(cod_held_row[0].amt)) if cod_held_row else 0
	cod_held_count = cint(cod_held_row[0].cnt) if cod_held_row else 0

	# 7. Chi hoàn tiền BORIS / Trả hàng (Payment Entry Pay gắn Return Request đã hoàn tiền trong kỳ)
	boris_cash_refund_paid = 0
	boris_transfer_refund_paid = 0
	if frappe.db.exists("DocType", "Return Request"):
		refund_rows = frappe.db.sql(
			f"""
			SELECT rr.refund_method, COALESCE(SUM(pe.paid_amount), 0) AS amt
			FROM `tabReturn Request` rr
			INNER JOIN `tabPayment Entry` pe ON pe.name = rr.refund_payment_entry
			WHERE rr.status = 'Đã hoàn tiền'
				AND pe.docstatus = 1 AND pe.payment_type = 'Pay'
				AND pe.posting_date BETWEEN %(from_date)s AND %(to_date)s
				{wh_rr}
			GROUP BY rr.refund_method
			""",
			params,
			as_dict=True,
		)
		for rr in refund_rows:
			if rr.refund_method == "Tiền mặt tại chi nhánh":
				boris_cash_refund_paid += round(flt(rr.amt))
			else:
				boris_transfer_refund_paid += round(flt(rr.amt))
	boris_refund_paid = boris_cash_refund_paid + boris_transfer_refund_paid

	# 8. Công nợ phải thu ngoài COD shipper: đơn Online chuyển khoản chưa thanh toán trong kỳ / hóa đơn non-COD chưa thu
	online_unpaid_row = frappe.db.sql(
		f"""
		SELECT COALESCE(SUM(COALESCE(NULLIF(so.rounded_total, 0), so.grand_total)), 0) AS amt
		FROM `tabSales Order` so
		WHERE so.docstatus = 1 AND so.omni_is_online = 1
			AND so.omni_payment_method = %(transfer)s AND COALESCE(so.omni_payment_confirmed, 0) = 0
			AND so.omni_status NOT IN ('Đã hủy', 'Đã trả hàng')
			AND so.transaction_date BETWEEN %(from_date)s AND %(to_date)s
			{wh_so}
		""",
		params,
		as_dict=True,
	)
	online_unpaid_receivable = round(flt(online_unpaid_row[0].amt)) if online_unpaid_row else 0
	receivable_total = cod_held_by_shipper + cod_pending_verification + online_unpaid_receivable

	# Thực nhận ròng: Thực thu POS + PayOS Online + COD đã nộp công ty - Chi hoàn tiền BORIS
	company_actual_received = pos_collected + payos_online_collected + cod_remitted_confirmed
	net_cash_flow = company_actual_received - boris_refund_paid

	return {
		"pos_cash_collected": pos_cash_collected,
		"pos_bank_collected": pos_bank_collected,
		"pos_collected": pos_collected,
		"payos_online_collected": payos_online_collected,
		"transfer_collected": transfer_collected,
		"cod_collected_by_shipper": cod_collected_by_shipper,
		"cod_remitted_confirmed": cod_remitted_confirmed,
		"cod_pending_verification": cod_pending_verification,
		"cod_held_by_shipper": cod_held_by_shipper,
		"cod_held_count": cod_held_count,
		"boris_cash_refund_paid": boris_cash_refund_paid,
		"boris_transfer_refund_paid": boris_transfer_refund_paid,
		"boris_refund_paid": boris_refund_paid,
		"online_unpaid_receivable": online_unpaid_receivable,
		"receivable_total": receivable_total,
		"company_actual_received": company_actual_received,
		"net_cash_flow": net_cash_flow,
	}


def _build_daily_reconciliation(target_date, scope):
	"""Bảng Đối soát tổng hợp trong ngày: POS Closing Entry 3 chi nhánh & COD Remittance của Shipper."""
	target_str = str(getdate(target_date))
	pos_closings = []
	for st in scope["allowed_stores"]:
		profile_name = frappe.db.get_value(
			"POS Profile", {"warehouse": st.warehouse, "disabled": 0}, "name"
		)
		opening = (
			frappe.db.get_value(
				"POS Opening Entry",
				{"pos_profile": profile_name, "docstatus": 1, "status": "Open"},
				["name", "user", "period_start_date"],
				as_dict=True,
				order_by="period_start_date desc",
			)
			if profile_name
			else None
		)
		closing = (
			frappe.db.get_value(
				"POS Closing Entry",
				{"pos_profile": profile_name, "posting_date": target_str, "docstatus": ["in", [0, 1]]},
				["name", "docstatus", "grand_total", "user"],
				as_dict=True,
				order_by="modified desc",
			)
			if profile_name
			else None
		)
		pos_cash_today_row = frappe.db.sql(
			"""
			SELECT COALESCE(SUM(
				CASE
					WHEN COALESCE(pi.paid_amount, 0) > 0
					THEN (sip.amount / pi.paid_amount) * (pi.paid_amount - COALESCE(pi.change_amount, 0))
					ELSE sip.amount
				END
			), 0) AS amt
			FROM `tabPOS Invoice` pi
			INNER JOIN `tabSales Invoice Payment` sip ON sip.parent = pi.name AND sip.parenttype = 'POS Invoice'
			INNER JOIN `tabMode of Payment` mop ON mop.name = sip.mode_of_payment
			WHERE pi.docstatus = 1 AND pi.posting_date = %s
				AND pi.set_warehouse = %s AND mop.type = 'Cash'
			""",
			(target_str, st.warehouse),
			as_dict=True,
		)
		pos_cash_today = round(flt(pos_cash_today_row[0].amt)) if pos_cash_today_row else 0

		boris_cash_today = 0
		if frappe.db.exists("DocType", "Return Request"):
			b_row = frappe.db.sql(
				"""
				SELECT COALESCE(SUM(pe.paid_amount), 0) AS amt
				FROM `tabReturn Request` rr
				INNER JOIN `tabPayment Entry` pe ON pe.name = rr.refund_payment_entry
				WHERE rr.status = 'Đã hoàn tiền'
					AND rr.refund_method = 'Tiền mặt tại chi nhánh'
					AND rr.return_store = %s
					AND pe.docstatus = 1 AND pe.posting_date = %s
				""",
				(st.name, target_str),
				as_dict=True,
			)
			boris_cash_today = round(flt(b_row[0].amt)) if b_row else 0

		expected_cash = 0.0
		actual_cash = 0.0
		diff_cash = 0.0
		if closing:
			status_label = "Đã chốt ca" if cint(closing.docstatus) == 1 else "Chờ duyệt (Nháp)"
			tone = "success" if cint(closing.docstatus) == 1 else "warning"
			recons = frappe.get_all(
				"POS Closing Entry Detail",
				filters={"parent": closing.name},
				fields=["mode_of_payment", "expected_amount", "closing_amount", "difference"],
			)
			for rc in recons:
				if frappe.db.get_value("Mode of Payment", rc.mode_of_payment, "type") == "Cash":
					expected_cash += flt(rc.expected_amount)
					actual_cash += flt(rc.closing_amount)
					diff_cash += flt(rc.difference)
		elif opening:
			status_label = "Đang mở ca"
			tone = "info"
			opening_cash = sum(
				flt(d.opening_amount)
				for d in frappe.get_all(
					"POS Opening Entry Detail",
					filters={"parent": opening.name},
					fields=["mode_of_payment", "opening_amount"],
				)
				if frappe.db.get_value("Mode of Payment", d.mode_of_payment, "type") == "Cash"
			)
			expected_cash = opening_cash + pos_cash_today - boris_cash_today
		else:
			status_label = "Chưa mở ca"
			tone = "warning"
			expected_cash = pos_cash_today - boris_cash_today

		pos_closings.append(
			{
				"store_name": st.store_name or st.name,
				"pos_profile": profile_name or "—",
				"opening_entry": opening.name if opening else "",
				"closing_entry": closing.name if closing else "",
				"docstatus": cint(closing.docstatus) if closing else None,
				"status_label": status_label,
				"tone": tone,
				"pos_cash_today": pos_cash_today,
				"boris_cash_today": boris_cash_today,
				"expected_cash": round(expected_cash),
				"actual_cash": round(actual_cash) if closing else None,
				"difference": round(diff_cash) if closing else None,
			}
		)

	# COD Remittance của Shipper
	shippers = frappe.db.sql(
		"""
		SELECT DISTINCT u.name, u.full_name
		FROM `tabUser` u
		INNER JOIN `tabHas Role` hr ON hr.parent = u.name AND hr.parenttype = 'User'
		WHERE u.enabled = 1 AND hr.role = 'Shipper' AND u.name NOT IN ('Administrator', 'Guest')
		ORDER BY u.full_name ASC
		""",
		as_dict=True,
	)
	cod_remittances = []
	for sp in shippers:
		held = frappe.db.sql(
			"""
			SELECT COUNT(*) AS cnt, COALESCE(SUM(COALESCE(NULLIF(rounded_total, 0), grand_total)), 0) AS amt
			FROM `tabSales Order`
			WHERE docstatus = 1 AND omni_is_online = 1 AND omni_status = %s
				AND omni_payment_method = %s AND COALESCE(omni_cod_remitted, 0) = 0
				AND omni_shipper = %s
			""",
			(DONE, PAY_COD, sp.name),
			as_dict=True,
		)[0]
		latest = frappe.db.sql(
			"""
			SELECT name, docstatus, posting_date, expected_amount, actual_amount, difference_amount
			FROM `tabCOD Remittance`
			WHERE shipper = %s AND docstatus IN (0, 1)
				AND (posting_date = %s OR docstatus = 0)
			ORDER BY docstatus ASC, modified DESC
			LIMIT 1
			""",
			(sp.name, target_str),
			as_dict=True,
		)
		rem = latest[0] if latest else None
		if rem:
			if cint(rem.docstatus) == 0:
				st_label, tone = "Chờ duyệt (Nháp)", "warning"
			else:
				st_label, tone = "Đã đối soát", "success"
		elif cint(held.cnt) > 0:
			st_label, tone = "Chưa tạo phiếu nộp", "danger"
		else:
			st_label, tone = "Không phát sinh COD", "info"

		cod_remittances.append(
			{
				"shipper": sp.name,
				"shipper_name": sp.full_name or sp.name,
				"held_count": cint(held.cnt),
				"held_amount": round(flt(held.amt)),
				"remittance_name": rem.name if rem else "",
				"docstatus": cint(rem.docstatus) if rem else None,
				"expected_amount": round(flt(rem.expected_amount)) if rem else 0,
				"actual_amount": round(flt(rem.actual_amount)) if rem else 0,
				"difference_amount": round(flt(rem.difference_amount)) if rem else 0,
				"status_label": st_label,
				"tone": tone,
			}
		)

	return {
		"date": target_str,
		"pos_closings": pos_closings,
		"cod_remittances": cod_remittances,
	}


@frappe.whitelist()
def approve_cod_remittance(name):
	"""Duyệt (submit) phiếu COD Remittance nháp trực tiếp từ Omni Dashboard."""
	_require_dashboard_access()
	if not name or not frappe.db.exists("COD Remittance", name):
		frappe.throw("Không tìm thấy phiếu nộp tiền COD.")
	doc = frappe.get_doc("COD Remittance", name)
	if doc.docstatus == 1:
		return {"name": doc.name, "already_submitted": True}
	if doc.docstatus != 0:
		frappe.throw("Chỉ duyệt được phiếu COD Remittance ở trạng thái Nháp.")
	doc.flags.ignore_permissions = True
	doc.submit()
	return {"name": doc.name, "docstatus": doc.docstatus, "actual_amount": flt(doc.actual_amount)}


def _build_inventory_snapshot(warehouses=None, item_group=None, item_code=None, wh_to_store=None):
	"""Quản lý tồn kho theo từng kho/POS, không cộng trùng, cảnh báo hết hàng / sắp hết / tồn lâu."""
	wh_to_store = wh_to_store or {}
	params = {}
	wh_clause = ""
	if warehouses is not None:
		if not warehouses:
			return {
				"summary": {
					"total_skus": 0, "total_qty": 0, "total_value": 0,
					"out_of_stock": 0, "low_stock": 0, "slow_moving": 0,
					"alert_rules": {
						"out": "Tồn kho <= 0 sản phẩm",
						"low": "0 < Tồn kho <= Ngưỡng tối thiểu SKU (mặc định 5 SP)",
						"slow": "Tồn kho > 0 và >= 30 ngày không phát sinh xuất kho",
					},
				},
				"by_warehouse": [],
				"slow_moving_rows": [],
				"rows": [],
			}
		params["warehouses"] = tuple(warehouses)
		wh_clause = " AND b.warehouse IN %(warehouses)s"

	ig_clause = ""
	if item_group:
		params["item_group"] = item_group
		ig_clause = " AND i.item_group = %(item_group)s"

	ic_clause = ""
	if item_code:
		params["item_code"] = item_code
		ic_clause = " AND b.item_code = %(item_code)s"

	rows = frappe.db.sql(
		f"""
		SELECT
			b.item_code,
			i.item_name,
			COALESCE(i.item_group, 'Chưa phân loại') AS item_group,
			b.warehouse,
			b.actual_qty,
			b.valuation_rate,
			b.stock_value,
			COALESCE(i.omni_min_stock, 5) AS min_stock
		FROM `tabBin` b
		INNER JOIN `tabItem` i ON i.name = b.item_code
		INNER JOIN `tabWarehouse` w ON w.name = b.warehouse AND w.is_group = 0 AND w.disabled = 0
		WHERE i.disabled = 0 AND i.has_variants = 0
			{wh_clause}
			{ig_clause}
			{ic_clause}
		ORDER BY b.actual_qty ASC, b.stock_value DESC
		""",
		params,
		as_dict=True,
	)

	# Ngày xuất kho gần nhất của mỗi (item_code, warehouse) để nhận diện tồn kho lâu ngày (>= 30 ngày)
	sle_rows = frappe.db.sql(
		"""
		SELECT item_code, warehouse,
			MAX(CASE WHEN actual_qty < 0 THEN posting_date END) AS last_out_date,
			MAX(CASE WHEN actual_qty > 0 THEN posting_date END) AS last_in_date
		FROM `tabStock Ledger Entry`
		WHERE is_cancelled = 0
		GROUP BY item_code, warehouse
		""",
		as_dict=True,
	)
	sle_map = {(r.item_code, r.warehouse): r for r in sle_rows}
	today = getdate(nowdate())

	total_qty = 0.0
	total_value = 0.0
	out_cnt = 0
	low_cnt = 0
	slow_cnt = 0
	out_rows = []

	for r in rows:
		qty = flt(r.actual_qty)
		val = flt(r.stock_value)
		min_st = max(1.0, flt(r.min_stock) or 5.0)
		total_qty += max(0.0, qty)
		total_value += max(0.0, val)

		sle = sle_map.get((r.item_code, r.warehouse))
		ref_date = (sle.last_out_date or sle.last_in_date) if sle else None
		idle_days = (today - getdate(ref_date)).days if ref_date else 0

		alerts = []
		if qty <= 0:
			out_cnt += 1
			alerts.append({"code": "out", "label": "Hết hàng", "tone": "danger"})
		elif qty <= min_st:
			low_cnt += 1
			alerts.append({"code": "low", "label": "Sắp hết", "tone": "warning"})
		if qty > 0 and idle_days >= 30:
			slow_cnt += 1
			alerts.append({"code": "slow", "label": f"Tồn lâu ({idle_days} ngày)", "tone": "info"})

		_, store_label = wh_to_store.get(r.warehouse, (r.warehouse, r.warehouse))
		out_rows.append(
			{
				"item_code": r.item_code,
				"item_name": r.item_name or r.item_code,
				"item_group": r.item_group,
				"warehouse": r.warehouse,
				"store_name": store_label,
				"actual_qty": round(qty, 2),
				"min_stock": round(min_st, 2),
				"valuation_rate": round(flt(r.valuation_rate)),
				"stock_value": round(val),
				"idle_days": idle_days,
				"alerts": alerts,
			}
		)

	by_wh = {}
	for r in out_rows:
		b = by_wh.setdefault(
			r["warehouse"],
			{
				"warehouse": r["warehouse"],
				"label": r["store_name"],
				"sku_count": 0,
				"total_qty": 0.0,
				"stock_value": 0.0,
				"low_count": 0,
				"out_count": 0,
				"slow_count": 0,
			},
		)
		b["sku_count"] += 1
		b["total_qty"] += max(0.0, flt(r["actual_qty"]))
		b["stock_value"] += max(0.0, flt(r["stock_value"]))
		codes = {a["code"] for a in r["alerts"]}
		if "out" in codes:
			b["out_count"] += 1
		elif "low" in codes:
			b["low_count"] += 1
		if "slow" in codes:
			b["slow_count"] += 1

	by_warehouse = [
		{**b, "total_qty": round(b["total_qty"]), "stock_value": round(b["stock_value"])}
		for b in sorted(by_wh.values(), key=lambda x: x["stock_value"], reverse=True)
	]
	slow_moving_rows = sorted(
		[r for r in out_rows if r["actual_qty"] > 0 and r["idle_days"] >= 30],
		key=lambda r: (r["idle_days"], r["stock_value"]),
		reverse=True,
	)

	return {
		"summary": {
			"total_skus": len(out_rows),
			"total_qty": round(total_qty),
			"total_value": round(total_value),
			"out_of_stock": out_cnt,
			"low_stock": low_cnt,
			"slow_moving": slow_cnt,
			"alert_rules": {
				"out": "Tồn kho <= 0 sản phẩm",
				"low": "0 < Tồn kho <= Ngưỡng tối thiểu SKU (mặc định 5 SP)",
				"slow": "Tồn kho > 0 và >= 30 ngày không phát sinh xuất kho",
			},
		},
		"by_warehouse": by_warehouse,
		"slow_moving_rows": slow_moving_rows,
		"rows": out_rows,
	}


@frappe.whitelist()
def get_revenue_dashboard(
	preset="last_30",
	from_date=None,
	to_date=None,
	store=None,
	item_group=None,
	item_code=None,
	payment_method=None,
	sort_by="revenue",
	inventory_warehouse=None,
	channel="all",
):
	"""API chính của trang Doanh thu (Revenue Dashboard) đồng bộ toàn bộ bộ lọc & phân quyền."""
	_require_dashboard_access()
	scope = get_allowed_store_scope()
	wh_to_store, store_to_wh = _store_warehouse_maps(scope)
	start, end, prev_start, prev_end = resolve_date_range(preset, from_date, to_date)
	ch = (channel or "all").strip().lower()

	# Xác định danh sách kho theo bộ lọc điểm bán lẻ + phân quyền
	selected_warehouses = scope["allowed_warehouses"]  # None nếu admin không lọc
	if store:
		mapped_wh = store_to_wh.get(store)
		if mapped_wh:
			if selected_warehouses is None or mapped_wh in selected_warehouses:
				selected_warehouses = [mapped_wh]
			else:
				selected_warehouses = []
		else:
			selected_warehouses = []

	curr_lines, curr_inv_meta = _fetch_sales_lines(
		start, end, warehouses=selected_warehouses, item_group=item_group, item_code=item_code, payment_method=payment_method, channel=ch
	)
	prev_lines, prev_inv_meta = _fetch_sales_lines(
		prev_start, prev_end, warehouses=selected_warehouses, item_group=item_group, item_code=item_code, payment_method=payment_method, channel=ch
	)

	kpis = _compute_period_metrics(curr_lines, curr_inv_meta, start, end, warehouses=selected_warehouses, channel=ch)
	prev_kpis = _compute_period_metrics(prev_lines, prev_inv_meta, prev_start, prev_end, warehouses=selected_warehouses, channel=ch)

	trend = _build_trend_series(curr_lines, start, end, scope, wh_to_store)
	product_analysis = _build_product_analysis(curr_lines, wh_to_store, sort_by=sort_by)
	top_10_products = {
		"by_quantity": sorted(product_analysis, key=lambda r: (r["sold_qty"], r["revenue"]), reverse=True)[:10],
		"by_revenue": sorted(product_analysis, key=lambda r: (r["revenue"], r["profit"]), reverse=True)[:10],
		"by_profit": sorted(product_analysis, key=lambda r: (r["profit"], r["revenue"]), reverse=True)[:10],
	}
	price_comparison = _build_price_comparison(product_analysis, item_group=item_group, item_code=item_code)
	order_analytics = _build_order_analytics(start, end, warehouses=selected_warehouses)
	cod_cashflow_period = _build_cod_and_cashflow(start, end, warehouses=selected_warehouses)
	cod_cashflow_today = _build_cod_and_cashflow(getdate(nowdate()), getdate(nowdate()), warehouses=selected_warehouses)
	daily_reconciliation = _build_daily_reconciliation(nowdate(), scope)
	accrual_summary = {
		"gross_revenue": kpis["gross_revenue"],
		"sales_deductions": kpis["sales_deductions"],
		"net_revenue": kpis["net_revenue"],
		"cogs": kpis["cogs"],
		"gross_profit": kpis["gross_profit"],
		"profit_margin": kpis["profit_margin"],
	}

	# Điều phối đơn hàng Online (tải chung trong 1 API, tránh gọi trùng)
	user_roles = set(frappe.get_roles())
	can_dispatch = bool(
		frappe.session.user == "Administrator"
		or user_roles.intersection({"System Manager", ROLE_STORE_MANAGER})
	)
	pending_dispatch = []
	pos_shippers = []
	shipping_count = 0
	if can_dispatch:
		from omni_retail.orders.dispatch import _get_pos_shippers_with_load, get_pending_dispatch_orders

		pending_dispatch = get_pending_dispatch_orders()
		_, pos_shippers = _get_pos_shippers_with_load(store_name=store or None, include_inactive=True)
		shipping_filters = {"docstatus": 1, "omni_is_online": 1, "omni_status": SHIPPING}
		if store:
			shipping_filters["omni_assigned_store"] = store
		shipping_count = frappe.db.count("Sales Order", shipping_filters)
	dispatch_counts = {
		"unassigned": sum(1 for o in pending_dispatch if not o.get("omni_assigned_store") and not o.get("omni_pickup_store")),
		"assigned": sum(1 for o in pending_dispatch if (o.get("omni_assigned_store") or o.get("omni_pickup_store")) and o.get("omni_status") != SHIPPING),
		"waiting_shipper": sum(1 for o in pending_dispatch if o.get("waiting_shipper")),
		"shipping": shipping_count or sum(1 for o in pending_dispatch if o.get("omni_status") == SHIPPING),
		"manual": sum(1 for o in pending_dispatch if o.get("needs_manual")),
	}

	# So sánh điểm bán dùng toàn bộ kho trong phạm vi quyền (để luôn so sánh được giữa các POS)
	if store:
		all_curr_lines, _ = _fetch_sales_lines(
			start, end, warehouses=scope["allowed_warehouses"], item_group=item_group, item_code=item_code, payment_method=payment_method, channel=ch
		)
		all_prev_lines, _ = _fetch_sales_lines(
			prev_start, prev_end, warehouses=scope["allowed_warehouses"], item_group=item_group, item_code=item_code, payment_method=payment_method, channel=ch
		)
	else:
		all_curr_lines, all_prev_lines = curr_lines, prev_lines
	store_comparison = _build_store_comparison(all_curr_lines, all_prev_lines, scope, wh_to_store)

	# Tồn kho theo kho chọn riêng hoặc theo bộ lọc store
	inv_whs = selected_warehouses
	if inventory_warehouse:
		if scope["allowed_warehouses"] is None or inventory_warehouse in scope["allowed_warehouses"]:
			inv_whs = [inventory_warehouse]
		else:
			inv_whs = []
	inventory = _build_inventory_snapshot(
		warehouses=inv_whs, item_group=item_group, item_code=item_code, wh_to_store=wh_to_store
	)

	# Danh sách lựa chọn bộ lọc
	item_groups = frappe.get_all(
		"Item Group", filters={"is_group": 0}, pluck="name", order_by="name asc"
	)
	items_list = frappe.get_all(
		"Item",
		filters={"disabled": 0, "has_variants": 0, "is_sales_item": 1},
		fields=["name", "item_name"],
		order_by="item_name asc",
		limit_page_length=300,
	)
	payment_methods = sorted(
		set(
			frappe.get_all("Mode of Payment", filters={"enabled": 1}, pluck="name")
			+ [PAY_COD, "Chuyển khoản", "Tiền mặt"]
		)
	)
	store_options = [{"value": st.name, "label": st.store_name or st.name, "warehouse": st.warehouse} for st in scope["allowed_stores"]]
	if scope["central_warehouse"]:
		store_options.append({"value": "__central__", "label": "Kho trung tâm (Online)", "warehouse": scope["central_warehouse"]})

	# Tóm tắt hoạt động NGÀY HÔM NAY (đồng bộ theo kho/chi nhánh đang chọn + bảng nhanh theo từng chi nhánh)
	today_dt = getdate(nowdate())
	today_all_lines, today_all_meta = _fetch_sales_lines(
		today_dt, today_dt, warehouses=scope["allowed_warehouses"]
	)
	if store:
		today_sel_lines, today_sel_meta = _fetch_sales_lines(
			today_dt, today_dt, warehouses=selected_warehouses
		)
	else:
		today_sel_lines, today_sel_meta = today_all_lines, today_all_meta

	today_kpis = _compute_period_metrics(
		today_sel_lines, today_sel_meta, today_dt, today_dt, warehouses=selected_warehouses
	)
	today_pos_rev = round(sum(flt(l.net_amount) for l in today_sel_lines if l.channel == "POS"))
	today_web_rev = round(sum(flt(l.net_amount) for l in today_sel_lines if l.channel == "Web"))

	# Tiền COD shipper đang giữ (toàn hệ thống hoặc theo kho) & đơn chờ điều phối
	cod_held_row = frappe.db.sql(
		"""
		SELECT COALESCE(SUM(COALESCE(NULLIF(rounded_total, 0), grand_total)), 0) AS amt, COUNT(*) AS cnt
		FROM `tabSales Order`
		WHERE docstatus = 1 AND omni_is_online = 1 AND omni_status = %(done)s
			AND omni_payment_method = %(cod)s AND COALESCE(omni_cod_remitted, 0) = 0
		""",
		{"done": DONE, "cod": PAY_COD},
		as_dict=True,
	)
	cod_held_amt = round(flt(cod_held_row[0].amt)) if cod_held_row else 0
	cod_held_cnt = cint(cod_held_row[0].cnt) if cod_held_row else 0

	# Đếm nhanh cảnh báo tồn kho theo từng kho (không cộng trùng)
	low_by_wh = {}
	for r in _build_inventory_snapshot(warehouses=scope["allowed_warehouses"], wh_to_store=wh_to_store)["rows"]:
		if any(a["code"] in ("out", "low") for a in r["alerts"]):
			low_by_wh[r["warehouse"]] = low_by_wh.get(r["warehouse"], 0) + 1

	today_by_store = []
	today_store_buckets = {}
	for l in today_all_lines:
		sid, slabel = wh_to_store.get(l.warehouse, ("__unassigned__", l.warehouse or "Khác"))
		b = today_store_buckets.setdefault(
			sid, {"revenue": 0.0, "profit": 0.0, "pos": 0.0, "web": 0.0, "orders": set()}
		)
		b["revenue"] += flt(l.net_amount)
		b["profit"] += flt(l.profit)
		if l.channel == "POS":
			b["pos"] += flt(l.net_amount)
		else:
			b["web"] += flt(l.net_amount)
		if not cint(l.is_return):
			b["orders"].add((l.voucher_type, l.invoice_name))

	for opt in store_options:
		sid = opt["value"]
		b = today_store_buckets.get(sid) or {"revenue": 0.0, "profit": 0.0, "pos": 0.0, "web": 0.0, "orders": set()}
		rev = round(b["revenue"])
		prof = round(b["profit"])
		today_by_store.append(
			{
				"store_id": sid,
				"store_name": opt["label"],
				"warehouse": opt["warehouse"],
				"orders": len(b["orders"]),
				"pos_revenue": round(b["pos"]),
				"web_revenue": round(b["web"]),
				"revenue": rev,
				"profit": prof,
				"margin": round((prof / rev * 100.0), 1) if rev > 0 else 0.0,
				"low_stock_count": low_by_wh.get(opt["warehouse"], 0),
			}
		)
	if "__unassigned__" in today_store_buckets:
		b = today_store_buckets["__unassigned__"]
		rev = round(b["revenue"])
		prof = round(b["profit"])
		today_by_store.append(
			{
				"store_id": "__unassigned__",
				"store_name": "Chưa gán cửa hàng",
				"warehouse": "",
				"orders": len(b["orders"]),
				"pos_revenue": round(b["pos"]),
				"web_revenue": round(b["web"]),
				"revenue": rev,
				"profit": prof,
				"margin": round((prof / rev * 100.0), 1) if rev > 0 else 0.0,
				"low_stock_count": 0,
			}
		)

	return {
		"period": {
			"preset": preset,
			"from_date": str(start),
			"to_date": str(end),
			"prev_from_date": str(prev_start),
			"prev_to_date": str(prev_end),
		},
		"scope": {
			"is_admin": scope["is_admin"],
			"is_restricted": scope["is_restricted"],
		},
		"filters": {
			"stores": store_options,
			"item_groups": item_groups,
			"items": items_list,
			"payment_methods": payment_methods,
		},
		"today_summary": {
			"date": str(today_dt),
			"net_revenue": today_kpis["net_revenue"],
			"pos_revenue": today_pos_rev,
			"web_revenue": today_web_rev,
			"collected_revenue": today_kpis["collected_revenue"],
			"receivable_amount": today_kpis["receivable_amount"],
			"gross_profit": today_kpis["gross_profit"],
			"profit_margin": today_kpis["profit_margin"],
			"total_orders": today_kpis["total_orders"],
			"cancel_return_count": today_kpis["cancel_return_count"],
			"cancel_return_value": today_kpis["cancel_return_value"],
			"cod_held_amount": cod_held_amt,
			"cod_held_count": cod_held_cnt,
			"low_stock_alerts": inventory["summary"]["out_of_stock"] + inventory["summary"]["low_stock"],
			"by_store": today_by_store,
		},
		"kpis": kpis,
		"prev_kpis": prev_kpis,
		"accrual_summary": accrual_summary,
		"daily_reconciliation": daily_reconciliation,
		"trend": trend,
		"top_10_products": top_10_products,
		"order_analytics": order_analytics,
		"cod_cashflow": {
			"today": cod_cashflow_today,
			"period": cod_cashflow_period,
		},
		"dispatch": {
			"can_dispatch": can_dispatch,
			"counts": dispatch_counts,
			"pending_orders": pending_dispatch,
			"pos_shippers": pos_shippers,
		},
		"product_analysis": product_analysis,
		"price_comparison": price_comparison,
		"store_comparison": store_comparison,
		"inventory": inventory,
	}


@frappe.whitelist()
def get_inventory_ledger_details(item_code, warehouse=None, limit=40):
	"""Chi tiết lịch sử Nhập – Xuất – Chuyển kho thực tế từ Stock Ledger Entry."""
	_require_dashboard_access()
	scope = get_allowed_store_scope()

	params = {"item_code": item_code, "limit": min(100, cint(limit) or 40)}
	wh_clause = ""
	if warehouse:
		if scope["allowed_warehouses"] is not None and warehouse not in scope["allowed_warehouses"]:
			frappe.throw("Bạn không có quyền xem tồn kho của kho này.", frappe.PermissionError)
		params["warehouse"] = warehouse
		wh_clause = " AND warehouse = %(warehouse)s"
	elif scope["allowed_warehouses"] is not None:
		if not scope["allowed_warehouses"]:
			return []
		params["warehouses"] = tuple(scope["allowed_warehouses"])
		wh_clause = " AND warehouse IN %(warehouses)s"

	rows = frappe.db.sql(
		f"""
		SELECT posting_date, posting_time, warehouse, voucher_type, voucher_no,
			actual_qty, qty_after_transaction, valuation_rate, stock_value_difference
		FROM `tabStock Ledger Entry`
		WHERE is_cancelled = 0 AND item_code = %(item_code)s {wh_clause}
		ORDER BY posting_date DESC, posting_time DESC, creation DESC
		LIMIT %(limit)s
		""",
		params,
		as_dict=True,
	)

	voucher_labels = {
		"Purchase Receipt": "Nhập mua hàng",
		"Stock Entry": "Chuyển / Nhập xuất kho",
		"Delivery Note": "Xuất giao hàng",
		"POS Invoice": "Bán tại quầy POS",
		"Sales Invoice": "Hóa đơn bán hàng",
		"Stock Reconciliation": "Kiểm kê kho",
	}
	for r in rows:
		r["posting_date"] = str(r.posting_date)
		r["posting_time"] = str(r.posting_time)[:8]
		r["voucher_label"] = voucher_labels.get(r.voucher_type, r.voucher_type)
		r["direction"] = "Nhập" if flt(r.actual_qty) > 0 else "Xuất"
	return rows


@frappe.whitelist()
def export_revenue_csv(
	section="product_analysis",
	preset="last_30",
	from_date=None,
	to_date=None,
	store=None,
	item_group=None,
	item_code=None,
	payment_method=None,
	sort_by="revenue",
	inventory_warehouse=None,
):
	"""Xuất dữ liệu báo cáo sang CSV UTF-8 BOM (mở trực tiếp bằng Excel không lỗi tiếng Việt)."""
	data = get_revenue_dashboard(
		preset=preset,
		from_date=from_date,
		to_date=to_date,
		store=store,
		item_group=item_group,
		item_code=item_code,
		payment_method=payment_method,
		sort_by=sort_by,
		inventory_warehouse=inventory_warehouse,
	)

	buf = io.StringIO()
	writer = csv.writer(buf)

	if section == "today_summary":
		writer.writerow([
			"Chi nhánh / Kho", "Đơn hôm nay", "Doanh thu POS", "Doanh thu Online",
			"Tổng doanh thu hôm nay", "Lợi nhuận gộp", "Biên LN (%)", "SP hết / sắp hết",
		])
		for r in data["today_summary"]["by_store"]:
			writer.writerow([
				r["store_name"], r["orders"], r["pos_revenue"], r["web_revenue"],
				r["revenue"], r["profit"], r["margin"], r["low_stock_count"],
			])
	elif section == "price_comparison":
		writer.writerow([
			"Mã SP", "Tên sản phẩm", "Nhóm hàng", "Giá nhập gần nhất",
			"Giá vốn bình quân (Bin)", "Giá vốn thực tế xuất bán",
			"Giá bán niêm yết", "Giá bán thực tế TB", "Lợi nhuận/SP", "Biên LN (%)", "SL bán", "Tổng lợi nhuận",
		])
		for r in data["price_comparison"]:
			writer.writerow([
				r["item_code"], r["item_name"], r["item_group"], r["last_purchase_rate"],
				r["avg_valuation_rate"], r["actual_cogs_unit"],
				r["list_selling_price"], r["avg_selling_rate"], r["unit_profit"], r["unit_margin"],
				r["sold_qty"], r["total_profit"],
			])
	elif section == "store_comparison":
		writer.writerow([
			"Điểm bán lẻ", "Bán tại quầy (POS)", "Online", "Tổng doanh thu kỳ này",
			"Doanh thu kỳ trước", "Tăng/Giảm (%)",
			"Giá vốn", "Lợi nhuận gộp", "Biên LN (%)", "Số đơn hàng", "Giá trị đơn TB", "Đánh giá",
		])
		for r in data["store_comparison"]:
			writer.writerow([
				r["store_name"], r["pos_revenue"], r["web_revenue"], r["revenue"],
				r["prev_revenue"], r["growth_pct"],
				r["cogs"], r["profit"], r["margin"], r["orders"], r["aov"], r["status_label"],
			])
	elif section == "inventory":
		writer.writerow([
			"Mã SP", "Tên sản phẩm", "Nhóm hàng", "Kho / POS", "Số lượng tồn",
			"Đơn giá vốn", "Giá trị tồn kho", "Ngày không phát sinh xuất", "Cảnh báo",
		])
		for r in data["inventory"]["rows"]:
			writer.writerow([
				r["item_code"], r["item_name"], r["item_group"], r["store_name"], r["actual_qty"],
				r["valuation_rate"], r["stock_value"], r["idle_days"],
				", ".join(a["label"] for a in r["alerts"]),
			])
	else:
		writer.writerow([
			"Mã SP", "Tên sản phẩm", "Nhóm hàng", "Số lượng bán",
			"Doanh thu thuần", "Giá vốn (COGS)", "Lợi nhuận gộp", "Biên LN (%)", "POS phát sinh",
		])
		for r in data["product_analysis"]:
			writer.writerow([
				r["item_code"], r["item_name"], r["item_group"], r["sold_qty"],
				r["revenue"], r["cogs"], r["profit"], r["margin"], r["pos_sources"],
			])

	filename = f"clothshop-{section}-{data['period']['from_date']}-to-{data['period']['to_date']}.csv"
	frappe.response["filename"] = filename
	frappe.response["filecontent"] = "\ufeff" + buf.getvalue()
	frappe.response["type"] = "download"
