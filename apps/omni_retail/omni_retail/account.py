"""Customer Account portal data & real ERPNext mutations for MODAURA (/account)."""

import base64
import binascii
import os

import frappe
from frappe.utils import cint, flt, get_datetime, getdate, now_datetime, nowdate

from omni_retail.constants import (
	CANCELLED,
	DONE,
	FAILED,
	PAY_COD,
	PAY_TRANSFER,
	PENDING,
	PROCESSING,
	READY_PICKUP,
	READY_SHIP,
	RETURNED,
	SHIPPING,
)
from omni_retail.orders.checkout import _vietqr_configured
from omni_retail.orders.service import customer_of_user, settings
from omni_retail.promotions import _customer_coupon_usage_count, get_channel_promotions
from omni_retail.storefront import _catalog_records, format_vnd, get_active_stores

PLACEHOLDER_IMAGE = "/assets/omni_retail/images/product-placeholder.svg"
MAX_AVATAR_BYTES = 3 * 1024 * 1024
ALLOWED_AVATAR_EXT = {".jpg": ".jpg", ".jpeg": ".jpg", ".png": ".png", ".webp": ".webp"}

PROCESSING_STATUSES = {PENDING, PROCESSING, READY_SHIP, READY_PICKUP}
SHIPPING_STATUSES = {SHIPPING}
COMPLETED_STATUSES = {DONE}
CANCELLED_STATUSES = {CANCELLED, RETURNED, FAILED}


def _fmt_date(value):
	if not value:
		return ""
	try:
		return getdate(value).strftime("%d/%m/%Y")
	except Exception:
		return str(value)


def _fmt_datetime(value):
	if not value:
		return ""
	try:
		return get_datetime(value).strftime("%d/%m/%Y %H:%M")
	except Exception:
		return str(value)


def _initials(name):
	parts = [p for p in str(name or "").strip().split() if p]
	if not parts:
		return "M"
	return parts[0][0].upper()


def _require_customer_session():
	user = frappe.session.user
	if not user or user == "Guest":
		frappe.throw("Vui lòng đăng nhập để sử dụng tính năng tài khoản.", frappe.PermissionError)
	customer = customer_of_user(user)
	if not customer:
		frappe.throw("Tài khoản chưa được liên kết hồ sơ khách hàng.", frappe.PermissionError)
	return user, customer


def _linked_contact_name(user, customer):
	contact = frappe.db.get_value("Contact", {"user": user}, "name")
	if contact:
		return contact
	contact = frappe.db.get_value("Contact", {"email_id": user}, "name")
	if contact:
		return contact
	return frappe.db.get_value(
		"Dynamic Link",
		{"parenttype": "Contact", "link_doctype": "Customer", "link_name": customer},
		"parent",
	)


def _verify_customer_address(address_name, customer):
	if not address_name or not frappe.db.exists("Address", address_name):
		frappe.throw("Không tìm thấy địa chỉ.")
	linked = frappe.db.exists(
		"Dynamic Link",
		{
			"parenttype": "Address",
			"parent": address_name,
			"link_doctype": "Customer",
			"link_name": customer,
		},
	)
	if not linked:
		frappe.throw("Bạn không có quyền thao tác với địa chỉ này.", frappe.PermissionError)


def _resolve_item_images(item_codes):
	if not item_codes:
		return {}
	items = frappe.get_all(
		"Item",
		filters={"name": ["in", list(set(item_codes))]},
		fields=["name", "image", "variant_of"],
		limit_page_length=500,
	)
	by_code = {row.name: row for row in items}
	template_codes = sorted({row.variant_of for row in items if row.variant_of} | set(item_codes))
	templates = frappe.get_all(
		"Item",
		filters={"name": ["in", template_codes]},
		fields=["name", "image"],
		limit_page_length=500,
	) if template_codes else []
	tpl_img = {row.name: row.image for row in templates if row.image}
	web_items = frappe.get_all(
		"Website Item",
		filters={"item_code": ["in", template_codes]},
		fields=["item_code", "website_image", "thumbnail"],
		limit_page_length=500,
	) if template_codes else []
	web_img = {
		row.item_code: (row.website_image or row.thumbnail)
		for row in web_items
		if (row.website_image or row.thumbnail)
	}
	resolved = {}
	for code in item_codes:
		row = by_code.get(code)
		tpl = row.variant_of if row and row.variant_of else code
		resolved[code] = (
			(row.image if row else None)
			or web_img.get(tpl)
			or web_img.get(code)
			or tpl_img.get(tpl)
			or tpl_img.get(code)
			or PLACEHOLDER_IMAGE
		)
	return resolved


def _order_bucket(status):
	if status in SHIPPING_STATUSES:
		return "shipping"
	if status in COMPLETED_STATUSES:
		return "completed"
	if status in CANCELLED_STATUSES:
		return "cancelled"
	return "processing"


