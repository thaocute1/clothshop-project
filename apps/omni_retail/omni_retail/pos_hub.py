"""API hợp nhất cho màn hình POS All-in-One (/pos-hub):
1. Tab 1 — Bán tại quầy (Quick POS, tồn khả dụng, tự động xuất lô FIFO, Tiền mặt & PayOS QR).
2. Tab 2 — Bàn giao BOPIS (Tra cứu đơn READY_PICKUP theo SO / 4 số cuối SĐT, chuyển DONE).
3. Tab 3 — Đổi trả & Hoàn tiền tại quầy (BORIS trong hạn trả hàng).
4. Chốt ca cuối ngày (POS Opening Entry -> POS Closing Entry đối soát trừ hoàn tiền BORIS).
"""

import json
import re

import frappe
from frappe.utils import cint, date_diff, flt, get_datetime, now_datetime, nowdate

from omni_retail.constants import (
	DELIVERY_PICKUP,
	DONE,
	PAY_COD,
	READY_PICKUP,
	ROLE_SALES_STAFF,
	ROLE_STORE_MANAGER,
)


def _require_pos_staff():
	roles = set(frappe.get_roles())
	allowed = {ROLE_SALES_STAFF, ROLE_STORE_MANAGER, "System Manager", "Administrator"}
	if frappe.session.user == "Guest" or (
		frappe.session.user != "Administrator" and not roles.intersection(allowed)
	):
		frappe.throw("Bạn không có quyền truy cập màn hình POS All-in-One.", frappe.PermissionError)


def _cash_mode_of_payment():
	settings = frappe.get_cached_doc("Omni Retail Settings")
	mop = settings.get("cod_mode_of_payment") or "Tiền mặt"
	if frappe.db.exists("Mode of Payment", mop):
		return mop
	return "Cash" if frappe.db.exists("Mode of Payment", "Cash") else mop


def _transfer_mode_of_payment():
	settings = frappe.get_cached_doc("Omni Retail Settings")
	mop = settings.get("transfer_mode_of_payment") or "Chuyển khoản"
	if frappe.db.exists("Mode of Payment", mop):
		return mop
	return "Wire Transfer" if frappe.db.exists("Mode of Payment", "Wire Transfer") else mop


def _resolve_pos_profile(pos_profile=None, user=None):
	user = user or frappe.session.user
	if pos_profile and frappe.db.exists("POS Profile", pos_profile):
		return frappe.get_doc("POS Profile", pos_profile)

	assigned = frappe.db.sql(
		"""
		SELECT ppu.parent
		FROM `tabPOS Profile User` ppu
		INNER JOIN `tabPOS Profile` pp ON pp.name = ppu.parent AND pp.disabled = 0
		WHERE ppu.user = %s
		ORDER BY ppu.`default` DESC, ppu.creation ASC
		LIMIT 1
		""",
		(user,),
		pluck=True,
	)
	if assigned:
		return frappe.get_doc("POS Profile", assigned[0])

	first = frappe.db.get_value("POS Profile", {"disabled": 0}, "name")
	if first:
		return frappe.get_doc("POS Profile", first)
	frappe.throw("Chưa cấu hình POS Profile nào trong hệ thống.")


def _get_open_pos_entry(pos_profile, user=None):
	user = user or frappe.session.user
	filters = {"pos_profile": pos_profile, "docstatus": 1, "status": "Open", "user": user}
	name = frappe.db.get_value("POS Opening Entry", filters, "name", order_by="period_start_date desc")
	if not name:
		name = frappe.db.get_value(
			"POS Opening Entry",
			{"pos_profile": pos_profile, "docstatus": 1, "status": "Open"},
			"name",
			order_by="period_start_date desc",
		)
	return frappe.get_doc("POS Opening Entry", name) if name else None


def _store_for_warehouse(warehouse):
	if not warehouse:
		return None
	return frappe.db.get_value(
		"Retail Store",
		{"warehouse": warehouse},
		["name", "store_name", "warehouse", "address", "phone"],
		as_dict=True,
	)


