"""Phân hệ AI Đề xuất nhập hàng (AI Replenishment): kết hợp tồn thực, tốc độ tiêu thụ, PO đang về, mùa vụ và ngưỡng an toàn."""

import json
import math

import frappe
from frappe.utils import add_days, cint, flt, getdate, now_datetime, nowdate

from omni_retail.constants import ROLE_STORE_MANAGER
from omni_retail.forecasting import baseline, data, planner


def _require_replenishment_approver():
	roles = set(frappe.get_roles())
	if frappe.session.user != "Administrator" and not roles.intersection({"System Manager", ROLE_STORE_MANAGER}):
		frappe.throw("Chỉ Quản trị hệ thống hoặc Quản lý có thẩm quyền mới được phê duyệt tạo đơn nhập hàng.", frappe.PermissionError)


def _round_up_moq(qty, step):
	qty = max(0.0, flt(qty))
	if qty <= 0:
		return 0.0
	step = flt(step) or 5.0
	return float(math.ceil(qty / step) * step)


def _branch_stock_breakdown():
	"""Tải tồn khả dụng từng kho/chi nhánh cho mọi SKU."""
	central_wh = frappe.db.get_single_value("Omni Retail Settings", "central_warehouse") or ""
	wh_labels = {}
	if central_wh:
		wh_labels[central_wh] = "Kho trung tâm"
	stores = frappe.get_all("Retail Store", filters={"is_active": 1}, fields=["name", "store_name", "warehouse"])
	for st in stores:
		if st.warehouse:
			wh_labels[st.warehouse] = (st.store_name or st.name).replace("ClothShop ", "")

	by_item = {}
	for b in frappe.db.sql(
		"""
		SELECT b.item_code, b.warehouse,
			GREATEST(COALESCE(b.actual_qty, 0) - COALESCE(b.reserved_qty, 0), 0) AS avail_qty,
			COALESCE(b.actual_qty, 0) AS actual_qty,
			COALESCE(b.ordered_qty, 0) AS ordered_qty
		FROM `tabBin` b
		INNER JOIN `tabWarehouse` w ON w.name = b.warehouse AND w.is_group = 0 AND w.disabled = 0
		""",
		as_dict=True,
	):
		by_item.setdefault(b.item_code, []).append(
			{
				"warehouse": b.warehouse,
				"label": wh_labels.get(b.warehouse, b.warehouse),
				"store_name": next((st.name for st in stores if st.warehouse == b.warehouse), ""),
				"avail_qty": round(flt(b.avail_qty), 2),
				"actual_qty": round(flt(b.actual_qty), 2),
				"ordered_qty": round(flt(b.ordered_qty), 2),
			}
		)
	return central_wh, wh_labels, by_item