def _customer_addresses(customer, primary_hint=None):
	rows = frappe.db.sql(
		"""
		SELECT address.name, address.address_title, address.address_line1, address.address_line2,
			address.city, address.country, address.phone, address.email_id,
			address.is_primary_address, address.is_shipping_address
		FROM `tabAddress` address
		INNER JOIN `tabDynamic Link` link ON link.parent = address.name
		WHERE link.parenttype = 'Address'
			AND link.link_doctype = 'Customer'
			AND link.link_name = %s
			AND IFNULL(address.disabled, 0) = 0
		ORDER BY address.is_primary_address DESC, address.modified DESC
		""",
		(customer,),
		as_dict=True,
	)
	has_primary = any(cint(r.is_primary_address) for r in rows)
	out = []
	for idx, row in enumerate(rows):
		is_default = bool(cint(row.is_primary_address))
		if not has_primary and primary_hint and row.name == primary_hint:
			is_default = True
		elif not has_primary and not primary_hint and idx == 0:
			is_default = True
		out.append(
			{
				"name": row.name,
				"address_title": row.address_title or "",
				"address_line1": row.address_line1 or "",
				"address_line2": row.address_line2 or "",
				"city": row.city or "",
				"country": row.country or "Vietnam",
				"phone": row.phone or "",
				"email_id": row.email_id or "",
				"is_primary_address": 1 if is_default else 0,
				"is_shipping_address": cint(row.is_shipping_address),
			}
		)
	return out


def _get_orders_data(customer):
	orders = frappe.get_all(
		"Sales Order",
		filters={"customer": customer, "docstatus": 1, "omni_is_online": 1},
		fields=[
			"name",
			"transaction_date",
			"grand_total",
			"rounded_total",
			"omni_status",
			"omni_payment_method",
			"omni_delivery_method",
			"omni_payment_confirmed",
			"omni_pickup_store",
			"creation",
		],
		order_by="transaction_date desc, creation desc",
		limit_page_length=50,
	)
	if not orders:
		return [], {"all": 0, "processing": 0, "shipping": 0, "completed": 0, "cancelled": 0}

	order_names = [o.name for o in orders]
	so_items = frappe.get_all(
		"Sales Order Item",
		filters={"parent": ["in", order_names]},
		fields=["parent", "item_code", "item_name", "qty", "rate", "amount", "image", "idx"],
		order_by="parent asc, idx asc",
		limit_page_length=500,
	)
	item_images = _resolve_item_images([row.item_code for row in so_items if row.item_code])
	items_by_order = {}
	for row in so_items:
		img = row.image or item_images.get(row.item_code) or PLACEHOLDER_IMAGE
		items_by_order.setdefault(row.parent, []).append(
			{
				"item_code": row.item_code,
				"item_name": row.item_name,
				"qty": cint(row.qty) or 1,
				"rate": flt(row.rate),
				"rate_text": format_vnd(row.rate) if flt(row.rate) > 0 else "Quà tặng",
				"amount": flt(row.amount),
				"image": img,
			}
		)

	counts = {"all": len(orders), "processing": 0, "shipping": 0, "completed": 0, "cancelled": 0}
	out = []
	for o in orders:
		bucket = _order_bucket(o.omni_status)
		counts[bucket] += 1
		lines = items_by_order.get(o.name, [])
		total_amt = flt(o.rounded_total or o.grand_total)
		item_count = sum(line["qty"] for line in lines) or len(lines)
		first_item = lines[0] if lines else {}
		out.append(
			{
				"name": o.name,
				"transaction_date": str(o.transaction_date or ""),
				"date_text": _fmt_date(o.transaction_date),
				"omni_status": o.omni_status or PENDING,
				"status_bucket": bucket,
				"delivery_method": o.omni_delivery_method or "",
				"payment_method": o.omni_payment_method or "",
				"payment_confirmed": cint(o.omni_payment_confirmed),
				"grand_total": total_amt,
				"total_text": format_vnd(total_amt),
				"item_count": item_count,
				"first_item_name": first_item.get("item_name") or f"Đơn hàng #{o.name}",
				"first_item_image": first_item.get("image") or PLACEHOLDER_IMAGE,
				"items": lines,
				"track_url": f"/track?order={o.name}",
			}
		)
	return out, counts


def _get_wishlist_data(user):
	if not frappe.db.exists("DocType", "Wishlist Item"):
		return []
	rows = frappe.get_all(
		"Wishlist Item",
		filters={"parent": user},
		fields=["item_code", "web_item_name", "item_name", "item_group", "image", "route"],
		order_by="idx asc",
		limit_page_length=100,
	)
	if not rows:
		return []
	catalog_by_code = {row["item_code"]: row for row in _catalog_records(limit=200)}
	out = []
	for row in rows:
		cat = catalog_by_code.get(row.item_code)
		if cat:
			out.append(cat)
		else:
			out.append(
				{
					"item_code": row.item_code,
					"item_name": row.web_item_name or row.item_name or row.item_code,
					"item_group": row.item_group or "",
					"image": row.image or PLACEHOLDER_IMAGE,
					"url": f"/product?item_code={row.item_code}",
					"price": None,
					"price_text": "Liên hệ",
					"original_price_text": None,
					"offer": None,
					"sizes": [],
					"colors": [],
				}
			)
	return out