@frappe.whitelist()
def get_pos_hub_context(pos_profile=None):
	"""Thông tin khởi tạo POS Hub cho nhân viên quầy."""
	_require_pos_staff()
	user = frappe.session.user
	profile = _resolve_pos_profile(pos_profile, user)
	store = _store_for_warehouse(profile.warehouse)
	opening = _get_open_pos_entry(profile.name, user)

	roles = set(frappe.get_roles())
	is_manager = user == "Administrator" or bool(roles.intersection({"System Manager", ROLE_STORE_MANAGER}))
	if is_manager:
		available_profiles = frappe.get_all(
			"POS Profile",
			filters={"disabled": 0},
			fields=["name", "warehouse", "company"],
			order_by="name asc",
		)
	else:
		assigned_names = frappe.get_all("POS Profile User", filters={"user": user}, pluck="parent")
		if assigned_names:
			available_profiles = frappe.get_all(
				"POS Profile",
				filters={"disabled": 0, "name": ["in", assigned_names]},
				fields=["name", "warehouse", "company"],
				order_by="name asc",
			)
		else:
			available_profiles = [{"name": profile.name, "warehouse": profile.warehouse, "company": profile.company}]

	item_groups = frappe.db.sql_list(
		"""
		SELECT DISTINCT item_group
		FROM `tabItem`
		WHERE disabled = 0 AND is_sales_item = 1 AND has_variants = 0
			AND COALESCE(item_group, '') != ''
		ORDER BY item_group ASC
		"""
	)

	return {
		"user": user,
		"user_fullname": frappe.utils.get_fullname(user),
		"is_manager": is_manager,
		"pos_profile": profile.name,
		"company": profile.company,
		"warehouse": profile.warehouse,
		"selling_price_list": profile.selling_price_list,
		"default_customer": profile.customer or "Khách lẻ",
		"store": store,
		"available_profiles": available_profiles,
		"item_groups": item_groups,
		"cash_mode": _cash_mode_of_payment(),
		"transfer_mode": _transfer_mode_of_payment(),
		"opening_entry": {
			"name": opening.name,
			"user": opening.user,
			"period_start_date": str(opening.period_start_date),
			"opening_cash": sum(
				flt(d.opening_amount)
				for d in opening.balance_details
				if frappe.db.get_value("Mode of Payment", d.mode_of_payment, "type") == "Cash"
			),
		}
		if opening
		else None,
	}


@frappe.whitelist()
def open_pos_shift(pos_profile=None, opening_cash=0):
	"""Mở ca POS (tạo và submit POS Opening Entry chuẩn ERPNext)."""
	_require_pos_staff()
	user = frappe.session.user
	profile = _resolve_pos_profile(pos_profile, user)
	existing = _get_open_pos_entry(profile.name, user)
	if existing and existing.user == user:
		return {"name": existing.name, "already_open": True}

	cash_mop = _cash_mode_of_payment()
	opening = frappe.get_doc(
		{
			"doctype": "POS Opening Entry",
			"pos_profile": profile.name,
			"company": profile.company,
			"user": user,
			"period_start_date": now_datetime(),
			"posting_date": nowdate(),
			"balance_details": [
				{"mode_of_payment": cash_mop, "opening_amount": max(0.0, flt(opening_cash))}
			],
		}
	)
	opening.flags.ignore_permissions = True
	opening.insert()
	opening.submit()
	return {"name": opening.name, "already_open": False}