def build_replenishment_recommendations(store=None, supplier=None, priority=None, search="", include_all=0):
	"""Phân tích AI & thống kê nhu cầu nhập hàng cho từng SKU."""
	cfg = planner.get_config()
	today = getdate(nowdate())
	items, templates, horizon, *_rest = planner.build_forecast(cfg, today)
	events = data.upcoming_events(today, add_days(today, horizon))
	promotions = data.upcoming_promotions(today, add_days(today, horizon))
	central_wh, wh_labels, branch_map = _branch_stock_breakdown()

	# Lịch sử Plan AI gần nhất nếu đã chạy để hiển thị thêm hệ số điều chỉnh AI lưu trữ
	latest_ai_factors = {}
	latest_plan = frappe.db.get_value(
		"Purchase Plan", {"status": ["in", ["Chờ duyệt", "Đã tạo PO"]]}, "name", order_by="creation desc"
	)
	if latest_plan:
		for ppi in frappe.get_all(
			"Purchase Plan Item",
			filters={"parent": latest_plan},
			fields=["item_code", "ai_factor", "reason"],
		):
			latest_ai_factors[ppi.item_code] = {"ai_factor": flt(ppi.ai_factor) or 1.0, "reason": ppi.reason or ""}

	q = (search or "").strip().lower()
	store_filter_wh = None
	if store:
		if store == "__central__":
			store_filter_wh = central_wh
		else:
			store_filter_wh = frappe.db.get_value("Retail Store", store, "warehouse")

	recommendations = []
	insufficient_data_count = 0

	for code, it in items.items():
		sup = it.supplier or cfg.default_supplier or ""
		if supplier and sup != supplier:
			continue

		branches = branch_map.get(code, [])
		lowest_br = min(branches, key=lambda b: b["avail_qty"], default=None)
		lowest_label = lowest_br["label"] if lowest_br else "Kho trung tâm"
		if store_filter_wh:
			br = next((b for b in branches if b["warehouse"] == store_filter_wh), None)
			focus_stock = flt(br["avail_qty"]) if br else 0.0
			focus_wh = store_filter_wh
			focus_label = wh_labels.get(store_filter_wh, store_filter_wh)
		else:
			focus_stock = it.stock
			# Toàn hệ thống: nhập hàng NCC về Kho trung tâm (giữ lowest_label để tham khảo điều chuyển)
			focus_wh = central_wh or (lowest_br["warehouse"] if lowest_br else "")
			focus_label = "Kho trung tâm" if central_wh else lowest_label

		recent_slice = (it.weekly or [])[-planner.RECENT_WEEKS :]
		weeks_with_sales = sum(1 for w in recent_slice if flt(w) > 0)
		sold_recent = round(sum(flt(w) for w in recent_slice), 2)

		ai_info = latest_ai_factors.get(code) or {}
		ai_factor = flt(ai_info.get("ai_factor")) or 1.0
		daily_adjusted = flt(it.daily_rate) * flt(it.seasonal) * ai_factor
		lead = it.lead_time_days or cfg.default_lead_time
		forecast_demand = round(daily_adjusted * cfg.cover_days, 1)

		suggested_qty = baseline.suggest_order_qty(
			daily_adjusted,
			lead,
			cfg.cover_days,
			cfg.safety_days,
			focus_stock,
			it.on_order,
			it.min_order_qty,
			it.moq_step,
		)

		insufficient = weeks_with_sales < 2
		if insufficient:
			insufficient_data_count += 1

		# Fallback theo ngưỡng tồn kho tối thiểu nếu chưa có lịch sử bán nhưng hàng chạm ngưỡng an toàn
		used_min_stock_fallback = False
		if suggested_qty <= 0 and focus_stock <= flt(it.min_stock) and (focus_stock + it.on_order) <= flt(it.min_stock):
			needed = max(flt(it.min_stock) * 2.0 - focus_stock - it.on_order, 0.0)
			suggested_qty = _round_up_moq(needed, it.moq_step)
			used_min_stock_fallback = suggested_qty > 0

		if not cint(include_all) and suggested_qty <= 0:
			continue

		if daily_adjusted > 0:
			days_of_cover = round((focus_stock + it.on_order) / daily_adjusted, 1)
			days_until_order = max(0, int(round(days_of_cover - lead)))
		else:
			days_of_cover = 0.0 if focus_stock <= 0 else 999.0
			days_until_order = 0 if focus_stock <= flt(it.min_stock) else 14

		order_by_date = str(add_days(today, days_until_order))

		if focus_stock <= 0 or days_of_cover <= lead:
			prio, prio_rank = "Khẩn cấp", 1
		elif days_of_cover <= (lead + cfg.safety_days) or focus_stock <= flt(it.min_stock):
			prio, prio_rank = "Cao", 2
		elif suggested_qty > 0:
			prio, prio_rank = "Trung bình", 3
		else:
			prio, prio_rank = "Thấp", 4

		if priority and priority != "all" and prio != priority:
			continue

		if weeks_with_sales >= 6:
			confidence, confidence_pct = "Cao", 88
			conf_note = f"Đủ dữ liệu {weeks_with_sales}/8 tuần bán gần nhất."
		elif weeks_with_sales >= 2:
			confidence, confidence_pct = "Trung bình", 68
			conf_note = f"Dữ liệu bán trung bình ({weeks_with_sales}/8 tuần có đơn)."
		else:
			confidence, confidence_pct = "Thấp", 42
			conf_note = "Chưa đủ dữ liệu lịch sử bán; kết hợp ngưỡng tồn kho tối thiểu."

		reason_parts = []
		if used_min_stock_fallback:
			reason_parts.append(f"Tồn tại {focus_label} ({focus_stock:g}) <= ngưỡng tối thiểu ({it.min_stock:g})")
		else:
			reason_parts.append(f"Bán {it.daily_rate:.2f} SP/ngày, dự báo {cfg.cover_days} ngày tới cần ~{forecast_demand:g} SP")
		reason_parts.append(f"Tồn khả dụng {focus_stock:g} SP, đang về PO {it.on_order:g} SP")
		if flt(it.seasonal) != 1.0:
			reason_parts.append(f"Hệ số mùa vụ x{it.seasonal:.2f}")
		if events:
			reason_parts.append(f"Sắp có {events[0]['ten']}")
		reason_parts.append(f"Lead time NCC {lead} ngày")

		if q and q not in code.lower() and q not in (it.item_name or "").lower() and q not in (sup or "").lower():
			continue

		branch_summary = ", ".join(f"{b['label']}: {b['avail_qty']:g}" for b in sorted(branches, key=lambda x: x["avail_qty"]))
		recommendations.append(
			{
				"item_code": code,
				"item_name": it.item_name or code,
				"item_group": it.item_group or "",
				"current_stock": round(focus_stock, 2),
				"total_system_stock": round(it.stock, 2),
				"on_order": round(it.on_order, 2),
				"min_stock": round(flt(it.min_stock), 2),
				"sold_8w": sold_recent,
				"daily_rate": round(flt(it.daily_rate), 2),
				"seasonal_factor": round(flt(it.seasonal), 2),
				"forecast_demand": forecast_demand,
				"suggested_qty": round(suggested_qty, 2),
				"target_warehouse": focus_wh,
				"target_store_label": focus_label,
				"lowest_store_label": lowest_label,
				"branch_summary": branch_summary or "Chưa có tồn kho",
				"supplier": sup,
				"lead_time_days": lead,
				"days_of_cover": None if days_of_cover >= 999 else days_of_cover,
				"order_by_date": order_by_date,
				"priority": prio,
				"priority_rank": prio_rank,
				"confidence": confidence,
				"confidence_pct": confidence_pct,
				"confidence_note": conf_note,
				"insufficient_data": insufficient,
				"reason": " · ".join(reason_parts),
				"rate": round(flt(it.rate)),
				"estimated_amount": round(flt(suggested_qty) * flt(it.rate)),
			}
		)

	recommendations.sort(key=lambda r: (r["priority_rank"], -r["estimated_amount"], r["item_code"]))

	suppliers_list = frappe.get_all("Supplier", filters={"disabled": 0}, pluck="name", order_by="name asc")
	stores_list = [
		{"value": s.name, "label": (s.store_name or s.name)}
		for s in frappe.get_all("Retail Store", filters={"is_active": 1}, fields=["name", "store_name"], order_by="store_name asc")
	]
	if central_wh:
		stores_list.insert(0, {"value": "__central__", "label": "Kho trung tâm"})

	return {
		"as_of": now_datetime().strftime("%d/%m/%Y %H:%M"),
		"horizon_days": horizon,
		"cover_days": cfg.cover_days,
		"safety_days": cfg.safety_days,
		"ai_enabled": bool(cfg.ai_enabled),
		"ai_model": cfg.model if cfg.ai_enabled else "",
		"latest_purchase_plan": latest_plan or "",
		"events": events,
		"promotions": promotions,
		"filters": {
			"stores": stores_list,
			"suppliers": suppliers_list,
			"priorities": ["Khẩn cấp", "Cao", "Trung bình", "Thấp"],
		},
		"summary": {
			"total_skus_analyzed": len(items),
			"recommended_count": len(recommendations),
			"urgent_count": sum(1 for r in recommendations if r["priority"] in ("Khẩn cấp", "Cao")),
			"total_suggested_qty": round(sum(flt(r["suggested_qty"]) for r in recommendations)),
			"estimated_cost": round(sum(r["estimated_amount"] for r in recommendations)),
			"insufficient_data_count": insufficient_data_count,
		},
		"recommendations": recommendations,
	}