def _get_vouchers_data(customer):
	today = getdate(nowdate())
	promo = get_channel_promotions(channel="Online")
	base_coupons = promo.get("coupons") or []

	cc_fields = ["name", "coupon_code", "coupon_name", "pricing_rule", "valid_from", "valid_upto", "maximum_use", "used", "customer"]
	if frappe.db.has_column("Coupon Code", "omni_max_uses_per_customer"):
		cc_fields.append("omni_max_uses_per_customer")
	if frappe.db.has_column("Coupon Code", "omni_promo_kind"):
		cc_fields.append("omni_promo_kind")

	extra_meta = {}
	for row in frappe.get_all("Coupon Code", fields=cc_fields, limit_page_length=100):
		extra_meta[row.name] = row

	seen_codes = set()
	available = []
	for c in base_coupons:
		meta = extra_meta.get(c["name"])
		if meta and meta.customer and meta.customer != customer:
			continue
		code_up = (c.get("coupon_code") or "").upper()
		if not code_up or code_up in seen_codes:
			continue
		seen_codes.add(code_up)
		used_by_me = _customer_coupon_usage_count(c["name"], code_up, customer)
		max_per = cint(meta.get("omni_max_uses_per_customer")) if meta else 0
		if max_per > 0 and used_by_me >= max_per:
			continue
		max_use = cint(meta.maximum_use) if meta else 0
		total_used = cint(meta.used) if meta else 0
		available.append(
			{
				"name": c["name"],
				"coupon_code": c["coupon_code"],
				"coupon_name": c["coupon_name"],
				"title": c.get("title") or c.get("coupon_name"),
				"promo_kind": c.get("promo_kind") or "Coupon",
				"apply_channel": c.get("apply_channel") or "Tất cả kênh",
				"short_label": c.get("short_label") or "Ưu đãi",
				"min_amt": flt(c.get("min_amt")),
				"min_amt_text": format_vnd(c.get("min_amt")) if flt(c.get("min_amt")) > 0 else "Không yêu cầu đơn tối thiểu",
				"valid_upto": str(meta.valid_upto or "") if meta else "",
				"valid_upto_text": _fmt_date(meta.valid_upto) if (meta and meta.valid_upto) else "Không giới hạn",
				"remaining_uses": max(0, max_use - total_used) if max_use > 0 else None,
				"used_by_me": used_by_me,
				"is_personal": bool(meta and meta.customer == customer),
			}
		)

	# Include personal customer vouchers even if not in default list ordering
	for meta in extra_meta.values():
		if meta.customer != customer:
			continue
		code_up = (meta.coupon_code or "").upper()
		if not code_up or code_up in seen_codes:
			continue
		if meta.valid_from and getdate(meta.valid_from) > today:
			continue
		if meta.valid_upto and getdate(meta.valid_upto) < today:
			continue
		if cint(meta.maximum_use) > 0 and cint(meta.used) >= cint(meta.maximum_use):
			continue
		pr = frappe.db.get_value(
			"Pricing Rule",
			meta.pricing_rule,
			["title", "disable", "rate_or_discount", "discount_percentage", "discount_amount", "min_amt"],
			as_dict=True,
		) if meta.pricing_rule else None
		if not pr or cint(pr.disable):
			continue
		seen_codes.add(code_up)
		if pr.rate_or_discount == "Discount Percentage" and flt(pr.discount_percentage) > 0:
			short_label = f"-{flt(pr.discount_percentage):g}%"
		elif flt(pr.discount_amount) > 0:
			amt_k = int(round(flt(pr.discount_amount) / 1000))
			short_label = f"-{amt_k}K" if amt_k >= 1 else f"-{int(flt(pr.discount_amount))}đ"
		else:
			short_label = "Ưu đãi"
		available.append(
			{
				"name": meta.name,
				"coupon_code": meta.coupon_code,
				"coupon_name": meta.coupon_name,
				"title": pr.title or meta.coupon_name,
				"promo_kind": meta.get("omni_promo_kind") or "Voucher",
				"apply_channel": "Online",
				"short_label": short_label,
				"min_amt": flt(pr.min_amt),
				"min_amt_text": format_vnd(pr.min_amt) if flt(pr.min_amt) > 0 else "Không yêu cầu đơn tối thiểu",
				"valid_upto": str(meta.valid_upto or ""),
				"valid_upto_text": _fmt_date(meta.valid_upto) if meta.valid_upto else "Không giới hạn",
				"remaining_uses": max(0, cint(meta.maximum_use) - cint(meta.used)) if cint(meta.maximum_use) > 0 else None,
				"used_by_me": _customer_coupon_usage_count(meta.name, code_up, customer),
				"is_personal": True,
			}
		)

	history = []
	so_code_expr = (
		"COALESCE(NULLIF(so.omni_applied_coupon_code, ''), cc.coupon_code, so.coupon_code)"
		if frappe.db.has_column("Sales Order", "omni_applied_coupon_code")
		else "COALESCE(cc.coupon_code, so.coupon_code)"
	)
	so_disc_expr = (
		"COALESCE(NULLIF(so.omni_promo_discount_amount, 0), so.discount_amount, 0)"
		if frappe.db.has_column("Sales Order", "omni_promo_discount_amount")
		else "COALESCE(so.discount_amount, 0)"
	)
	so_where = (
		"(COALESCE(so.omni_applied_coupon_code, '') != '' OR COALESCE(so.coupon_code, '') != '')"
		if frappe.db.has_column("Sales Order", "omni_applied_coupon_code")
		else "COALESCE(so.coupon_code, '') != ''"
	)
	for row in frappe.db.sql(
		f"""
		SELECT so.name, so.transaction_date, so.omni_status,
			{so_code_expr} AS code, {so_disc_expr} AS discount_val
		FROM `tabSales Order` so
		LEFT JOIN `tabCoupon Code` cc ON cc.name = so.coupon_code
		WHERE so.docstatus = 1 AND so.customer = %s AND {so_where}
		ORDER BY so.transaction_date DESC, so.creation DESC
		LIMIT 30
		""",
		(customer,),
		as_dict=True,
	):
		history.append(
			{
				"code": (row.code or "").upper(),
				"ref_doctype": "Đơn online",
				"ref_name": row.name,
				"date_text": _fmt_date(row.transaction_date),
				"discount_text": format_vnd(row.discount_val) if flt(row.discount_val) > 0 else "Đã áp dụng",
				"status": row.omni_status or "Hoàn tất",
				"url": f"/track?order={row.name}",
			}
		)

	pi_code_expr = (
		"COALESCE(NULLIF(omni_applied_coupon_code, ''), coupon_code)"
		if frappe.db.has_column("POS Invoice", "omni_applied_coupon_code")
		else "coupon_code"
	)
	pi_disc_expr = (
		"COALESCE(NULLIF(omni_promo_discount_amount, 0), discount_amount, 0)"
		if frappe.db.has_column("POS Invoice", "omni_promo_discount_amount")
		else "COALESCE(discount_amount, 0)"
	)
	pi_where = (
		"(COALESCE(omni_applied_coupon_code, '') != '' OR COALESCE(coupon_code, '') != '')"
		if frappe.db.has_column("POS Invoice", "omni_applied_coupon_code")
		else "COALESCE(coupon_code, '') != ''"
	)
	for row in frappe.db.sql(
		f"""
		SELECT name, posting_date, {pi_code_expr} AS code, {pi_disc_expr} AS discount_val
		FROM `tabPOS Invoice`
		WHERE docstatus = 1 AND is_return = 0 AND customer = %s AND {pi_where}
		ORDER BY posting_date DESC, creation DESC
		LIMIT 30
		""",
		(customer,),
		as_dict=True,
	):
		history.append(
			{
				"code": (row.code or "").upper(),
				"ref_doctype": "Hóa đơn POS",
				"ref_name": row.name,
				"date_text": _fmt_date(row.posting_date),
				"discount_text": format_vnd(row.discount_val) if flt(row.discount_val) > 0 else "Đã áp dụng",
				"status": "Đã sử dụng",
				"url": None,
			}
		)

	return {"available": available, "history": history}