@frappe.whitelist()
def get_pos_catalog(pos_profile=None, search="", item_group=""):
	"""Danh sách SKU kèm tồn khả dụng (actual_qty - reserved_qty) tại kho chi nhánh."""
	_require_pos_staff()
	profile = _resolve_pos_profile(pos_profile)
	warehouse = profile.warehouse
	price_list = profile.selling_price_list or "Standard Selling"

	params = {"warehouse": warehouse, "price_list": price_list}
	clauses = ["i.disabled = 0", "i.has_variants = 0", "i.is_sales_item = 1"]
	if item_group:
		clauses.append("i.item_group = %(item_group)s")
		params["item_group"] = item_group
	if search:
		params["q"] = f"%{search.strip()}%"
		clauses.append(
			"(i.name LIKE %(q)s OR i.item_name LIKE %(q)s OR EXISTS ("
			"SELECT 1 FROM `tabItem Barcode` ib WHERE ib.parent = i.name AND ib.barcode LIKE %(q)s))"
		)

	where_sql = " AND ".join(clauses)
	rows = frappe.db.sql(
		f"""
		SELECT
			i.name AS item_code,
			i.item_name,
			i.variant_of,
			COALESCE(i.item_group, '') AS item_group,
			i.stock_uom,
			i.image,
			i.is_stock_item,
			i.has_batch_no,
			COALESCE(b.actual_qty, 0) AS actual_qty,
			COALESCE(b.reserved_qty, 0) AS reserved_qty,
			GREATEST(0, COALESCE(b.actual_qty, 0) - COALESCE(b.reserved_qty, 0)) AS available_qty,
			COALESCE(
				(SELECT ip.price_list_rate FROM `tabItem Price` ip
				 WHERE ip.item_code = i.name AND ip.price_list = %(price_list)s AND ip.selling = 1
				 ORDER BY ip.modified DESC LIMIT 1),
				i.standard_rate,
				0
			) AS rate
		FROM `tabItem` i
		LEFT JOIN `tabBin` b ON b.item_code = i.name AND b.warehouse = %(warehouse)s
		WHERE {where_sql}
		ORDER BY available_qty DESC, i.item_name ASC
		LIMIT 500
		""",
		params,
		as_dict=True,
	)

	codes = [r.item_code for r in rows]
	barcode_map = {}
	attr_map = {}
	tpl_map = {}
	if codes:
		for bc in frappe.get_all(
			"Item Barcode",
			filters={"parent": ["in", codes]},
			fields=["parent", "barcode"],
		):
			barcode_map.setdefault(bc.parent, []).append(bc.barcode)
		for attr in frappe.get_all(
			"Item Variant Attribute",
			filters={"parent": ["in", codes]},
			fields=["parent", "attribute", "attribute_value"],
		):
			attr_map.setdefault(attr.parent, {})[attr.attribute] = attr.attribute_value
		tpl_codes = list({r.variant_of for r in rows if r.get("variant_of")})
		if tpl_codes:
			for t in frappe.get_all("Item", filters={"name": ["in", tpl_codes]}, fields=["name", "item_name", "image"]):
				tpl_map[t.name] = t

	q_lower = (search or "").strip().lower()
	for r in rows:
		bcs = barcode_map.get(r.item_code, [])
		attrs = attr_map.get(r.item_code, {})
		tpl = tpl_map.get(r.get("variant_of")) or {}
		r["barcodes"] = bcs
		r["size"] = attrs.get("Kích cỡ") or attrs.get("Size") or ""
		r["color"] = attrs.get("Màu") or attrs.get("Màu sắc") or attrs.get("Color") or ""
		r["template_name"] = tpl.get("item_name") or ""
		r["image"] = r.get("image") or tpl.get("image") or "/assets/omni_retail/images/product-placeholder.svg"
		r["actual_qty"] = flt(r.actual_qty)
		r["reserved_qty"] = flt(r.reserved_qty)
		r["available_qty"] = flt(r.available_qty)
		r["rate"] = flt(r.rate)
		r["exact_match"] = bool(
			q_lower and (r.item_code.lower() == q_lower or any(str(bc).lower() == q_lower for bc in bcs))
		)
	return rows


@frappe.whitelist()
def get_pos_hub_promotions():
	"""Lấy danh sách mã ưu đãi / khuyến mãi đang hoạt động cho kênh POS."""
	_require_pos_staff()
	from omni_retail.promotions import get_channel_promotions

	return get_channel_promotions(channel="POS")


@frappe.whitelist()
def preview_pos_coupon(coupon_code, items=None, customer=None):
	"""Kiểm tra và tính trước số tiền giảm cho giỏ hàng trên POS Hub."""
	_require_pos_staff()
	if isinstance(items, str):
		items = json.loads(items or "[]")
	subtotal = sum(flt(r.get("qty")) * flt(r.get("rate")) for r in (items or []))
	from omni_retail.promotions import validate_and_calculate_coupon

	return validate_and_calculate_coupon(
		coupon_code,
		channel="POS",
		subtotal=subtotal,
		items=items,
		customer=customer,
	)


