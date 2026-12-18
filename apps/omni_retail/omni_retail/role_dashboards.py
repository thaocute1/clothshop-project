"""API Dashboard chuyên biệt cho 3 vai trò: Quản lý kho, Quản lý điểm bán lẻ, Nhân viên bán hàng."""

import json
import math

import frappe
from frappe.utils import add_days, cint, flt, formatdate, getdate, nowdate

from omni_retail.constants import (
	CANCELLED,
	DELIVERY_HOME,
	DELIVERY_PICKUP,
	DONE,
	FAILED,
	PAY_COD,
	PAY_TRANSFER,
	PENDING,
	PROCESSING,
	READY_PICKUP,
	READY_SHIP,
	RETURNED,
	ROLE_SALES_STAFF,
	ROLE_STORE_MANAGER,
	ROLE_WAREHOUSE_MANAGER,
	SHIPPING,
)
from omni_retail.omni_retail.page.omni_dashboard.revenue_analytics import (
	_build_cod_and_cashflow,
	_build_inventory_snapshot,
	_build_product_analysis,
	_build_trend_series,
	_compute_period_metrics,
	_fetch_sales_lines,
	resolve_date_range,
)


def _paginate(rows, page=1, page_size=15):
	p = max(1, cint(page) or 1)
	ps = min(100, max(1, cint(page_size) or 15))
	total = len(rows)
	total_pages = max(1, math.ceil(total / ps))
	if p > total_pages:
		p = total_pages
	start = (p - 1) * ps
	return {
		"items": rows[start : start + ps],
		"total": total,
		"page": p,
		"page_size": ps,
		"total_pages": total_pages,
	}