def _get_loyalty_data(customer_doc):
	program_name = customer_doc.get("loyalty_program") if customer_doc.meta.has_field("loyalty_program") else None
	today = getdate(nowdate())

	entries = frappe.get_all(
		"Loyalty Point Entry",
		filters={"customer": customer_doc.name},
		fields=["name", "loyalty_program", "loyalty_points", "purchase_amount", "invoice_type", "invoice", "posting_date", "expiry_date"],
		order_by="posting_date desc, creation desc",
		limit_page_length=100,
	)

	total_points = 0
	earned_points = 0
	redeemed_points = 0
	total_spent = 0.0
	history = []

	for row in entries:
		pts = cint(row.loyalty_points)
		expired = bool(row.expiry_date and getdate(row.expiry_date) < today)
		if not expired:
			total_points += pts
		if pts >= 0:
			earned_points += pts
		else:
			redeemed_points += abs(pts)
		total_spent += flt(row.purchase_amount)
		history.append(
			{
				"name": row.name,
				"points": pts,
				"points_text": f"+{pts}" if pts > 0 else str(pts),
				"purchase_amount": flt(row.purchase_amount),
				"purchase_amount_text": format_vnd(row.purchase_amount) if flt(row.purchase_amount) > 0 else "—",
				"invoice_type": row.invoice_type or "",
				"invoice": row.invoice or "",
				"posting_date_text": _fmt_date(row.posting_date),
				"expiry_date_text": _fmt_date(row.expiry_date) if row.expiry_date else "—",
				"is_expired": expired,
			}
		)

	rules = []
	conversion_factor = 0.0
	if program_name and frappe.db.exists("Loyalty Program", program_name):
		lp = frappe.get_doc("Loyalty Program", program_name)
		conversion_factor = flt(lp.conversion_factor)
		for r in sorted(lp.collection_rules or [], key=lambda x: flt(x.min_spent)):
			rules.append(
				{
					"tier_name": r.tier_name,
					"min_spent": flt(r.min_spent),
					"min_spent_text": format_vnd(r.min_spent),
					"collection_factor": flt(r.collection_factor),
					"rate_hint": f"1 điểm / {format_vnd(r.collection_factor)}" if flt(r.collection_factor) > 0 else "",
				}
			)

	current_tier = rules[0]["tier_name"] if rules else "Thành viên"
	next_tier = None
	next_tier_remaining = 0.0
	progress_pct = 100
	for idx, r in enumerate(rules):
		if total_spent >= r["min_spent"]:
			current_tier = r["tier_name"]
			if idx + 1 < len(rules):
				nxt = rules[idx + 1]
				next_tier = nxt["tier_name"]
				span = max(1.0, nxt["min_spent"] - r["min_spent"])
				next_tier_remaining = max(0.0, nxt["min_spent"] - total_spent)
				progress_pct = min(100, max(4, int(round(((total_spent - r["min_spent"]) / span) * 100))))
			else:
				next_tier = None
				next_tier_remaining = 0.0
				progress_pct = 100

	equivalent_vnd = max(0, round(total_points * conversion_factor)) if conversion_factor > 0 else 0

	return {
		"program": program_name or "Thành viên MODAURA",
		"total_points": max(0, total_points),
		"earned_points": earned_points,
		"redeemed_points": redeemed_points,
		"total_spent": total_spent,
		"total_spent_text": format_vnd(total_spent),
		"conversion_factor": conversion_factor,
		"equivalent_vnd": equivalent_vnd,
		"equivalent_vnd_text": format_vnd(equivalent_vnd),
		"current_tier": current_tier,
		"next_tier": next_tier,
		"next_tier_remaining_text": format_vnd(next_tier_remaining) if next_tier else "",
		"progress_pct": progress_pct,
		"rules": rules,
		"history": history,
	}