@frappe.whitelist()
def create_and_submit_pos_invoice(
	pos_profile=None,
	items=None,
	payment_mode="Tiền mặt",
	cash_received=0,
	customer=None,
	coupon_code=None,
	payos_order_code=None,
	payos_reference=None,
	auto_open=1,
):
	"""Tạo và submit POS Invoice chuẩn ERPNext v15 (tự động xuất lô FIFO, đồng bộ Coupon/Voucher)."""
	_require_pos_staff()
	if isinstance(items, str):
		items = json.loads(items or "[]")
	if not items:
		frappe.throw("Giỏ hàng POS đang trống.")

	user = frappe.session.user
	profile = _resolve_pos_profile(pos_profile, user)
	opening = _get_open_pos_entry(profile.name, user)
	if not opening and cint(auto_open):
		open_pos_shift(profile.name, opening_cash=0)
		opening = _get_open_pos_entry(profile.name, user)
	if not opening:
		frappe.throw("Chưa mở ca POS. Vui lòng mở ca trước khi thanh toán.")

	warehouse = profile.warehouse
	inv_items = []
	for row in items:
		code = row.get("item_code")
		qty = flt(row.get("qty"))
		if not code or qty <= 0:
			frappe.throw("Dữ liệu sản phẩm hoặc số lượng không hợp lệ.")
		is_stock = cint(frappe.get_cached_value("Item", code, "is_stock_item"))
		if is_stock:
			b = frappe.db.get_value(
				"Bin", {"item_code": code, "warehouse": warehouse}, ["actual_qty", "reserved_qty"], as_dict=True
			) or frappe._dict(actual_qty=0, reserved_qty=0)
			avail = max(0.0, flt(b.actual_qty) - flt(b.reserved_qty))
			if qty > avail:
				frappe.throw(
					f"Sản phẩm {code} không đủ tồn khả dụng tại {warehouse} (cần {qty:g}, khả dụng {avail:g})."
				)
		item_dict = {
			"item_code": code,
			"qty": qty,
			"warehouse": warehouse,
			"use_serial_batch_fields": 0,
		}
		if row.get("rate") is not None and flt(row.get("rate")) > 0:
			item_dict["rate"] = flt(row.get("rate"))
		inv_items.append(item_dict)

	cust_name = customer or profile.customer or "Khách lẻ"
	inv = frappe.get_doc(
		{
			"doctype": "POS Invoice",
			"is_pos": 1,
			"update_stock": 1,
			"pos_profile": profile.name,
			"company": profile.company,
			"customer": cust_name,
			"set_warehouse": warehouse,
			"selling_price_list": profile.selling_price_list or "Standard Selling",
			"posting_date": nowdate(),
			"items": inv_items,
		}
	)
	inv.set_missing_values()
	inv.calculate_taxes_and_totals()

	applied_coupon = None
	if coupon_code:
		from omni_retail.promotions import validate_and_calculate_coupon

		has_auto = bool(
			flt(inv.discount_amount) > 0
			or any(flt(d.discount_amount) > 0 or flt(d.discount_percentage) > 0 for d in inv.items)
		)
		line_payload = [
			{"item_code": d.item_code, "qty": d.qty, "rate": flt(d.price_list_rate) or flt(d.rate), "amount": flt(d.qty) * (flt(d.price_list_rate) or flt(d.rate))}
			for d in inv.items
		]
		# Kiểm tra lại điều kiện mã trên tổng trước giảm nếu không cho phép cộng dồn
		res_cp = validate_and_calculate_coupon(
			coupon_code,
			channel="POS",
			subtotal=sum(x["amount"] for x in line_payload),
			items=line_payload,
			customer=cust_name,
			has_auto_discount=False,
		)
		if not res_cp.get("ok"):
			frappe.throw(res_cp.get("message") or "Mã giảm giá không hợp lệ.")
		if not res_cp.get("allow_stacking"):
			# Không cộng dồn ưu đãi tự động: tắt pricing rule tự động để không bị nhân đôi / ghi đè giảm giá
			inv.ignore_pricing_rule = 1
			for d in inv.items:
				if flt(d.price_list_rate) > 0:
					d.rate = flt(d.price_list_rate)
				d.discount_percentage = 0
				d.discount_amount = 0
				d.pricing_rules = ""
			inv.calculate_taxes_and_totals()
		applied_coupon = res_cp
		inv.apply_discount_on = "Grand Total"
		inv.discount_amount = flt(res_cp["discount_amount"])
		inv.omni_applied_coupon_code = res_cp["coupon_code"]
		inv.omni_promo_discount_amount = flt(res_cp["discount_amount"])
		inv.omni_applied_promo_label = f"{res_cp['promo_kind']}: {res_cp['coupon_code']} ({res_cp['description']})"
		inv.calculate_taxes_and_totals()

	grand_total = flt(inv.rounded_total or inv.grand_total)
	cash_mop = _cash_mode_of_payment()
	transfer_mop = _transfer_mode_of_payment()

	is_transfer = payment_mode in (transfer_mop, "Chuyển khoản", "PayOS", "QR")
	if is_transfer:
		mop = transfer_mop
		paid_amt = grand_total
	else:
		mop = cash_mop
		paid_amt = max(grand_total, flt(cash_received) or grand_total)

	inv.set("payments", [{"mode_of_payment": mop, "amount": paid_amt}])
	if payos_order_code or payos_reference:
		pay_tag = f"PayOS: {payos_reference or payos_order_code}"
		inv.omni_applied_promo_label = f"{inv.omni_applied_promo_label} · {pay_tag}" if inv.omni_applied_promo_label else pay_tag
	inv.calculate_taxes_and_totals()
	inv.flags.ignore_permissions = True
	inv.insert()
	inv.submit()
	if applied_coupon:
		from omni_retail.promotions import increment_coupon_used

		increment_coupon_used(applied_coupon["coupon_doc_name"])

	batches_used = []
	for d in inv.items:
		if d.get("serial_and_batch_bundle"):
			entries = frappe.get_all(
				"Serial and Batch Entry",
				filters={"parent": d.serial_and_batch_bundle},
				fields=["batch_no", "qty"],
			)
			for e in entries:
				batches_used.append({"item_code": d.item_code, "batch_no": e.batch_no, "qty": abs(flt(e.qty))})

	store = _store_for_warehouse(profile.warehouse)
	cashier_name = frappe.db.get_value("User", frappe.session.user, "full_name") or frappe.session.user
	bill_items = [
		{
			"item_code": d.item_code,
			"item_name": d.item_name,
			"qty": flt(d.qty),
			"rate": flt(d.rate),
			"amount": flt(d.amount),
		}
		for d in inv.items
	]

	return {
		"name": inv.name,
		"customer": inv.customer,
		"customer_name": inv.customer_name or inv.customer,
		"store_name": (store.get("store_name") if store else None) or profile.name,
		"store_address": (store.get("address") if store else None) or "",
		"store_phone": (store.get("phone") if store else None) or "",
		"cashier": cashier_name,
		"total_before_discount": flt(inv.total),
		"grand_total": flt(inv.rounded_total or inv.grand_total),
		"net_total": flt(inv.net_total),
		"discount_amount": flt(inv.discount_amount),
		"coupon_code": inv.get("omni_applied_coupon_code") or "",
		"paid_amount": flt(inv.paid_amount),
		"change_amount": flt(inv.change_amount),
		"mode_of_payment": mop,
		"is_transfer": bool(is_transfer),
		"payos_reference": str(payos_reference or payos_order_code or ""),
		"posting_date": str(inv.posting_date),
		"posting_time": str(inv.posting_time or "")[:8],
		"items": bill_items,
		"batches_used": batches_used,
	}