def create_purchase_orders_from_ai(items, submit_po=0):
	"""Tạo Purchase Order theo danh sách SKU đề xuất đã duyệt (mặc định Nháp, cần quyền phê duyệt)."""
	_require_replenishment_approver()
	if isinstance(items, str):
		items = json.loads(items or "[]")
	clean = []
	for row in items or []:
		code = (row.get("item_code") or "").strip()
		qty = flt(row.get("qty") if row.get("qty") is not None else row.get("suggested_qty"))
		if not code or qty <= 0:
			continue
		if not frappe.db.exists("Item", code):
			frappe.throw(f"Sản phẩm {code} không tồn tại.")
		clean.append(
			{
				"item_code": code,
				"qty": qty,
				"supplier": (row.get("supplier") or "").strip(),
				"rate": flt(row.get("rate")),
				"warehouse": (row.get("target_warehouse") or "").strip(),
			}
		)
	if not clean:
		frappe.throw("Vui lòng chọn ít nhất 1 sản phẩm có số lượng đề xuất > 0.")

	cfg = planner.get_config()
	central_wh = frappe.db.get_single_value("Omni Retail Settings", "central_warehouse")
	company = frappe.defaults.get_global_default("company") or frappe.db.get_value("Company", {}, "name") or "ClothShop"
	default_sup = cfg.default_supplier or frappe.db.get_value("Supplier", {"disabled": 0}, "name")

	# Gom theo nhà cung cấp
	by_supplier = {}
	for row in clean:
		sup = row["supplier"] or frappe.db.get_value("Item Default", {"parent": row["item_code"]}, "default_supplier") or default_sup
		if not sup or not frappe.db.exists("Supplier", sup):
			frappe.throw(f"Không xác định được nhà cung cấp hợp lệ cho sản phẩm {row['item_code']}.")
		by_supplier.setdefault(sup, []).append(row)

	created_pos = []
	today_d = getdate(nowdate())
	for sup, rows in by_supplier.items():
		po_items = []
		max_lead = cfg.default_lead_time
		for r in rows:
			it = frappe.get_cached_doc("Item", r["item_code"])
			lead = cint(it.lead_time_days) or cfg.default_lead_time
			max_lead = max(max_lead, lead)
			wh = r["warehouse"] or central_wh
			if not wh or not frappe.db.exists("Warehouse", wh):
				wh = central_wh
			rate = r["rate"] or flt(it.last_purchase_rate) or flt(it.valuation_rate) or 100000
			qty_val = flt(r["qty"])
			moq = flt(it.min_order_qty)
			if moq > 0 and qty_val < moq:
				qty_val = moq
			po_items.append(
				{
					"item_code": it.name,
					"item_name": it.item_name,
					"qty": qty_val,
					"uom": it.stock_uom,
					"stock_uom": it.stock_uom,
					"conversion_factor": 1,
					"rate": rate,
					"schedule_date": add_days(today_d, lead),
					"warehouse": wh,
				}
			)

		po = frappe.get_doc(
			{
				"doctype": "Purchase Order",
				"supplier": sup,
				"company": company,
				"transaction_date": today_d,
				"schedule_date": add_days(today_d, max_lead),
				"set_warehouse": central_wh,
				"items": po_items,
			}
		)
		po.flags.ignore_permissions = True
		po.insert()
		if cint(submit_po):
			po.submit()
		created_pos.append(
			{
				"name": po.name,
				"supplier": sup,
				"docstatus": po.docstatus,
				"status": po.status,
				"grand_total": round(flt(po.grand_total)),
			}
		)

	return {"created": created_pos, "submitted": bool(cint(submit_po))}