def _get_notifications_data(user, orders):
	last_read_raw = frappe.defaults.get_user_default("modaura_notif_read_at", user)
	last_read_dt = get_datetime(last_read_raw) if last_read_raw else None
	email_pref = frappe.defaults.get_user_default("modaura_email_notif", user)
	email_enabled = email_pref != "0"

	items = []
	order_names = [o["name"] for o in orders]
	if order_names:
		logs = frappe.get_all(
			"Order Status Log",
			filters={"sales_order": ["in", order_names]},
			fields=["name", "sales_order", "from_status", "to_status", "log_time", "note"],
			order_by="log_time desc, creation desc",
			limit_page_length=35,
		)
		for row in logs:
			dt = get_datetime(row.log_time) if row.log_time else None
			is_read = bool(last_read_dt and dt and dt <= last_read_dt)
			items.append(
				{
					"id": f"log-{row.name}",
					"kind": "order",
					"title": f"Đơn {row.sales_order}: {row.to_status}",
					"message": row.note or (
						f"Cập nhật từ «{row.from_status}» sang «{row.to_status}»."
						if row.from_status
						else f"Đơn hàng đã chuyển sang trạng thái «{row.to_status}»."
					),
					"time_iso": str(row.log_time or ""),
					"time_text": _fmt_datetime(row.log_time),
					"url": f"/track?order={row.sales_order}",
					"is_read": is_read,
				}
			)

		if frappe.db.exists("DocType", "Return Request"):
			rrs = frappe.get_all(
				"Return Request",
				filters={"sales_order": ["in", order_names]},
				fields=["name", "sales_order", "request_type", "status", "modified"],
				order_by="modified desc",
				limit_page_length=15,
			)
			for rr in rrs:
				dt = get_datetime(rr.modified) if rr.modified else None
				is_read = bool(last_read_dt and dt and dt <= last_read_dt)
				items.append(
					{
						"id": f"rr-{rr.name}",
						"kind": "return",
						"title": f"{rr.request_type} ({rr.name}): {rr.status}",
						"message": f"Yêu cầu cho đơn hàng {rr.sales_order} hiện đang ở trạng thái «{rr.status}».",
						"time_iso": str(rr.modified or ""),
						"time_text": _fmt_datetime(rr.modified),
						"url": f"/track?order={rr.sales_order}",
						"is_read": is_read,
					}
				)

	if frappe.db.exists("DocType", "Notification Log"):
		nlogs = frappe.get_all(
			"Notification Log",
			filters={"for_user": user},
			fields=["name", "subject", "email_content", "read", "creation", "document_type", "document_name"],
			order_by="creation desc",
			limit_page_length=20,
		)
		for nl in nlogs:
			dt = get_datetime(nl.creation) if nl.creation else None
			is_read = bool(cint(nl.read) or (last_read_dt and dt and dt <= last_read_dt))
			url = (
				f"/track?order={nl.document_name}"
				if nl.document_type == "Sales Order" and nl.document_name
				else None
			)
			items.append(
				{
					"id": f"nl-{nl.name}",
					"kind": "system",
					"title": frappe.utils.strip_html(nl.subject or "Thông báo MODAURA"),
					"message": frappe.utils.strip_html(nl.email_content or "")[:200],
					"time_iso": str(nl.creation or ""),
					"time_text": _fmt_datetime(nl.creation),
					"url": url,
					"is_read": is_read,
				}
			)

	items.sort(key=lambda x: x["time_iso"], reverse=True)
	items = items[:40]
	unread_count = sum(1 for it in items if not it["is_read"])
	return {"items": items, "unread_count": unread_count, "email_enabled": email_enabled}


def _get_support_data(user, customer, orders):
	tickets = []
	if frappe.db.exists("DocType", "Issue"):
		rows = frappe.get_all(
			"Issue",
			or_filters=[["raised_by", "=", user], ["customer", "=", customer]],
			fields=["name", "subject", "status", "priority", "description", "creation", "modified"],
			order_by="creation desc",
			limit_page_length=25,
		)
		for r in rows:
			tickets.append(
				{
					"name": r.name,
					"subject": r.subject,
					"status": r.status or "Open",
					"description": frappe.utils.strip_html(r.description or "")[:240],
					"date_text": _fmt_datetime(r.creation),
				}
			)

	return_requests = []
	order_names = [o["name"] for o in orders]
	if order_names and frappe.db.exists("DocType", "Return Request"):
		for rr in frappe.get_all(
			"Return Request",
			filters={"sales_order": ["in", order_names]},
			fields=["name", "sales_order", "request_type", "status", "reason", "posting_date"],
			order_by="creation desc",
			limit_page_length=20,
		):
			return_requests.append(
				{
					"name": rr.name,
					"sales_order": rr.sales_order,
					"request_type": rr.request_type,
					"status": rr.status,
					"reason": rr.reason,
					"date_text": _fmt_date(rr.posting_date),
					"url": f"/track?order={rr.sales_order}",
				}
			)

	return {"tickets": tickets, "return_requests": return_requests, "stores": get_active_stores()}