def _match_query(so, query):
	q = (query or "").strip().lower()
	if not q:
		return True
	digits_q = re.sub(r"\D", "", q)
	phone = re.sub(
		r"\D",
		"",
		str(
			so.get("contact_mobile")
			or so.get("contact_phone")
			or frappe.db.get_value("Customer", so.customer, "mobile_no")
			or ""
		),
	)
	if q in so.name.lower() or q in (so.customer_name or "").lower():
		return True
	if digits_q and phone and (digits_q in phone or (len(digits_q) == 4 and phone.endswith(digits_q))):
		return True
	return False


@frappe.whitelist()
def search_bopis_orders(query="", store=None, include_all_stores=0):
	"""Tra cứu đơn BOPIS trạng thái READY_PICKUP theo mã Sales Order hoặc 4 số cuối SĐT."""
	_require_pos_staff()
	filters = {
		"docstatus": 1,
		"omni_is_online": 1,
		"omni_delivery_method": DELIVERY_PICKUP,
		"omni_status": READY_PICKUP,
	}
	if store and not cint(include_all_stores):
		filters["omni_pickup_store"] = store

	orders = frappe.get_all(
		"Sales Order",
		filters=filters,
		fields=[
			"name",
			"customer",
			"customer_name",
			"contact_mobile",
			"contact_phone",
			"grand_total",
			"rounded_total",
			"omni_pickup_store",
			"omni_payment_method",
			"omni_payment_confirmed",
			"omni_ready_at",
		],
		order_by="omni_ready_at desc, modified desc",
		limit=100,
	)

	out = []
	for so in orders:
		if not _match_query(so, query):
			continue
		phone = (
			so.get("contact_mobile")
			or so.get("contact_phone")
			or frappe.db.get_value("Customer", so.customer, "mobile_no")
			or ""
		)
		items = frappe.get_all(
			"Sales Order Item",
			filters={"parent": so.name},
			fields=["item_code", "item_name", "qty", "rate", "amount", "warehouse"],
			order_by="idx asc",
		)
		sre_count = frappe.db.count(
			"Stock Reservation Entry",
			{"voucher_type": "Sales Order", "voucher_no": so.name, "docstatus": 1, "status": ["!=", "Cancelled"]},
		)
		out.append(
			{
				"name": so.name,
				"customer": so.customer,
				"customer_name": so.customer_name,
				"phone": phone,
				"pickup_store": so.omni_pickup_store,
				"payment_method": so.omni_payment_method,
				"payment_confirmed": cint(so.omni_payment_confirmed),
				"collect_amount": flt(so.rounded_total or so.grand_total)
				if so.omni_payment_method == PAY_COD and not cint(so.omni_payment_confirmed)
				else 0.0,
				"grand_total": flt(so.rounded_total or so.grand_total),
				"ready_at": str(so.omni_ready_at or ""),
				"reserved_entries": sre_count,
				"items": items,
			}
		)
	return out