def get_role_store_scope(user=None):
	"""Xác định phạm vi chi nhánh/kho chặt chẽ theo vai trò & User Permission.

	- Administrator / System Manager: toàn hệ thống.
	- Quản lý điểm bán lẻ: ưu tiên User Permission; nếu chưa gắn, khóa theo Retail Store.manager == user.
	- Nhân viên bán hàng: ưu tiên User Permission; nếu chưa gắn, khóa theo POS Profile User -> warehouse -> Retail Store.
	"""
	user = user or frappe.session.user
	roles = set(frappe.get_roles(user))
	is_admin = user == "Administrator" or "System Manager" in roles
	all_stores = frappe.get_all(
		"Retail Store",
		filters={"is_active": 1},
		fields=["name", "store_name", "warehouse", "pos_profile", "manager", "is_active", "omni_monthly_target"],
		order_by="store_name asc",
	)
	central_wh = frappe.db.get_single_value("Omni Retail Settings", "central_warehouse") or ""

	if is_admin:
		return {
			"is_admin": True,
			"is_restricted": False,
			"allowed_stores": all_stores,
			"allowed_warehouses": None,
			"central_warehouse": central_wh,
		}

	allowed_store_names = set()
	allowed_whs = set()

	# 1. User Permission tường minh
	perms = frappe.get_all(
		"User Permission",
		filters={"user": user, "allow": ["in", ["Retail Store", "Warehouse", "POS Profile"]]},
		fields=["allow", "for_value"],
	)
	pos_profiles = set()
	for p in perms:
		if p.allow == "Retail Store":
			allowed_store_names.add(p.for_value)
		elif p.allow == "Warehouse":
			allowed_whs.add(p.for_value)
		elif p.allow == "POS Profile":
			pos_profiles.add(p.for_value)

	# 2. Nếu chưa gắn User Permission, suy ra từ Retail Store.manager và POS Profile User
	if not perms:
		if ROLE_STORE_MANAGER in roles:
			for st in all_stores:
				if st.manager == user:
					allowed_store_names.add(st.name)
					if st.warehouse:
						allowed_whs.add(st.warehouse)
		if ROLE_SALES_STAFF in roles and not allowed_store_names:
			assigned_pp = frappe.get_all("POS Profile User", filters={"user": user}, pluck="parent")
			pos_profiles.update(assigned_pp)

	if pos_profiles:
		for wh in frappe.get_all(
			"POS Profile", filters={"name": ["in", list(pos_profiles)], "disabled": 0}, pluck="warehouse"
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


def _scope_maps(scope):
	wh_to_store = {}
	store_to_wh = {}
	for st in scope["allowed_stores"]:
		if st.warehouse:
			wh_to_store[st.warehouse] = (st.name, st.store_name or st.name)
			store_to_wh[st.name] = st.warehouse
	if scope.get("central_warehouse"):
		wh_to_store.setdefault(scope["central_warehouse"], ("__central__", "Kho trung tâm (Online)"))
		store_to_wh["__central__"] = scope["central_warehouse"]
	return wh_to_store, store_to_wh


# ===========================================================================
# 1. DASHBOARD QUẢN LÝ KHO (Warehouse Manager)
# ===========================================================================
def _require_warehouse_role():
	roles = set(frappe.get_roles())
	if frappe.session.user != "Administrator" and not roles.intersection({"System Manager", ROLE_WAREHOUSE_MANAGER}):
		frappe.throw("Chỉ Quản lý kho hoặc Quản trị hệ thống mới có quyền xem Dashboard Kho.", frappe.PermissionError)


@frappe.whitelist()
def get_warehouse_dashboard(
	preset="last_30",
	from_date=None,
	to_date=None,
	warehouse=None,
	item_code=None,
	search="",
	alert_filter="all",
	page=1,
	page_size=15,
):
	"""Dashboard Quản lý kho: tồn theo kho/chi nhánh, biểu đồ nhập-xuất-tồn, cảnh báo, PO, điều chuyển & kiểm kê."""
	_require_warehouse_role()
	start, end, _, _ = resolve_date_range(preset, from_date, to_date)
	central_wh = frappe.db.get_single_value("Omni Retail Settings", "central_warehouse") or ""

	stores = frappe.get_all(
		"Retail Store",
		filters={"is_active": 1},
		fields=["name", "store_name", "warehouse"],
		order_by="store_name asc",
	)
	wh_labels = {}
	warehouse_options = []
	if central_wh:
		wh_labels[central_wh] = "Kho trung tâm MODAURA"
		warehouse_options.append({"value": central_wh, "label": "Kho trung tâm MODAURA"})
	wh_to_store = {}
	for st in stores:
		if st.warehouse:
			lbl = st.store_name or st.name
			wh_labels[st.warehouse] = lbl
			wh_to_store[st.warehouse] = (st.name, lbl)
			warehouse_options.append({"value": st.warehouse, "label": lbl})
	if central_wh:
		wh_to_store[central_wh] = ("__central__", "Kho trung tâm MODAURA")

	target_whs = [warehouse] if warehouse else [o["value"] for o in warehouse_options]
	if warehouse and warehouse not in wh_labels:
		warehouse_options.append({"value": warehouse, "label": warehouse})
		wh_labels[warehouse] = warehouse
		wh_to_store[warehouse] = (warehouse, warehouse)

	# 1. Tồn kho theo từng kho/chi nhánh & snapshot cảnh báo
	snap = _build_inventory_snapshot(
		warehouses=target_whs, item_code=item_code or None, wh_to_store=wh_to_store
	)

	by_warehouse_map = {
		wh: {"warehouse": wh, "label": wh_labels.get(wh, wh), "sku_count": 0, "total_qty": 0.0, "stock_value": 0.0, "low_count": 0, "out_count": 0}
		for wh in target_whs
	}
	for row in snap["rows"]:
		b = by_warehouse_map.setdefault(
			row["warehouse"],
			{"warehouse": row["warehouse"], "label": row["store_name"], "sku_count": 0, "total_qty": 0.0, "stock_value": 0.0, "low_count": 0, "out_count": 0},
		)
		b["sku_count"] += 1
		b["total_qty"] += flt(row["actual_qty"])
		b["stock_value"] += flt(row["stock_value"])
		codes = {a["code"] for a in row["alerts"]}
		if "out" in codes:
			b["out_count"] += 1
		elif "low" in codes:
			b["low_count"] += 1

	by_warehouse = []
	for wh in target_whs:
		b = by_warehouse_map[wh]
		by_warehouse.append(
			{
				**b,
				"total_qty": round(b["total_qty"]),
				"stock_value": round(b["stock_value"]),
			}
		)

	# 2. SKU cần bổ sung (tái sử dụng warehouse_hub.get_reorder_suggestions)
	from omni_retail.warehouse_hub import get_reorder_suggestions

	reorder_list = (get_reorder_suggestions() or {}).get("suggestions") or []
	reorder_map = {r["item_code"]: r for r in reorder_list}

	# Gộp cảnh báo sắp hết / hết / tồn lâu / cần bổ sung
	q = (search or "").strip().lower()
	alert_rows = []
	seen_alert_keys = set()
	for r in snap["rows"]:
		codes = {a["code"] for a in r["alerts"]}
		is_reorder = r["item_code"] in reorder_map and r["warehouse"] == central_wh
		if is_reorder and "reorder" not in codes:
			r_alerts = list(r["alerts"]) + [{"code": "reorder", "label": f"Cần nhập +{reorder_map[r['item_code']]['suggested_qty']:g}", "tone": "info"}]
		else:
			r_alerts = list(r["alerts"])
		if not r_alerts:
			continue
		alert_codes = {a["code"] for a in r_alerts}
		if alert_filter != "all" and alert_filter not in alert_codes:
			continue
		if q and q not in r["item_code"].lower() and q not in r["item_name"].lower() and q not in r["store_name"].lower():
			continue
		seen_alert_keys.add((r["item_code"], r["warehouse"]))
		alert_rows.append({**r, "alerts": r_alerts})

	# Bổ sung mã cần nhập thêm nếu chưa nằm trong snap
	if alert_filter in ("all", "reorder") and (not warehouse or warehouse == central_wh):
		for code, r_it in reorder_map.items():
			if (code, central_wh) in seen_alert_keys:
				continue
			if q and q not in code.lower() and q not in (r_it.get("item_name") or "").lower():
				continue
			alert_rows.append(
				{
					"item_code": code,
					"item_name": r_it.get("item_name") or code,
					"item_group": r_it.get("item_group") or "",
					"warehouse": central_wh,
					"store_name": "Kho trung tâm MODAURA",
					"actual_qty": flt(r_it.get("current_stock")),
					"valuation_rate": round(flt(r_it.get("rate"))),
					"stock_value": round(flt(r_it.get("current_stock")) * flt(r_it.get("rate"))),
					"idle_days": 0,
					"alerts": [{"code": "reorder", "label": f"Đề xuất nhập +{r_it.get('suggested_qty'):g}", "tone": "info"}],
				}
			)

	# 3. Số lượng phiếu nhập, xuất, điều chuyển trong kỳ
	receipt_count = frappe.db.count(
		"Purchase Receipt",
		{"docstatus": 1, "posting_date": ["between", [start, end]]},
	)
	issue_se_count = frappe.db.count(
		"Stock Entry",
		{"docstatus": 1, "stock_entry_type": "Material Issue", "posting_date": ["between", [start, end]]},
	)
	dn_count = frappe.db.count(
		"Delivery Note",
		{"docstatus": 1, "posting_date": ["between", [start, end]]},
	)
	transfer_count = frappe.db.count(
		"Stock Entry",
		{"docstatus": 1, "stock_entry_type": "Material Transfer", "posting_date": ["between", [start, end]]},
	)

	# 4. Biểu đồ Nhập - Xuất - Tồn theo ngày từ Stock Ledger Entry
	sle_params = {"start": start, "end": end, "whs": tuple(target_whs) if target_whs else ("__none__",)}
	item_clause = ""
	if item_code:
		sle_params["item_code"] = item_code
		item_clause = " AND item_code = %(item_code)s"

	open_row = frappe.db.sql(
		f"""
		SELECT COALESCE(SUM(actual_qty), 0) AS qty
		FROM `tabStock Ledger Entry`
		WHERE is_cancelled = 0 AND posting_date < %(start)s
			AND warehouse IN %(whs)s
			{item_clause}
		""",
		sle_params,
		as_dict=True,
	)
	running_balance = flt(open_row[0].qty) if open_row else 0.0

	daily_sle = frappe.db.sql(
		f"""
		SELECT posting_date,
			COALESCE(SUM(CASE WHEN actual_qty > 0 THEN actual_qty ELSE 0 END), 0) AS qty_in,
			COALESCE(SUM(CASE WHEN actual_qty < 0 THEN ABS(actual_qty) ELSE 0 END), 0) AS qty_out,
			COALESCE(SUM(actual_qty), 0) AS net_qty
		FROM `tabStock Ledger Entry`
		WHERE is_cancelled = 0
			AND posting_date BETWEEN %(start)s AND %(end)s
			AND warehouse IN %(whs)s
			{item_clause}
		GROUP BY posting_date
		ORDER BY posting_date ASC
		""",
		sle_params,
		as_dict=True,
	)
	sle_by_date = {str(r.posting_date): r for r in daily_sle}
	in_out_trend = {"labels": [], "qty_in": [], "qty_out": [], "ending_qty": []}
	span = max(1, (end - start).days + 1)
	step_days = 1 if span <= 35 else max(1, math.ceil(span / 31))
	cur_d = start
	while cur_d <= end:
		iso = str(cur_d)
		rec = sle_by_date.get(iso)
		qin = round(flt(rec.qty_in), 2) if rec else 0.0
		qout = round(flt(rec.qty_out), 2) if rec else 0.0
		if rec:
			running_balance += flt(rec.net_qty)
		in_out_trend["labels"].append(iso)
		in_out_trend["qty_in"].append(qin)
		in_out_trend["qty_out"].append(qout)
		in_out_trend["ending_qty"].append(round(running_balance, 2))
		cur_d = add_days(cur_d, step_days)

	# 5. Đơn nhập hàng (Purchase Order) & trạng thái nhận hàng
	purchase_orders = [
		{
			"name": po.name,
			"supplier_name": po.supplier_name or po.supplier,
			"transaction_date": formatdate(po.transaction_date) if po.transaction_date else "",
			"schedule_date": formatdate(po.schedule_date) if po.schedule_date else "",
			"per_received": round(flt(po.per_received), 1),
			"status": "Đã nhận đủ" if flt(po.per_received) >= 99.9 else ("Nhận một phần" if flt(po.per_received) > 0 else "Chờ nhận hàng"),
			"grand_total": round(flt(po.grand_total)),
		}
		for po in frappe.get_all(
			"Purchase Order",
			filters={"docstatus": 1},
			fields=["name", "supplier", "supplier_name", "transaction_date", "schedule_date", "per_received", "grand_total", "status"],
			order_by="transaction_date desc, creation desc",
			limit_page_length=25,
		)
	]

	# 6. Yêu cầu điều chuyển giữa các kho (Material Request Material Transfer + Transfer Plan)
	transfer_requests = []
	for mr in frappe.get_all(
		"Material Request",
		filters={"material_request_type": "Material Transfer", "docstatus": ["<", 2]},
		fields=["name", "transaction_date", "schedule_date", "set_from_warehouse", "set_warehouse", "status", "per_ordered", "docstatus"],
		order_by="creation desc",
		limit_page_length=20,
	):
		mr_items = frappe.get_all("Material Request Item", filters={"parent": mr.name}, fields=["qty"])
		transfer_requests.append(
			{
				"name": mr.name,
				"source_type": "Yêu cầu từ chi nhánh",
				"posting_date": formatdate(mr.transaction_date) if mr.transaction_date else "",
				"from_wh": wh_labels.get(mr.set_from_warehouse, mr.set_from_warehouse or central_wh),
				"to_wh": wh_labels.get(mr.set_warehouse, mr.set_warehouse or ""),
				"total_qty": round(sum(flt(r.qty) for r in mr_items), 2),
				"status": "Đã chuyển" if flt(mr.per_ordered) >= 99.9 else ("Chờ xuất chuyển" if mr.docstatus == 1 else "Nháp"),
			}
		)
	for tp in frappe.get_all(
		"Transfer Plan",
		filters={"docstatus": ["<", 2]},
		fields=["name", "posting_date", "central_warehouse", "stock_entry", "docstatus"],
		order_by="creation desc",
		limit_page_length=20,
	):
		tp_items = frappe.get_all("Transfer Plan Item", filters={"parent": tp.name}, fields=["transfer_qty"])
		transfer_requests.append(
			{
				"name": tp.name,
				"source_type": "Kế hoạch chia hàng",
				"posting_date": formatdate(tp.posting_date) if tp.posting_date else "",
				"from_wh": wh_labels.get(tp.central_warehouse, tp.central_warehouse or ""),
				"to_wh": "3 chi nhánh",
				"total_qty": round(sum(flt(r.transfer_qty) for r in tp_items), 2),
				"status": "Đã chia hàng" if tp.docstatus == 1 else "Nháp",
			}
		)

	# 7. Cảnh báo chênh lệch kiểm kê (Stock Reconciliation + Stock Entry kiểm kê)
	audit_variances = []
	for sr in frappe.get_all(
		"Stock Reconciliation",
		filters={"docstatus": 1, "posting_date": ["between", [start, end]]},
		fields=["name", "posting_date", "expense_account", "difference_amount"],
		order_by="posting_date desc, creation desc",
		limit_page_length=20,
	):
		audit_variances.append(
			{
				"name": sr.name,
				"posting_date": formatdate(sr.posting_date) if sr.posting_date else "",
				"warehouse": "Kiểm kê tổng hợp",
				"variance_qty": 0,
				"difference_amount": round(flt(sr.difference_amount)),
				"remarks": f"Chênh lệch kiểm kê giá trị {round(flt(sr.difference_amount)):,} đ",
			}
		)
	for se in frappe.get_all(
		"Stock Entry",
		filters={
			"docstatus": 1,
			"stock_entry_type": ["in", ["Material Receipt", "Material Issue"]],
			"posting_date": ["between", [start, end]],
			"remarks": ["like", "%Kiểm kê%"],
		},
		fields=["name", "posting_date", "stock_entry_type", "from_warehouse", "to_warehouse", "remarks"],
		order_by="posting_date desc, creation desc",
		limit_page_length=25,
	):
		se_items = frappe.get_all("Stock Entry Detail", filters={"parent": se.name}, fields=["qty", "amount"])
		qty_sum = sum(flt(i.qty) for i in se_items)
		amt_sum = sum(flt(i.amount) for i in se_items)
		is_gain = se.stock_entry_type == "Material Receipt"
		wh_code = se.to_warehouse if is_gain else se.from_warehouse
		audit_variances.append(
			{
				"name": se.name,
				"posting_date": formatdate(se.posting_date) if se.posting_date else "",
				"warehouse": wh_labels.get(wh_code, wh_code or ""),
				"variance_qty": round(qty_sum if is_gain else -qty_sum, 2),
				"difference_amount": round(amt_sum if is_gain else -amt_sum),
				"remarks": se.remarks or ("Thừa kiểm kê" if is_gain else "Thiếu kiểm kê"),
			}
		)

	items_filter = frappe.get_all(
		"Item",
		filters={"disabled": 0, "has_variants": 0, "is_stock_item": 1},
		fields=["name", "item_name"],
		order_by="item_name asc",
		limit_page_length=200,
	)

	pending_mr_count = sum(1 for t in transfer_requests if t.get("status") == "Chờ xuất chuyển")
	pending_returns_count = 0
	if frappe.db.exists("DocType", "Return Request"):
		if central_wh:
			pending_returns_count = cint(
				frappe.db.sql(
					"""
					SELECT COUNT(*)
					FROM `tabReturn Request`
					WHERE request_type = 'Trả hàng hoàn tiền'
					  AND status = 'Chờ nhận hàng hoàn'
					  AND (return_method = 'Gửi vận chuyển về kho' OR return_warehouse = %s)
					""",
					(central_wh,),
				)[0][0]
			)
		else:
			pending_returns_count = cint(
				frappe.db.count("Return Request", {"request_type": "Trả hàng hoàn tiền", "status": "Chờ nhận hàng hoàn"})
			)

	return {
		"period": {"preset": preset, "from_date": str(start), "to_date": str(end)},
		"warehouses": warehouse_options,
		"items_filter": items_filter,
		"kpis": {
			"total_qty": snap["summary"]["total_qty"],
			"total_value": snap["summary"]["total_value"],
			"low_stock_count": snap["summary"]["low_stock"],
			"out_of_stock_count": snap["summary"]["out_of_stock"],
			"slow_moving_count": snap["summary"]["slow_moving"],
			"reorder_needed_count": len(reorder_list),
			"receipt_count": receipt_count,
			"issue_count": issue_se_count + dn_count,
			"transfer_count": transfer_count,
			"audit_variance_count": len(audit_variances),
			"pending_mr_count": pending_mr_count,
			"pending_returns_count": pending_returns_count,
		},
		"by_warehouse": by_warehouse,
		"in_out_trend": in_out_trend,
		"alerts_table": _paginate(alert_rows, page=page, page_size=page_size),
		"purchase_orders": purchase_orders,
		"transfer_requests": transfer_requests,
		"audit_variances": audit_variances,
	}


# ===========================================================================
# 2. DASHBOARD QUẢN LÝ ĐIỂM BÁN LẺ (Store Manager)
# ===========================================================================
def _require_store_manager_role():
	roles = set(frappe.get_roles())
	if frappe.session.user != "Administrator" and not roles.intersection({"System Manager", ROLE_STORE_MANAGER}):
		frappe.throw("Chỉ Quản lý điểm bán lẻ hoặc Quản trị hệ thống mới có quyền xem Dashboard này.", frappe.PermissionError)


@frappe.whitelist()
def get_store_manager_dashboard(
	preset="last_30",
	from_date=None,
	to_date=None,
	store=None,
	search="",
	channel="all",
	page=1,
	page_size=15,
):
	"""Dashboard Quản lý điểm bán lẻ: khóa chặt dữ liệu trong phạm vi chi nhánh được phân quyền."""
	_require_store_manager_role()
	scope = get_role_store_scope()
	allowed_stores = scope["allowed_stores"]
	if not allowed_stores:
		frappe.throw("Tài khoản của bạn chưa được gán quản lý chi nhánh nào.", frappe.PermissionError)

	allowed_ids = [s.name for s in allowed_stores]
	if store and store not in allowed_ids:
		frappe.throw("Bạn không có quyền xem dữ liệu chi nhánh ngoài phạm vi phân công.", frappe.PermissionError)

	selected_store_id = store or allowed_ids[0]
	selected_store = next((s for s in allowed_stores if s.name == selected_store_id), allowed_stores[0])
	store_wh = selected_store.warehouse
	warehouses = [store_wh] if store_wh else []
	wh_to_store = {store_wh: (selected_store.name, selected_store.store_name or selected_store.name)} if store_wh else {}
	start, end, _, _ = resolve_date_range(preset, from_date, to_date)

	lines, inv_meta = _fetch_sales_lines(start, end, warehouses=warehouses)
	kpis = _compute_period_metrics(lines, inv_meta, start, end, warehouses=warehouses)
	trend = _build_trend_series(lines, start, end, {"allowed_stores": [selected_store], "central_warehouse": ""}, wh_to_store)
	pos_rev = round(sum(flt(x) for x in trend.get("pos") or ()))
	web_rev = round(sum(flt(x) for x in trend.get("web") or ()))

	# Mục tiêu kinh doanh chi nhánh từ Retail Store.omni_monthly_target
	monthly_target = flt(selected_store.get("omni_monthly_target"))
	span_days = max(1, (end - start).days + 1)
	period_target = round(monthly_target * (span_days / 30.0)) if monthly_target > 0 else 0
	target_pct = round((flt(kpis["net_revenue"]) / period_target * 100.0), 1) if period_target > 0 else None

	# Tồn kho chi nhánh
	inv = _build_inventory_snapshot(warehouses=warehouses, wh_to_store=wh_to_store)

	# COD & Giao hàng trong chi nhánh
	cod_cf = _build_cod_and_cashflow(start, end, warehouses=warehouses)
	deliv_rows = frappe.db.sql(
		"""
		SELECT COALESCE(NULLIF(omni_status, ''), 'Chờ xử lý') AS status, COUNT(*) AS cnt
		FROM `tabSales Order`
		WHERE docstatus = 1 AND omni_is_online = 1
			AND (omni_assigned_store = %(st)s OR omni_pickup_store = %(st)s OR set_warehouse = %(wh)s)
			AND transaction_date BETWEEN %(start)s AND %(end)s
		GROUP BY status
		""",
		{"st": selected_store.name, "wh": store_wh or "", "start": start, "end": end},
		as_dict=True,
	)

	# Ca làm việc (POS Opening / Closing Entry)
	pos_profiles = frappe.get_all("POS Profile", filters={"warehouse": store_wh}, pluck="name") if store_wh else []
	shifts = []
	if pos_profiles:
		openings = frappe.get_all(
			"POS Opening Entry",
			filters={"pos_profile": ["in", pos_profiles], "docstatus": 1, "period_start_date": ["between", [str(start), str(end) + " 23:59:59"]]},
			fields=["name", "user", "pos_profile", "period_start_date", "status", "pos_closing_entry"],
			order_by="period_start_date desc",
			limit_page_length=30,
		)
		closing_names = [o.pos_closing_entry for o in openings if o.pos_closing_entry]
		closing_map = {}
		if closing_names:
			for c in frappe.get_all(
				"POS Closing Entry",
				filters={"name": ["in", closing_names]},
				fields=["name", "grand_total", "net_total"],
			):
				closing_map[c.name] = c
		for o in openings:
			cl = closing_map.get(o.pos_closing_entry)
			inv_rows = frappe.db.sql(
				"""
				SELECT COUNT(*) AS cnt, COALESCE(SUM(grand_total), 0) AS tot
				FROM `tabPOS Invoice`
				WHERE docstatus = 1 AND pos_profile = %s AND owner = %s AND posting_date = %s
				""",
				(o.pos_profile, o.user, str(o.period_start_date)[:10]),
				as_dict=True,
			)
			cnt = cint(inv_rows[0].cnt) if inv_rows else 0
			tot = flt(cl.grand_total) if cl else (flt(inv_rows[0].tot) if inv_rows else 0.0)
			shifts.append(
				{
					"name": o.name,
					"user": o.user,
					"user_name": frappe.utils.get_fullname(o.user) or o.user,
					"pos_profile": o.pos_profile,
					"period_start_date": str(o.period_start_date)[:16],
					"status": "Đang mở ca" if o.status == "Open" else "Đã chốt ca",
					"invoice_count": cnt,
					"grand_total": round(tot),
				}
			)

	# Hiệu suất nhân viên chi nhánh
	staff_map = {}
	for row in frappe.db.sql(
		"""
		SELECT owner AS user, COUNT(*) AS cnt, COALESCE(SUM(net_total), 0) AS rev
		FROM `tabPOS Invoice`
		WHERE docstatus = 1 AND is_return = 0 AND set_warehouse = %s AND posting_date BETWEEN %s AND %s
		GROUP BY owner
		""",
		(store_wh or "", start, end),
		as_dict=True,
	):
		b = staff_map.setdefault(row.user, {"user": row.user, "pos_orders": 0, "online_orders": 0, "revenue": 0.0})
		b["pos_orders"] += cint(row.cnt)
		b["revenue"] += flt(row.rev)

	for row in frappe.db.sql(
		"""
		SELECT COALESCE(NULLIF(omni_handled_by, ''), owner) AS user, COUNT(*) AS cnt,
			COALESCE(SUM(COALESCE(NULLIF(rounded_total, 0), grand_total)), 0) AS rev
		FROM `tabSales Order`
		WHERE docstatus = 1 AND omni_is_online = 1 AND omni_status NOT IN ('Đã hủy', 'Đã trả hàng')
			AND (omni_assigned_store = %s OR omni_pickup_store = %s OR set_warehouse = %s)
			AND transaction_date BETWEEN %s AND %s
		GROUP BY COALESCE(NULLIF(omni_handled_by, ''), owner)
		""",
		(selected_store.name, selected_store.name, store_wh or "", start, end),
		as_dict=True,
	):
		b = staff_map.setdefault(row.user, {"user": row.user, "pos_orders": 0, "online_orders": 0, "revenue": 0.0})
		b["online_orders"] += cint(row.cnt)
		b["revenue"] += flt(row.rev)

	staff_perf = []
	for u, b in staff_map.items():
		tot_ord = b["pos_orders"] + b["online_orders"]
		rev_amt = round(b["revenue"])
		staff_perf.append(
			{
				"user": u,
				"full_name": frappe.utils.get_fullname(u) or u,
				"pos_orders": b["pos_orders"],
				"online_orders": b["online_orders"],
				"total_orders": tot_ord,
				"revenue": rev_amt,
				"aov": round(rev_amt / tot_ord) if tot_ord > 0 else 0,
			}
		)
	staff_perf.sort(key=lambda x: x["revenue"], reverse=True)

	# Đơn hàng tại cửa hàng & Online phân về chi nhánh (phân trang)
	q = (search or "").strip().lower()
	orders = []
	if channel in ("all", "pos") and store_wh:
		for pi in frappe.get_all(
			"POS Invoice",
			filters={"docstatus": 1, "set_warehouse": store_wh, "posting_date": ["between", [start, end]]},
			fields=["name", "posting_date", "customer_name", "owner", "grand_total", "rounded_total", "is_return"],
			order_by="posting_date desc, creation desc",
			limit_page_length=200,
		):
			if q and q not in pi.name.lower() and q not in (pi.customer_name or "").lower():
				continue
			orders.append(
				{
					"name": pi.name,
					"channel": "Tại quầy (POS)",
					"date": str(pi.posting_date),
					"customer_name": pi.customer_name,
					"staff_name": frappe.utils.get_fullname(pi.owner) or pi.owner,
					"status": "Trả hàng" if cint(pi.is_return) else "Hoàn tất",
					"grand_total": round(flt(pi.rounded_total or pi.grand_total)),
				}
			)
	if channel in ("all", "online"):
		for so in frappe.db.sql(
			"""
			SELECT name, transaction_date, customer_name, omni_status, omni_delivery_method,
				COALESCE(NULLIF(omni_handled_by, ''), owner) AS handler, grand_total, rounded_total
			FROM `tabSales Order`
			WHERE docstatus = 1 AND omni_is_online = 1
				AND (omni_assigned_store = %s OR omni_pickup_store = %s OR set_warehouse = %s)
				AND transaction_date BETWEEN %s AND %s
			ORDER BY transaction_date DESC, creation DESC
			LIMIT 200
			""",
			(selected_store.name, selected_store.name, store_wh or "", start, end),
			as_dict=True,
		):
			if q and q not in so.name.lower() and q not in (so.customer_name or "").lower():
				continue
			orders.append(
				{
					"name": so.name,
					"channel": f"Online ({so.omni_delivery_method or DELIVERY_HOME})",
					"date": str(so.transaction_date),
					"customer_name": so.customer_name,
					"staff_name": frappe.utils.get_fullname(so.handler) or so.handler,
					"status": so.omni_status or "Chờ xử lý",
					"grand_total": round(flt(so.rounded_total or so.grand_total)),
				}
			)
	orders.sort(key=lambda r: (r["date"], r["name"]), reverse=True)

	# Yêu cầu bổ sung / điều chuyển của chi nhánh
	rep_requests = []
	if store_wh:
		for mr in frappe.get_all(
			"Material Request",
			filters={"material_request_type": "Material Transfer", "set_warehouse": store_wh, "docstatus": ["<", 2]},
			fields=["name", "transaction_date", "schedule_date", "status", "per_ordered", "docstatus"],
			order_by="creation desc",
			limit_page_length=25,
		):
			mr_items = frappe.get_all("Material Request Item", filters={"parent": mr.name}, fields=["item_code", "qty"])
			rep_requests.append(
				{
					"name": mr.name,
					"posting_date": formatdate(mr.transaction_date) if mr.transaction_date else "",
					"item_count": len(mr_items),
					"total_qty": round(sum(flt(i.qty) for i in mr_items), 2),
					"status": "Đã điều chuyển" if flt(mr.per_ordered) >= 99.9 else ("Đã gửi kho tổng" if mr.docstatus == 1 else "Nháp"),
				}
			)

	quick_items = frappe.get_all(
		"Item",
		filters={"disabled": 0, "has_variants": 0, "is_stock_item": 1},
		fields=["name", "item_name"],
		order_by="item_name asc",
		limit_page_length=150,
	)

	return {
		"period": {"preset": preset, "from_date": str(start), "to_date": str(end)},
		"scope_stores": [
			{"name": s.name, "store_name": s.store_name or s.name, "warehouse": s.warehouse, "monthly_target": flt(s.get("omni_monthly_target"))}
			for s in allowed_stores
		],
		"selected_store": {
			"name": selected_store.name,
			"store_name": selected_store.store_name or selected_store.name,
			"warehouse": store_wh,
			"monthly_target": monthly_target,
		},
		"kpis": {
			"net_revenue": kpis["net_revenue"],
			"gross_profit": kpis["gross_profit"],
			"profit_margin": kpis["profit_margin"],
			"total_orders": kpis["total_orders"],
			"aov": kpis["aov"],
			"pos_revenue": pos_rev,
			"web_revenue": web_rev,
			"stock_qty": inv["summary"]["total_qty"],
			"stock_value": inv["summary"]["total_value"],
			"low_stock_count": inv["summary"]["low_stock"] + inv["summary"]["out_of_stock"],
			"cod_held": cod_cf["cod_held_by_shipper"] + cod_cf["cod_pending_verification"],
			"cod_remitted": cod_cf["cod_remitted_confirmed"],
			"monthly_target": round(monthly_target),
			"period_target": period_target,
			"target_achievement_pct": target_pct,
		},
		"trend": trend,
		"shifts": shifts,
		"staff_performance": staff_perf,
		"store_orders": _paginate(orders, page=page, page_size=page_size),
		"store_inventory": inv,
		"replenishment_requests": rep_requests,
		"quick_items": quick_items,
		"delivery_cod": {
			"by_status": deliv_rows,
			"cod_held": cod_cf["cod_held_by_shipper"] + cod_cf["cod_pending_verification"],
			"cod_remitted": cod_cf["cod_remitted_confirmed"],
		},
	}


@frappe.whitelist()
def update_store_target(store_name, monthly_target):
	_require_store_manager_role()
	scope = get_role_store_scope()
	if store_name not in [s.name for s in scope["allowed_stores"]]:
		frappe.throw("Bạn không có quyền đặt mục tiêu cho chi nhánh này.", frappe.PermissionError)
	target = max(0.0, flt(monthly_target))
	frappe.db.set_value("Retail Store", store_name, "omni_monthly_target", target)
	return {"store_name": store_name, "monthly_target": round(target)}


@frappe.whitelist()
def create_store_replenishment_request(store_name, items, note=None):
	"""Tạo & submit Material Request (Material Transfer) từ chi nhánh gửi về Kho tổng."""
	_require_store_manager_role()
	scope = get_role_store_scope()
	st = next((s for s in scope["allowed_stores"] if s.name == store_name), None)
	if not st or not st.warehouse:
		frappe.throw("Bạn không có quyền tạo yêu cầu bổ sung cho chi nhánh này.", frappe.PermissionError)

	if isinstance(items, str):
		items = json.loads(items or "[]")
	clean = [r for r in (items or []) if r.get("item_code") and flt(r.get("qty")) > 0]
	if not clean:
		frappe.throw("Vui lòng chọn ít nhất 1 sản phẩm có số lượng lớn hơn 0.")

	central_wh = frappe.db.get_single_value("Omni Retail Settings", "central_warehouse")
	company = frappe.db.get_value("Warehouse", st.warehouse, "company") or "ClothShop"
	sched = add_days(nowdate(), 2)
	mr_items = []
	for r in clean:
		it = frappe.get_cached_doc("Item", r["item_code"])
		mr_items.append(
			{
				"item_code": it.name,
				"qty": flt(r["qty"]),
				"uom": it.stock_uom,
				"stock_uom": it.stock_uom,
				"conversion_factor": 1,
				"schedule_date": sched,
				"from_warehouse": central_wh,
				"warehouse": st.warehouse,
			}
		)

	mr = frappe.get_doc(
		{
			"doctype": "Material Request",
			"material_request_type": "Material Transfer",
			"company": company,
			"transaction_date": nowdate(),
			"schedule_date": sched,
			"set_from_warehouse": central_wh,
			"set_warehouse": st.warehouse,
			"title": (note or f"Yêu cầu bổ sung hàng cho {st.store_name or st.name}").strip(),
			"items": mr_items,
		}
	)
	mr.flags.ignore_permissions = True
	mr.insert()
	mr.submit()
	return {"name": mr.name, "status": mr.status, "total_qty": sum(flt(r["qty"]) for r in clean)}


# ===========================================================================
# 3. DASHBOARD BÁN HÀNG (Sales Dashboard)
# ===========================================================================
def _require_sales_role():
	roles = set(frappe.get_roles())
	allowed = {"System Manager", ROLE_STORE_MANAGER, ROLE_SALES_STAFF}
	if frappe.session.user != "Administrator" and not roles.intersection(allowed):
		frappe.throw("Bạn không có quyền xem Dashboard Bán hàng.", frappe.PermissionError)


@frappe.whitelist()
def get_sales_dashboard(
	preset="last_30",
	from_date=None,
	to_date=None,
	store=None,
	staff=None,
	channel="all",
	status_filter="all",
	search="",
	page=1,
	page_size=15,
):
	"""Dashboard Bán hàng: đơn mới/đang xử lý/hoàn thành/hủy, POS & Online, top SP, nhân viên, khách hàng, khuyến mãi & thanh toán."""
	_require_sales_role()
	scope = get_role_store_scope()
	allowed_stores = scope["allowed_stores"]
	allowed_ids = [s.name for s in allowed_stores]
	if store and store not in allowed_ids:
		frappe.throw("Bạn không có quyền xem dữ liệu bán hàng của chi nhánh khác.", frappe.PermissionError)

	wh_to_store, store_to_wh = _scope_maps(scope)
	selected_whs = scope["allowed_warehouses"]
	if store:
		mapped = store_to_wh.get(store)
		selected_whs = [mapped] if mapped else []
	elif scope["is_restricted"] and not selected_whs:
		selected_whs = []

	start, end, _, _ = resolve_date_range(preset, from_date, to_date)
	q = (search or "").strip().lower()

	# 1. Lấy danh sách đơn thực tế từ Sales Order (Online) và POS Invoice (POS)
	raw_orders = []
	staff_stats = {}
	pending_payments = []
	counts = {"new": 0, "processing": 0, "completed": 0, "cancelled": 0}
	pos_rev_sum = 0.0
	web_rev_sum = 0.0

	if selected_whs is None or selected_whs:
		wh_sql = f"AND COALESCE(NULLIF(so.set_warehouse, ''), '') IN ({', '.join(['%s'] * len(selected_whs))})" if selected_whs is not None else ""
		wh_params = tuple(selected_whs) if selected_whs is not None else ()

		# Online Sales Orders
		if channel in ("all", "online"):
			so_rows = frappe.db.sql(
				f"""
				SELECT so.name, so.transaction_date, so.customer, so.customer_name,
					so.set_warehouse, so.omni_assigned_store, so.omni_pickup_store,
					so.omni_status, so.omni_delivery_method, so.omni_payment_method,
					so.omni_payment_confirmed, so.omni_cod_remitted,
					COALESCE(NULLIF(so.omni_handled_by, ''), so.owner) AS staff_user,
					COALESCE(NULLIF(so.rounded_total, 0), so.grand_total) AS amount
				FROM `tabSales Order` so
				WHERE so.docstatus = 1 AND so.omni_is_online = 1
					AND so.transaction_date BETWEEN %s AND %s
					{wh_sql}
				ORDER BY so.transaction_date DESC, so.creation DESC
				LIMIT 400
				""",
				(start, end) + wh_params,
				as_dict=True,
			)
			for so in so_rows:
				if staff and so.staff_user != staff:
					continue
				st_cat = "processing"
				if so.omni_status == PENDING:
					st_cat = "new"
				elif so.omni_status == DONE:
					st_cat = "completed"
				elif so.omni_status in (CANCELLED, RETURNED):
					st_cat = "cancelled"
				counts[st_cat] += 1

				amt = flt(so.amount)
				if st_cat != "cancelled":
					web_rev_sum += amt
					sb = staff_stats.setdefault(so.staff_user, {"user": so.staff_user, "pos_orders": 0, "online_orders": 0, "revenue": 0.0})
					sb["online_orders"] += 1
					sb["revenue"] += amt

				st_label = so.omni_assigned_store or so.omni_pickup_store or wh_to_store.get(so.set_warehouse, ("", so.set_warehouse or "Chưa chia"))[1]
				is_unpaid = (
					st_cat != "cancelled"
					and (
						(so.omni_payment_method == PAY_TRANSFER and not cint(so.omni_payment_confirmed))
						or (so.omni_payment_method == PAY_COD and not cint(so.omni_cod_remitted) and so.omni_status == DONE)
						or so.omni_status == PENDING
					)
				)
				if is_unpaid:
					pending_payments.append(
						{
							"name": so.name,
							"date": str(so.transaction_date),
							"customer_name": so.customer_name or so.customer,
							"store_name": st_label,
							"payment_method": so.omni_payment_method or "",
							"status": so.omni_status or PENDING,
							"amount": round(amt),
							"note": "Chờ xác nhận đơn" if so.omni_status == PENDING else ("Chờ thanh toán chuyển khoản" if so.omni_payment_method == PAY_TRANSFER else "COD chờ shipper nộp"),
						}
					)

				if status_filter != "all" and status_filter != st_cat:
					continue
				if q and q not in so.name.lower() and q not in (so.customer_name or "").lower():
					continue
				raw_orders.append(
					{
						"name": so.name,
						"channel": "Online",
						"date": str(so.transaction_date),
						"customer": so.customer,
						"customer_name": so.customer_name or so.customer,
						"store_name": st_label,
						"staff_user": so.staff_user,
						"staff_name": frappe.utils.get_fullname(so.staff_user) or so.staff_user,
						"payment_method": so.omni_payment_method or "",
						"payment_confirmed": cint(so.omni_payment_confirmed),
						"status": so.omni_status or PENDING,
						"status_category": st_cat,
						"grand_total": round(amt),
					}
				)

		# POS Invoices
		if channel in ("all", "pos"):
			pi_wh_sql = f"AND COALESCE(NULLIF(pi.set_warehouse, ''), '') IN ({', '.join(['%s'] * len(selected_whs))})" if selected_whs is not None else ""
			pi_rows = frappe.db.sql(
				f"""
				SELECT pi.name, pi.posting_date, pi.customer, pi.customer_name,
					pi.set_warehouse, pi.pos_profile, pi.owner AS staff_user,
					pi.is_return, COALESCE(NULLIF(pi.rounded_total, 0), pi.grand_total) AS amount,
					pi.omni_applied_promo_label
				FROM `tabPOS Invoice` pi
				WHERE pi.docstatus = 1
					AND pi.posting_date BETWEEN %s AND %s
					{pi_wh_sql}
				ORDER BY pi.posting_date DESC, pi.creation DESC
				LIMIT 400
				""",
				(start, end) + wh_params,
				as_dict=True,
			)
			for pi in pi_rows:
				if staff and pi.staff_user != staff:
					continue
				is_ret = cint(pi.is_return)
				st_cat = "cancelled" if is_ret else "completed"
				counts[st_cat] += 1
				amt = flt(pi.amount)
				pos_rev_sum += amt
				if not is_ret:
					sb = staff_stats.setdefault(pi.staff_user, {"user": pi.staff_user, "pos_orders": 0, "online_orders": 0, "revenue": 0.0})
					sb["pos_orders"] += 1
					sb["revenue"] += amt

				st_label = wh_to_store.get(pi.set_warehouse, ("", pi.pos_profile or pi.set_warehouse or ""))[1]
				if status_filter != "all" and status_filter != st_cat:
					continue
				if q and q not in pi.name.lower() and q not in (pi.customer_name or "").lower():
					continue
				raw_orders.append(
					{
						"name": pi.name,
						"channel": "POS",
						"date": str(pi.posting_date),
						"customer": pi.customer,
						"customer_name": pi.customer_name or pi.customer,
						"store_name": st_label,
						"staff_user": pi.staff_user,
						"staff_name": frappe.utils.get_fullname(pi.staff_user) or pi.staff_user,
						"payment_method": pi.omni_applied_promo_label or "Tại quầy",
						"payment_confirmed": 1,
						"status": "Hoàn trả POS" if is_ret else "Hoàn tất",
						"status_category": st_cat,
						"grand_total": round(amt),
					}
				)

	raw_orders.sort(key=lambda r: (r["date"], r["name"]), reverse=True)

	# 2. Xu hướng bán hàng & Top sản phẩm theo đúng phạm vi
	lines, inv_meta = _fetch_sales_lines(start, end, warehouses=selected_whs)
	kpis = _compute_period_metrics(lines, inv_meta, start, end, warehouses=selected_whs)
	trend = _build_trend_series(lines, start, end, scope, wh_to_store)
	top_products = sorted(
		_build_product_analysis(lines, wh_to_store, sort_by="revenue"),
		key=lambda r: (r["revenue"], r["sold_qty"]),
		reverse=True,
	)[:10]

	# 3. Hiệu quả nhân viên
	staff_performance = []
	for u, b in staff_stats.items():
		tot = b["pos_orders"] + b["online_orders"]
		rev = round(b["revenue"])
		staff_performance.append(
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
	staff_performance.sort(key=lambda x: x["revenue"], reverse=True)

	# 4. Khách hàng trong phạm vi bán hàng
	cust_agg = {}
	if selected_whs is None or selected_whs:
		wh_cond = f"AND COALESCE(NULLIF(set_warehouse, ''), '') IN ({', '.join(['%s'] * len(selected_whs))})" if selected_whs is not None else ""
		wh_p = tuple(selected_whs) if selected_whs is not None else ()
		for row in frappe.db.sql(
			f"""
			SELECT customer, COUNT(*) AS cnt, COALESCE(SUM(grand_total), 0) AS spent
			FROM `tabPOS Invoice`
			WHERE docstatus = 1 AND is_return = 0 {wh_cond}
			GROUP BY customer
			""",
			wh_p,
			as_dict=True,
		):
			c = cust_agg.setdefault(row.customer, {"orders": 0, "spent": 0.0})
			c["orders"] += cint(row.cnt)
			c["spent"] += flt(row.spent)
		for row in frappe.db.sql(
			f"""
			SELECT customer, COUNT(*) AS cnt, COALESCE(SUM(COALESCE(NULLIF(rounded_total, 0), grand_total)), 0) AS spent
			FROM `tabSales Order`
			WHERE docstatus = 1 AND omni_is_online = 1 AND omni_status NOT IN ('Đã hủy', 'Đã trả hàng') {wh_cond}
			GROUP BY customer
			""",
			wh_p,
			as_dict=True,
		):
			c = cust_agg.setdefault(row.customer, {"orders": 0, "spent": 0.0})
			c["orders"] += cint(row.cnt)
			c["spent"] += flt(row.spent)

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
		fields=["name", "customer_name", "mobile_no", "loyalty_program", "loyalty_program_tier"],
		order_by="customer_name asc",
		limit_page_length=300,
	):
		if c.name in internal_customers:
			continue
		if q and q not in (c.customer_name or "").lower() and q not in (c.mobile_no or "").lower():
			continue
		ag = cust_agg.get(c.name, {"orders": 0, "spent": 0.0})
		if scope["is_restricted"] and ag["orders"] == 0 and c.name != "Khách lẻ":
			continue
		customers.append(
			{
				"name": c.name,
				"customer_name": c.customer_name or c.name,
				"mobile_no": c.mobile_no or "",
				"loyalty_tier": c.loyalty_program_tier or ("Bạc" if c.loyalty_program else "Khách lẻ"),
				"loyalty_points": points_map.get(c.name, 0),
				"orders_count": ag["orders"],
				"total_spent": round(ag["spent"]),
			}
		)
	customers.sort(key=lambda r: r["total_spent"], reverse=True)

	# 5. Khuyến mãi, giảm giá
	promotions = {
		"pricing_rules": frappe.get_all(
			"Pricing Rule",
			filters={"disable": 0},
			fields=["name", "title", "discount_percentage", "discount_amount", "min_amt", "valid_from", "valid_upto"],
			order_by="modified desc",
			limit_page_length=30,
		),
		"coupons": frappe.get_all(
			"Coupon Code",
			fields=["name", "coupon_name", "coupon_code", "pricing_rule", "used", "maximum_use", "valid_upto"],
			order_by="modified desc",
			limit_page_length=30,
		),
	}

	total_orders_filtered = sum(counts.values())
	total_rev_filtered = round(pos_rev_sum + web_rev_sum)
	staff_options = [
		{"user": s["user"], "full_name": s["full_name"]}
		for s in staff_performance
	]

	return {
		"period": {"preset": preset, "from_date": str(start), "to_date": str(end)},
		"scope": {"is_admin": scope["is_admin"], "is_restricted": scope["is_restricted"]},
		"filter_options": {
			"stores": [{"value": s.name, "label": s.store_name or s.name} for s in allowed_stores],
			"staff_list": staff_options,
		},
		"kpis": {
			"total_orders": total_orders_filtered,
			"net_revenue": total_rev_filtered if (staff or channel != "all") else kpis["net_revenue"],
			"pos_revenue": round(pos_rev_sum),
			"online_revenue": round(web_rev_sum),
			"aov": round(total_rev_filtered / total_orders_filtered) if total_orders_filtered > 0 else 0,
			"status_new": counts["new"],
			"status_processing": counts["processing"],
			"status_completed": counts["completed"],
			"status_cancelled": counts["cancelled"],
			"pending_payment_count": len(pending_payments),
			"pending_payment_amount": sum(p["amount"] for p in pending_payments),
		},
		"trend": trend,
		"top_products": top_products,
		"orders": _paginate(raw_orders, page=page, page_size=page_size),
		"staff_performance": staff_performance,
		"customers": customers,
		"promotions": promotions,
		"pending_payments": pending_payments,
	}


@frappe.whitelist()
def get_customer_purchase_history(customer):
	"""Lịch sử mua hàng của 1 khách hàng (tôn trọng phạm vi chi nhánh)."""
	_require_sales_role()
	if not customer or not frappe.db.exists("Customer", customer):
		frappe.throw("Không tìm thấy khách hàng.")
	scope = get_role_store_scope()
	whs = scope["allowed_warehouses"]
	wh_clause = f"AND COALESCE(NULLIF(set_warehouse, ''), '') IN ({', '.join(['%s'] * len(whs))})" if whs is not None else ""
	wh_p = tuple(whs) if whs is not None else ()

	history = []
	for pi in frappe.db.sql(
		f"""
		SELECT name, posting_date, set_warehouse, grand_total, is_return
		FROM `tabPOS Invoice`
		WHERE docstatus = 1 AND customer = %s {wh_clause}
		ORDER BY posting_date DESC LIMIT 25
		""",
		(customer,) + wh_p,
		as_dict=True,
	):
		history.append(
			{
				"name": pi.name,
				"channel": "POS",
				"date": str(pi.posting_date),
				"status": "Trả hàng" if cint(pi.is_return) else "Hoàn tất",
				"grand_total": round(flt(pi.grand_total)),
			}
		)
	for so in frappe.db.sql(
		f"""
		SELECT name, transaction_date, omni_status, COALESCE(NULLIF(rounded_total, 0), grand_total) AS grand_total
		FROM `tabSales Order`
		WHERE docstatus = 1 AND omni_is_online = 1 AND customer = %s {wh_clause}
		ORDER BY transaction_date DESC LIMIT 25
		""",
		(customer,) + wh_p,
		as_dict=True,
	):
		history.append(
			{
				"name": so.name,
				"channel": "Online",
				"date": str(so.transaction_date),
				"status": so.omni_status or PENDING,
				"grand_total": round(flt(so.grand_total)),
			}
		)
	history.sort(key=lambda r: (r["date"], r["name"]), reverse=True)
	return {"customer": customer, "customer_name": frappe.db.get_value("Customer", customer, "customer_name"), "history": history}