@frappe.whitelist()
def get_account_dashboard(user=None):
	if not user:
		user, customer_name = _require_customer_session()
	else:
		if user in ("Guest", "Administrator"):
			frappe.throw("Không hợp lệ.", frappe.PermissionError)
		customer_name = customer_of_user(user)
		if not customer_name:
			frappe.throw("Tài khoản chưa liên kết khách hàng.", frappe.PermissionError)

	user_doc = frappe.get_doc("User", user)
	customer_doc = frappe.get_doc("Customer", customer_name)
	contact_name = _linked_contact_name(user, customer_name)
	contact_doc = frappe.get_doc("Contact", contact_name) if contact_name else None

	addresses = _customer_addresses(customer_name, primary_hint=customer_doc.get("customer_primary_address"))
	primary_phone = next((a["phone"] for a in addresses if a.get("phone")), "")

	full_name = (
		user_doc.full_name
		or " ".join(filter(None, [user_doc.first_name, user_doc.last_name]))
		or customer_doc.customer_name
		or user
	).strip()
	email = (
		(contact_doc.email_id if contact_doc else None)
		or customer_doc.email_id
		or user_doc.email
		or user
	).strip()
	phone = (
		user_doc.mobile_no
		or user_doc.phone
		or (contact_doc.mobile_no if contact_doc else None)
		or (contact_doc.phone if contact_doc else None)
		or customer_doc.mobile_no
		or primary_phone
		or ""
	).strip()
	gender = (
		user_doc.gender
		or (contact_doc.gender if contact_doc else None)
		or (customer_doc.get("gender") if customer_doc.meta.has_field("gender") else None)
		or ""
	)
	avatar = user_doc.user_image or (customer_doc.get("image") or "")

	orders, order_counts = _get_orders_data(customer_name)
	wishlist = _get_wishlist_data(user)
	vouchers = _get_vouchers_data(customer_name)
	loyalty = _get_loyalty_data(customer_doc)
	notifications = _get_notifications_data(user, orders)
	support = _get_support_data(user, customer_name, orders)

	s = settings()
	vietqr_configured = _vietqr_configured(s)
	preferred_payment = frappe.defaults.get_user_default("modaura_preferred_payment", user) or PAY_COD
	if preferred_payment not in (PAY_COD, PAY_TRANSFER):
		preferred_payment = PAY_COD

	payments = {
		"preferred_method": preferred_payment,
		"methods": [
			{
				"value": PAY_COD,
				"label": "Thanh toán khi nhận hàng (COD)",
				"description": "Thanh toán tiền mặt hoặc chuyển khoản trực tiếp khi nhận hàng.",
				"enabled": True,
			},
			{
				"value": PAY_TRANSFER,
				"label": "Chuyển khoản trực tuyến (VietQR / payOS)",
				"description": (
					"Thanh toán chuyển khoản tự động qua cổng PayOS"
					if cint(s.get("payos_enabled"))
					else (
						f"Ngân hàng {s.vietqr_bank_id} · STK {s.vietqr_account_no}"
						if vietqr_configured
						else "Chưa cấu hình tài khoản nhận chuyển khoản."
					)
				),
				"enabled": bool(vietqr_configured),
			},
		],
		"history": [
			{
				"order_name": o["name"],
				"date_text": o["date_text"],
				"payment_method": o["payment_method"],
				"payment_confirmed": o["payment_confirmed"],
				"status": o["omni_status"],
				"total_text": o["total_text"],
				"track_url": o["track_url"],
			}
			for o in orders
		],
	}

	genders = [
		{"value": "Male", "label": "Nam"},
		{"value": "Female", "label": "Nữ"},
		{"value": "Other", "label": "Khác"},
		{"value": "Prefer not to say", "label": "Không muốn tiết lộ"},
	]

	return {
		"profile": {
			"user": user,
			"customer": customer_name,
			"full_name": full_name,
			"login_email": user_doc.email or user,
			"email": email,
			"phone": phone,
			"birth_date": str(user_doc.birth_date) if user_doc.birth_date else "",
			"birth_date_text": _fmt_date(user_doc.birth_date),
			"gender": gender,
			"avatar": avatar,
			"initials": _initials(full_name),
			"tier": loyalty["current_tier"],
			"genders": genders,
		},
		"stats": {
			"orders_count": order_counts["all"],
			"wishlist_count": len(wishlist),
			"loyalty_points": loyalty["total_points"],
			"vouchers_count": len(vouchers["available"]),
			"unread_notifications": notifications["unread_count"],
		},
		"orders": orders,
		"order_counts": order_counts,
		"wishlist": wishlist,
		"addresses": addresses,
		"payments": payments,
		"vouchers": vouchers,
		"loyalty": loyalty,
		"notifications": notifications,
		"support": support,
	}