@frappe.whitelist()
def handover_bopis_order(sales_order, note=None):
	"""Xác nhận khách đã nhận đơn BOPIS tại quầy -> gọi state_machine chuyển DONE (sinh DN, SI, PE)."""
	_require_pos_staff()
	from omni_retail.orders import state_machine

	if not frappe.db.exists("Sales Order", sales_order):
		frappe.throw("Không tìm thấy đơn hàng BOPIS.")
	state_machine.transition(
		sales_order,
		DONE,
		actor=frappe.session.user,
		reason=note or "Khách đã nhận hàng tại quầy (POS Hub BOPIS)",
	)
	so = frappe.get_doc("Sales Order", sales_order)
	return {
		"sales_order": so.name,
		"omni_status": so.omni_status,
		"delivery_note": so.omni_delivery_note,
		"sales_invoice": so.omni_sales_invoice,
		"payment_confirmed": cint(so.omni_payment_confirmed),
	}


def _order_returnable_items(so_name):
	if frappe.db.exists("DocType", "Return Request"):
		from omni_retail.omni_retail.doctype.return_request import return_request as rr_mod

		if hasattr(rr_mod, "get_sales_order_returnable_items"):
			return rr_mod.get_sales_order_returnable_items(so_name)

	so = frappe.get_doc("Sales Order", so_name)
	returned_map = {}
	if so.get("omni_sales_invoice"):
		ret_invs = frappe.get_all(
			"Sales Invoice",
			filters={"return_against": so.omni_sales_invoice, "docstatus": 1, "is_return": 1},
			pluck="name",
		)
		if ret_invs:
			for row in frappe.get_all(
				"Sales Invoice Item",
				filters={"parent": ["in", ret_invs]},
				fields=["item_code", "qty"],
			):
				returned_map[row.item_code] = returned_map.get(row.item_code, 0.0) + abs(flt(row.qty))

	items = []
	for row in so.items:
		if cint(row.get("is_free_item")):
			continue
		purchased = flt(row.qty)
		already = returned_map.get(row.item_code, 0.0)
		returnable = max(0.0, purchased - already)
		items.append(
			{
				"item_code": row.item_code,
				"item_name": row.item_name,
				"purchased_qty": purchased,
				"already_returned_qty": already,
				"returnable_qty": returnable,
				"rate": flt(row.net_rate or row.rate),
			}
		)
	return items