@frappe.whitelist(methods=["POST"])
def update_profile(full_name, email=None, phone=None, birth_date=None, gender=None):
	user, customer_name = _require_customer_session()
	full_name = str(full_name or "").strip()
	if not full_name:
		frappe.throw("Vui lòng nhập họ và tên.")

	parts = full_name.split(None, 1)
	first_name = parts[0]
	last_name = parts[1] if len(parts) > 1 else ""

	phone = str(phone or "").strip()
	email = str(email or "").strip()
	birth_date = str(birth_date or "").strip() or None
	if birth_date:
		try:
			birth_date = str(getdate(birth_date))
		except Exception:
			frappe.throw("Ngày sinh không hợp lệ.")

	gender = str(gender or "").strip() or None
	if gender and not frappe.db.exists("Gender", gender):
		frappe.throw("Giới tính không hợp lệ.")

	user_doc = frappe.get_doc("User", user)
	user_doc.first_name = first_name
	user_doc.last_name = last_name
	user_doc.full_name = full_name
	user_doc.mobile_no = phone
	user_doc.phone = phone
	user_doc.birth_date = birth_date
	user_doc.gender = gender
	user_doc.flags.ignore_permissions = True
	user_doc.save()

	customer_updates = {"customer_name": full_name, "mobile_no": phone}
	if email:
		customer_updates["email_id"] = email
	if gender is not None and frappe.get_meta("Customer").has_field("gender"):
		customer_updates["gender"] = gender
	frappe.db.set_value("Customer", customer_name, customer_updates)

	contact_name = _linked_contact_name(user, customer_name)
	if contact_name:
		contact_doc = frappe.get_doc("Contact", contact_name)
		contact_doc.first_name = first_name
		contact_doc.last_name = last_name
		contact_doc.mobile_no = phone
		contact_doc.phone = phone
		contact_doc.gender = gender
		if email:
			contact_doc.email_id = email
			if not any(row.email_id == email for row in contact_doc.email_ids):
				for row in contact_doc.email_ids:
					row.is_primary = 0
				contact_doc.append("email_ids", {"email_id": email, "is_primary": 1})
		if phone and not any(row.phone == phone for row in contact_doc.phone_nos):
			for row in contact_doc.phone_nos:
				row.is_primary_phone = 0
				row.is_primary_mobile_no = 0
			contact_doc.append("phone_nos", {"phone": phone, "is_primary_phone": 1, "is_primary_mobile_no": 1})
		contact_doc.flags.ignore_permissions = True
		contact_doc.save()

	return {
		"full_name": full_name,
		"email": email or user_doc.email or user,
		"phone": phone,
		"birth_date": birth_date or "",
		"birth_date_text": _fmt_date(birth_date),
		"gender": gender or "",
		"initials": _initials(full_name),
	}


@frappe.whitelist(methods=["POST"])
def upload_avatar(filename, filedata):
	user, customer_name = _require_customer_session()
	raw_name = os.path.basename(str(filename or "avatar.jpg"))
	ext = os.path.splitext(raw_name)[1].lower()
	if ext not in ALLOWED_AVATAR_EXT:
		frappe.throw("Chỉ hỗ trợ ảnh định dạng JPG, PNG hoặc WEBP.")

	payload = str(filedata or "").strip()
	if "," in payload and payload.startswith("data:"):
		payload = payload.split(",", 1)[1]
	try:
		content = base64.b64decode(payload, validate=True)
	except (binascii.Error, ValueError):
		frappe.throw("Dữ liệu ảnh không hợp lệ.")

	if not content or len(content) > MAX_AVATAR_BYTES:
		frappe.throw("Kích thước ảnh đại diện tối đa 3 MB.")

	from frappe.utils.file_manager import save_file

	clean_name = f"avatar-{frappe.scrub(user)}{ALLOWED_AVATAR_EXT[ext]}"
	file_doc = save_file(clean_name, content, "User", user, is_private=0, decode=False)
	frappe.db.set_value("User", user, "user_image", file_doc.file_url)
	if frappe.get_meta("Customer").has_field("image"):
		frappe.db.set_value("Customer", customer_name, "image", file_doc.file_url)

	return {"avatar": file_doc.file_url}


@frappe.whitelist(methods=["POST"])
def save_address(
	address_name=None,
	address_title="",
	phone="",
	address_line1="",
	address_line2="",
	city="",
	is_primary_address=0,
):
	user, customer_name = _require_customer_session()
	address_title = str(address_title or "").strip()
	phone = str(phone or "").strip()
	address_line1 = str(address_line1 or "").strip()
	address_line2 = str(address_line2 or "").strip()
	city = str(city or "").strip()
	make_primary = cint(is_primary_address)

	if not address_title or not phone or not address_line1 or not city:
		frappe.throw("Vui lòng nhập đầy đủ họ tên người nhận, SĐT, địa chỉ và tỉnh/thành phố.")

	existing_list = _customer_addresses(customer_name)
	if not existing_list:
		make_primary = 1

	if address_name:
		_verify_customer_address(address_name, customer_name)
		doc = frappe.get_doc("Address", address_name)
	else:
		doc = frappe.get_doc(
			{
				"doctype": "Address",
				"address_type": "Shipping",
				"country": frappe.db.get_value("Country", "Vietnam", "name") or "Vietnam",
				"is_shipping_address": 1,
				"email_id": user,
				"links": [{"link_doctype": "Customer", "link_name": customer_name}],
			}
		)

	doc.address_title = address_title
	doc.phone = phone
	doc.address_line1 = address_line1
	doc.address_line2 = address_line2
	doc.city = city
	doc.is_shipping_address = 1
	doc.is_primary_address = 1 if make_primary else 0
	doc.flags.ignore_permissions = True
	if doc.is_new():
		doc.insert()
	else:
		doc.save()

	if make_primary:
		_apply_primary_address(customer_name, doc.name)

	return {"addresses": _customer_addresses(customer_name, primary_hint=doc.name if make_primary else None)}


def _apply_primary_address(customer_name, primary_address_name):
	all_addrs = frappe.db.sql(
		"""
		SELECT link.parent AS name
		FROM `tabDynamic Link` link
		WHERE link.parenttype = 'Address' AND link.link_doctype = 'Customer' AND link.link_name = %s
		""",
		(customer_name,),
		as_dict=True,
	)
	for row in all_addrs:
		val = 1 if row.name == primary_address_name else 0
		frappe.db.set_value("Address", row.name, "is_primary_address", val, update_modified=False)
	frappe.db.set_value("Customer", customer_name, "customer_primary_address", primary_address_name, update_modified=False)