@frappe.whitelist()
def search_boris_orders(query=""):
	"""Tra cứu đơn online đã DONE còn trong hạn đổi trả tại quầy (return_window_days)."""
	_require_pos_staff()
	days = cint(frappe.db.get_single_value("Omni Retail Settings", "return_window_days")) or 7
	orders = frappe.get_all(
		"Sales Order",
		filters={"docstatus": 1, "omni_is_online": 1, "omni_status": DONE},
		fields=[
			"name",
			"customer",
			"customer_name",
			"contact_mobile",
			"contact_phone",
			"grand_total",
			"rounded_total",
			"omni_delivered_at",
			"omni_sales_invoice",
		],
		order_by="omni_delivered_at desc, modified desc",
		limit=100,
	)

	out = []
	today = nowdate()
	for so in orders:
		if not so.omni_delivered_at or date_diff(today, so.omni_delivered_at) > days:
			continue
		if not _match_query(so, query):
			continue
		items = _order_returnable_items(so.name)
		if not any(flt(it.get("returnable_qty")) > 0 for it in items):
			continue
		phone = (
			so.get("contact_mobile")
			or so.get("contact_phone")
			or frappe.db.get_value("Customer", so.customer, "mobile_no")
			or ""
		)
		out.append(
			{
				"name": so.name,
				"customer": so.customer,
				"customer_name": so.customer_name,
				"phone": phone,
				"delivered_at": str(so.omni_delivered_at),
				"grand_total": flt(so.rounded_total or so.grand_total),
				"items": items,
			}
		)
	return out


@frappe.whitelist()
def process_pos_boris_return(sales_order, items=None, pos_profile=None, return_store=None, reason=None, note=None):
	"""Nhận hàng trả tại quầy (BORIS) & hoàn tiền mặt trực tiếp từ quỹ POS."""
	_require_pos_staff()
	from omni_retail.omni_retail.doctype.return_request import return_request as rr_mod

	if isinstance(items, str):
		items = json.loads(items or "[]")

	if not return_store:
		profile = _resolve_pos_profile(pos_profile)
		st = _store_for_warehouse(profile.warehouse)
		return_store = st.name if st else None
	if not return_store:
		frappe.throw("Không xác định được chi nhánh nhận hàng hoàn (BORIS).")

	rr_data = {
		"doctype": "Return Request",
		"sales_order": sales_order,
		"request_type": rr_mod.REQ_RETURN,
		"return_method": rr_mod.RETURN_BORIS,
		"return_store": return_store,
		"refund_method": rr_mod.REFUND_CASH,
		"reason": reason or "Sai kích cỡ / không vừa",
		"customer_note": (note or "Trả hàng trực tiếp tại quầy POS Hub").strip(),
	}
	if frappe.get_meta("Return Request").has_field("items") and items:
		rr_data["items"] = [
			{"item_code": it["item_code"], "return_qty": flt(it["return_qty"])}
			for it in items
			if flt(it.get("return_qty")) > 0
		]

	rr = frappe.get_doc(rr_data)
	rr.flags.ignore_permissions = True
	rr.insert()

	prev_user = frappe.session.user
	frappe.set_user("Administrator")
	try:
		rr_mod.approve_request(rr.name, note=f"Duyệt nhanh BORIS tại quầy bởi {frappe.utils.get_fullname(prev_user)}")
		rr_mod.confirm_goods_received(rr.name, note=note or "Nhận hàng tại quầy POS Hub")
		res = rr_mod.confirm_refund(rr.name, refund_method=rr_mod.REFUND_CASH, refund_reference=f"POS-BORIS-{rr.name}")
	finally:
		frappe.set_user(prev_user)

	return res