@frappe.whitelist(methods=["POST"])
def set_default_address(address_name):
	_, customer_name = _require_customer_session()
	_verify_customer_address(address_name, customer_name)
	_apply_primary_address(customer_name, address_name)
	return {"addresses": _customer_addresses(customer_name, primary_hint=address_name)}


@frappe.whitelist(methods=["POST"])
def delete_address(address_name):
	_, customer_name = _require_customer_session()
	_verify_customer_address(address_name, customer_name)
	was_primary = cint(frappe.db.get_value("Address", address_name, "is_primary_address"))
	try:
		frappe.delete_doc("Address", address_name, ignore_permissions=True)
	except frappe.LinkExistsError:
		frappe.db.delete(
			"Dynamic Link",
			{
				"parenttype": "Address",
				"parent": address_name,
				"link_doctype": "Customer",
				"link_name": customer_name,
			},
		)
		frappe.db.set_value(
			"Address", address_name, {"disabled": 1, "is_primary_address": 0}, update_modified=False
		)

	remaining = _customer_addresses(customer_name)
	if was_primary and remaining:
		_apply_primary_address(customer_name, remaining[0]["name"])
		remaining = _customer_addresses(customer_name, primary_hint=remaining[0]["name"])
	elif not remaining:
		frappe.db.set_value("Customer", customer_name, "customer_primary_address", None, update_modified=False)
	return {"addresses": remaining}


@frappe.whitelist(methods=["POST"])
def save_payment_preference(payment_method):
	user, _ = _require_customer_session()
	if payment_method not in (PAY_COD, PAY_TRANSFER):
		frappe.throw("Phương thức thanh toán không hợp lệ.")
	if payment_method == PAY_TRANSFER and not _vietqr_configured(settings()):
		frappe.throw("Thanh toán chuyển khoản hiện chưa được cấu hình.")

	frappe.defaults.set_user_default("modaura_preferred_payment", payment_method, user)
	return {"preferred_method": payment_method}


@frappe.whitelist(methods=["POST"])
def mark_notifications_read():
	user, _ = _require_customer_session()
	if frappe.db.exists("DocType", "Notification Log"):
		frappe.db.sql(
			"UPDATE `tabNotification Log` SET `read` = 1 WHERE for_user = %s AND `read` = 0",
			(user,),
		)
	frappe.defaults.set_user_default("modaura_notif_read_at", str(now_datetime()), user)
	return {"unread_count": 0}


@frappe.whitelist(methods=["POST"])
def save_notification_preferences(email_enabled):
	user, _ = _require_customer_session()
	val = "1" if cint(email_enabled) else "0"
	frappe.defaults.set_user_default("modaura_email_notif", val, user)
	if frappe.db.exists("DocType", "Notification Settings") and frappe.db.exists("Notification Settings", user):
		frappe.db.set_value("Notification Settings", user, "enabled", cint(email_enabled), update_modified=False)
	return {"email_enabled": val == "1"}


@frappe.whitelist(methods=["POST"])
def create_support_ticket(subject, description, order_name=None):
	user, customer_name = _require_customer_session()
	subject = str(subject or "").strip()
	description = str(description or "").strip()
	order_name = str(order_name or "").strip()

	if not subject:
		frappe.throw("Vui lòng nhập tiêu đề yêu cầu hỗ trợ.")
	if not description:
		frappe.throw("Vui lòng nhập nội dung cần hỗ trợ.")
	if order_name:
		order_cust = frappe.db.get_value("Sales Order", order_name, "customer")
		if order_cust != customer_name:
			frappe.throw("Mã đơn hàng không thuộc tài khoản của bạn.", frappe.PermissionError)
		full_desc = f"Đơn hàng liên quan: {order_name}\n\n{description}"
	else:
		full_desc = description

	issue = frappe.get_doc(
		{
			"doctype": "Issue",
			"subject": subject[:140],
			"description": full_desc,
			"customer": customer_name,
			"raised_by": user,
			"status": "Open",
		}
	)
	issue.flags.ignore_permissions = True
	issue.insert()

	orders, _ = _get_orders_data(customer_name)
	return {"ticket": issue.name, "support": _get_support_data(user, customer_name, orders)}


@frappe.whitelist(allow_guest=True)
def get_wishlist_codes():
	user = frappe.session.user
	if not user or user == "Guest" or not frappe.db.exists("DocType", "Wishlist Item"):
		return []
	return frappe.get_all("Wishlist Item", filters={"parent": user}, pluck="item_code", order_by="idx asc")


@frappe.whitelist(methods=["POST"])
def toggle_wishlist_item(item_code):
	user, _ = _require_customer_session()
	if not item_code or not frappe.db.exists("Website Item", {"item_code": item_code, "published": 1}):
		frappe.throw("Không tìm thấy sản phẩm.")

	from webshop.webshop.doctype.wishlist.wishlist import add_to_wishlist, remove_from_wishlist

	if frappe.db.exists("Wishlist Item", {"item_code": item_code, "parent": user}):
		remove_from_wishlist(item_code)
		wished = False
	else:
		add_to_wishlist(item_code)
		wished = True

	codes = frappe.get_all("Wishlist Item", filters={"parent": user}, pluck="item_code", order_by="idx asc")
	return {"wished": wished, "codes": codes, "count": len(codes)}