@frappe.whitelist()
def get_shift_closing_summary(pos_profile=None):
	"""Tóm tắt tiền đầu ca + Thu tiền mặt POS - Chi hoàn tiền BORIS = Tiền lý thuyết trong két."""
	_require_pos_staff()
	from erpnext.accounts.doctype.pos_closing_entry.pos_closing_entry import (
		get_pos_invoices,
		make_closing_entry_from_opening,
	)

	user = frappe.session.user
	profile = _resolve_pos_profile(pos_profile, user)
	opening = _get_open_pos_entry(profile.name, user)
	if not opening:
		return {"has_open_shift": False, "pos_profile": profile.name}

	store = _store_for_warehouse(profile.warehouse)
	end_dt = now_datetime()
	invoices = get_pos_invoices(opening.period_start_date, end_dt, opening.pos_profile, opening.user)
	draft_closing = make_closing_entry_from_opening(opening)

	opening_cash = 0.0
	pos_cash_expected = 0.0
	pos_transfer_expected = 0.0
	for p in draft_closing.payment_reconciliation:
		mop_type = frappe.db.get_value("Mode of Payment", p.mode_of_payment, "type")
		if mop_type == "Cash":
			opening_cash += flt(p.opening_amount)
			pos_cash_expected += flt(p.expected_amount) - flt(p.opening_amount)
		else:
			pos_transfer_expected += flt(p.expected_amount) - flt(p.opening_amount)

	boris_refunds = []
	boris_cash_refunds = 0.0
	if store and frappe.db.exists("DocType", "Return Request"):
		boris_refunds = frappe.get_all(
			"Return Request",
			filters={
				"status": "Đã hoàn tiền",
				"refund_method": "Tiền mặt tại chi nhánh",
				"return_store": store.name,
				"refunded_on": [">=", opening.period_start_date],
			},
			fields=["name", "sales_order", "refund_amount", "refunded_on", "refund_payment_entry"],
			order_by="refunded_on desc",
		)
		boris_cash_refunds = sum(flt(r.refund_amount) for r in boris_refunds)

	expected_cash_in_drawer = opening_cash + pos_cash_expected - boris_cash_refunds

	return {
		"has_open_shift": True,
		"pos_opening_entry": opening.name,
		"pos_profile": opening.pos_profile,
		"store_name": store.store_name if store else profile.warehouse,
		"user": opening.user,
		"user_fullname": frappe.utils.get_fullname(opening.user),
		"period_start_date": str(opening.period_start_date),
		"period_end_date": str(end_dt),
		"invoice_count": len(invoices),
		"grand_total": flt(draft_closing.grand_total),
		"net_total": flt(draft_closing.net_total),
		"opening_cash": opening_cash,
		"pos_cash_sales": pos_cash_expected,
		"pos_transfer_sales": pos_transfer_expected,
		"boris_cash_refunds": boris_cash_refunds,
		"boris_refunds": boris_refunds,
		"expected_cash_in_drawer": expected_cash_in_drawer,
		"invoices": [
			{
				"name": inv.name,
				"customer": inv.customer,
				"grand_total": flt(inv.grand_total),
				"posting_date": str(inv.posting_date),
			}
			for inv in invoices
		],
	}


@frappe.whitelist()
def close_pos_shift(pos_opening_entry, actual_cash=0, actual_transfer=None):
	"""Tạo và submit POS Closing Entry chuẩn ERPNext từ POS Opening Entry."""
	_require_pos_staff()
	from erpnext.accounts.doctype.pos_closing_entry.pos_closing_entry import make_closing_entry_from_opening

	if not pos_opening_entry or not frappe.db.exists("POS Opening Entry", pos_opening_entry):
		frappe.throw("Không tìm thấy phiếu mở ca POS Opening Entry.")

	opening = frappe.get_doc("POS Opening Entry", pos_opening_entry)
	if opening.status != "Open" or opening.docstatus != 1:
		frappe.throw("Ca POS này đã được đóng hoặc chưa mở.")

	summary = get_shift_closing_summary(opening.pos_profile)
	closing = make_closing_entry_from_opening(opening)
	closing.posting_date = nowdate()

	cash_assigned = False
	for row in closing.payment_reconciliation:
		mop_type = frappe.db.get_value("Mode of Payment", row.mode_of_payment, "type")
		if mop_type == "Cash" and not cash_assigned:
			row.closing_amount = flt(actual_cash)
			cash_assigned = True
		elif mop_type == "Cash":
			row.closing_amount = flt(row.expected_amount)
		else:
			row.closing_amount = flt(actual_transfer) if actual_transfer is not None else flt(row.expected_amount)
		row.difference = flt(row.closing_amount) - flt(row.expected_amount)

	closing.flags.ignore_permissions = True
	closing.insert()
	closing.submit()

	expected_drawer = flt(summary.get("expected_cash_in_drawer"))
	return {
		"name": closing.name,
		"pos_opening_entry": opening.name,
		"grand_total": flt(closing.grand_total),
		"net_total": flt(closing.net_total),
		"opening_cash": flt(summary.get("opening_cash")),
		"pos_cash_sales": flt(summary.get("pos_cash_sales")),
		"boris_cash_refunds": flt(summary.get("boris_cash_refunds")),
		"expected_cash_in_drawer": expected_drawer,
		"actual_cash": flt(actual_cash),
		"drawer_difference": flt(actual_cash) - expected_drawer,
	}
