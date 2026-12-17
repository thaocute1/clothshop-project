"""Website data and public customer-facing storefront endpoints."""

import math
import re
from urllib.parse import quote, urlencode

import frappe
from frappe.utils import cint, flt, getdate, nowdate

from omni_retail.constants import (
	CANCELLED,
	DELIVERY_HOME,
	DELIVERY_PICKUP,
	DONE,
	PAY_TRANSFER,
	PENDING,
	PROCESSING,
	READY_PICKUP,
	READY_SHIP,
	RETURNED,
	SHIPPING,
)


def _price_list():
	return (
		frappe.db.get_single_value("Webshop Settings", "price_list")
		or frappe.db.get_value("Price List", {"selling": 1, "enabled": 1}, "name")
	)


def _price_map(item_codes):
	if not item_codes:
		return {}
	price_list = _price_list()
	if not price_list:
		return {}
	today = getdate(nowdate())
	rows = frappe.get_all(
		"Item Price",
		filters={"item_code": ["in", list(item_codes)], "price_list": price_list, "selling": 1},
		fields=["item_code", "price_list_rate", "valid_from", "valid_upto"],
		limit_page_length=1000,
	)
	prices = {}
	for row in rows:
		if row.valid_from and getdate(row.valid_from) > today:
			continue
		if row.valid_upto and getdate(row.valid_upto) < today:
			continue
		prices[row.item_code] = flt(row.price_list_rate)
	return prices


def _catalog_records(group=None, size=None, color=None, min_price=None, max_price=None, q=None, limit=None):
	templates = frappe.get_all(
		"Item",
		filters={"has_variants": 1, "is_sales_item": 1, "disabled": 0},
		fields=["name", "item_name", "item_group", "brand", "image", "description"],
		order_by="item_group asc, item_name asc",
	)
	if group:
		templates = [row for row in templates if row.item_group == group]

	if not templates:
		return []

	names = [row.name for row in templates]
	website_items = frappe.get_all(
		"Website Item",
		filters={"item_code": ["in", names], "published": 1},
		fields=["item_code", "web_item_name", "website_image", "thumbnail", "short_description", "route"],
	)
	website_by_item = {row.item_code: row for row in website_items}
	templates = [row for row in templates if row.name in website_by_item]
	names = [row.name for row in templates]
	if not names:
		return []

	variants = frappe.get_all(
		"Item",
		filters={"variant_of": ["in", names], "disabled": 0, "is_sales_item": 1},
		fields=["name", "variant_of", "image"],
		limit_page_length=1000,
	)
	variant_names = [row.name for row in variants]
	attributes = frappe.get_all(
		"Item Variant Attribute",
		filters={"parent": ["in", variant_names]},
		fields=["parent", "attribute", "attribute_value"],
		limit_page_length=1000,
	) if variant_names else []
	attrs_by_variant = {}
	for row in attributes:
		attrs_by_variant.setdefault(row.parent, {})[row.attribute] = row.attribute_value
	variants_by_template = {}
	for variant in variants:
		variant.attributes = attrs_by_variant.get(variant.name, {})
		variants_by_template.setdefault(variant.variant_of, []).append(variant)

	prices = _price_map(variant_names)
	rules = _active_pricing_rules()
	search_needle = (q or "").strip().lower()
	out = []
	for item in templates:
		item_variants = variants_by_template.get(item.name, [])
		if not item_variants:
			continue
		sizes = sorted({v.attributes.get("Kích cỡ") for v in item_variants if v.attributes.get("Kích cỡ")})
		colors = sorted({v.attributes.get("Màu") for v in item_variants if v.attributes.get("Màu")})
		if size and size not in sizes:
			continue
		if color and color not in colors:
			continue
		variant_prices = [prices[v.name] for v in item_variants if v.name in prices]
		base_price = min(variant_prices) if variant_prices else None
		if min_price not in (None, "") and (base_price is None or base_price < flt(min_price)):
			continue
		if max_price not in (None, "") and (base_price is None or base_price > flt(max_price)):
			continue
		offer = _item_offer(item, rules, base_price) if base_price is not None else {}
		price = offer.get("sale_price", base_price)
		web = website_by_item[item.name]
		item_display_name = web.web_item_name or item.item_name
		item_desc = web.short_description or item.description
		if search_needle:
			haystack = " ".join(
				str(part or "")
				for part in (item.name, item_display_name, item.item_name, item.item_group, item_desc)
			).lower()
			if search_needle not in haystack:
				continue
		out.append(
			{
				"item_code": item.name,
				"item_name": item_display_name,
				"item_group": item.item_group,
				"image": web.website_image or web.thumbnail or item.image or "/assets/omni_retail/images/product-placeholder.svg",
				"short_description": item_desc,
				"route": web.route,
				"url": f"/product?item_code={quote(item.name)}",
				"price": price,
				"price_text": format_vnd(price) if price is not None else "Liên hệ",
				"original_price": offer.get("original_price"),
				"original_price_text": format_vnd(offer["original_price"]) if offer.get("original_price") else None,
				"offer": offer.get("title"),
				"sizes": sizes,
				"colors": colors,
			}
		)
	return out[:cint(limit)] if limit else out


def _active_pricing_rules():
	today = getdate(nowdate())
	rules = frappe.get_all(
		"Pricing Rule",
		filters={"selling": 1, "disable": 0},
		fields=[
			"name",
			"title",
			"apply_on",
			"rate_or_discount",
			"discount_percentage",
			"discount_amount",
			"valid_from",
			"valid_upto",
			"min_amt",
			"coupon_code_based",
		],
		order_by="modified desc",
		limit_page_length=50,
	)
	rules = [
		row
		for row in rules
		if (not row.valid_from or getdate(row.valid_from) <= today)
		and (not row.valid_upto or getdate(row.valid_upto) >= today)
	]
	meta = frappe.get_meta("Pricing Rule")
	item_code_doctype = meta.get_field("items").options
	item_group_doctype = meta.get_field("item_groups").options
	brand_doctype = meta.get_field("brands").options
	names = [rule.name for rule in rules]
	item_codes = frappe.get_all(
		item_code_doctype,
		filters={"parent": ["in", names]},
		fields=["parent", "item_code"],
		limit_page_length=1000,
	) if names else []
	item_groups = frappe.get_all(
		item_group_doctype,
		filters={"parent": ["in", names]},
		fields=["parent", "item_group"],
		limit_page_length=1000,
	) if names else []
	brands = frappe.get_all(
		brand_doctype,
		filters={"parent": ["in", names]},
		fields=["parent", "brand"],
		limit_page_length=1000,
	) if names else []
	for rule in rules:
		rule.item_codes = {row.item_code for row in item_codes if row.parent == rule.name}
		rule.item_groups = {row.item_group for row in item_groups if row.parent == rule.name}
		rule.brands = {row.brand for row in brands if row.parent == rule.name}
	return rules


def _item_offer(item, rules, base_price):
	for rule in rules:
		if cint(rule.coupon_code_based) or rule.apply_on == "Transaction":
			continue
		if rule.apply_on == "Item Code" and item.name not in rule.item_codes:
			continue
		if rule.apply_on == "Item Group" and item.item_group not in rule.item_groups:
			continue
		if rule.apply_on == "Brand" and item.brand not in rule.brands:
			continue
		discount = 0
		if rule.rate_or_discount == "Discount Percentage":
			discount = flt(base_price) * flt(rule.discount_percentage) / 100
		elif rule.rate_or_discount == "Discount Amount":
			discount = flt(rule.discount_amount)
		if discount > 0 and base_price > discount:
			return {
				"title": rule.title or rule.name,
				"original_price": base_price,
				"sale_price": base_price - discount,
			}
	return {}


def _active_events():
	today = getdate(nowdate())
	rows = frappe.get_all(
		"Seasonal Event",
		filters={"is_active": 1},
		fields=["event_name", "event_type", "from_date", "to_date", "recurring_yearly", "affected_item_groups", "impact_note"],
		order_by="from_date asc",
	)
	active = []
	for event in rows:
		start, end = getdate(event.from_date), getdate(event.to_date)
		if cint(event.recurring_yearly):
			current = (today.month, today.day)
			begin = (start.month, start.day)
			finish = (end.month, end.day)
			is_active = begin <= current <= finish if begin <= finish else current >= begin or current <= finish
		else:
			is_active = start <= today <= end
		if is_active:
			active.append(event)
	return active


def get_active_stores():
	return frappe.get_all(
		"Retail Store",
		filters={"is_active": 1},
		fields=["store_name", "address", "phone"],
		order_by="store_name asc",
		limit_page_length=10,
	)


@frappe.whitelist(allow_guest=True)
def get_store_locations():
	return get_active_stores()


def get_home_data():
	products = {row["item_code"]: row for row in _catalog_records(limit=100)}
	best_sellers = frappe.db.sql(
		"""
		SELECT item.variant_of AS template, SUM(sold.qty) AS qty
		FROM (
			SELECT sii.item_code, sii.qty
			FROM `tabSales Invoice Item` sii
			INNER JOIN `tabSales Invoice` si ON si.name = sii.parent
			WHERE si.docstatus = 1 AND IFNULL(si.is_return, 0) = 0
				AND si.posting_date >= DATE_SUB(CURDATE(), INTERVAL 90 DAY)
			UNION ALL
			SELECT pii.item_code, pii.qty
			FROM `tabPOS Invoice Item` pii
			INNER JOIN `tabPOS Invoice` pi ON pi.name = pii.parent
			WHERE pi.docstatus = 1 AND IFNULL(pi.is_return, 0) = 0
				AND pi.posting_date >= DATE_SUB(CURDATE(), INTERVAL 90 DAY)
		) sold
		INNER JOIN `tabItem` item ON item.name = sold.item_code
		WHERE IFNULL(item.variant_of, '') != ''
		GROUP BY item.variant_of
		ORDER BY qty DESC
		LIMIT 8
		""",
		as_dict=True,
	)
	popular = [products[row.template] for row in best_sellers if row.template in products]
	if not popular:
		popular = list(products.values())[:8]
	groups = sorted({row["item_group"] for row in products.values() if row["item_group"]})
	active_rules = _active_pricing_rules()
	rule_names = [rule.name for rule in active_rules]
	coupon_by_rule = {}
	if rule_names:
		for c in frappe.get_all(
			"Coupon Code",
			filters={"pricing_rule": ["in", rule_names]},
			fields=["coupon_code", "pricing_rule"],
			limit_page_length=100,
		):
			if c.pricing_rule and c.coupon_code and c.pricing_rule not in coupon_by_rule:
				coupon_by_rule[c.pricing_rule] = c.coupon_code
	offers = []
	for rule in active_rules:
		if rule.apply_on == "Transaction" and rule.min_amt:
			description = f"Ưu đãi cho đơn từ {format_vnd(rule.min_amt)}"
		elif rule.rate_or_discount == "Discount Percentage" and rule.discount_percentage:
			description = f"Giảm {flt(rule.discount_percentage):g}%"
		elif rule.rate_or_discount == "Discount Amount" and rule.discount_amount:
			description = f"Giảm {format_vnd(rule.discount_amount)}"
		else:
			description = "Ưu đãi đang áp dụng"
		offers.append(
			{
				"title": rule.title or rule.name,
				"description": description,
				"coupon_code": coupon_by_rule.get(rule.name),
			}
		)
		if len(offers) == 6:
			break
	stores = get_active_stores()
	return {
		"events": _active_events(),
		"groups": groups,
		"best_sellers": popular,
		"offers": offers,
		"stores": stores,
	}


DEFAULT_PAGE_SIZE = 8
ALLOWED_PAGE_SIZES = (8, 12, 16, 24)


def _shop_url(filters, page=1, per_page=DEFAULT_PAGE_SIZE):
	params = []
	for key in ("q", "group", "size", "color", "min_price", "max_price"):
		val = filters.get(key)
		if val not in (None, ""):
			params.append((key, str(val)))
	if per_page and per_page != DEFAULT_PAGE_SIZE:
		params.append(("per_page", str(per_page)))
	if page and page > 1:
		params.append(("page", str(page)))
	return f"/shop?{urlencode(params)}" if params else "/shop"


def _page_numbers(current, total_pages):
	if total_pages <= 7:
		return list(range(1, total_pages + 1))
	pages = [1]
	start = max(2, current - 1)
	end = min(total_pages - 1, current + 1)
	if start > 2:
		pages.append(None)
	pages.extend(range(start, end + 1))
	if end < total_pages - 1:
		pages.append(None)
	pages.append(total_pages)
	return pages


def paginate_catalog(items, page=1, per_page=DEFAULT_PAGE_SIZE, filters=None):
	filters = filters or {}
	size = cint(per_page) or DEFAULT_PAGE_SIZE
	if size not in ALLOWED_PAGE_SIZES:
		size = DEFAULT_PAGE_SIZE
	total = len(items)
	total_pages = max(1, math.ceil(total / size)) if total else 1
	current = max(1, min(cint(page) or 1, total_pages))
	start = (current - 1) * size
	end = start + size
	page_items = items[start:end]

	pages = []
	for num in _page_numbers(current, total_pages):
		if num is None:
			pages.append({"is_ellipsis": True})
		else:
			pages.append(
				{
					"number": num,
					"url": _shop_url(filters, page=num, per_page=size),
					"is_current": num == current,
					"is_ellipsis": False,
				}
			)

	return page_items, {
		"page": current,
		"per_page": size,
		"per_page_options": list(ALLOWED_PAGE_SIZES),
		"total": total,
		"total_pages": total_pages,
		"start_idx": start + 1 if total else 0,
		"end_idx": min(end, total),
		"has_prev": current > 1,
		"has_next": current < total_pages,
		"prev_url": _shop_url(filters, page=current - 1, per_page=size) if current > 1 else None,
		"next_url": _shop_url(filters, page=current + 1, per_page=size) if current < total_pages else None,
		"pages": pages,
	}


def get_catalog_data(filters=None):
	filters = filters or {}
	all_matching = _catalog_records(
		group=filters.get("group"),
		size=filters.get("size"),
		color=filters.get("color"),
		min_price=filters.get("min_price"),
		max_price=filters.get("max_price"),
		q=filters.get("q"),
		limit=None,
	)
	has_active_filter = any(filters.get(k) not in (None, "") for k in ("q", "group", "size", "color", "min_price", "max_price"))
	all_for_groups = _catalog_records(limit=None) if has_active_filter else all_matching
	products, pagination = paginate_catalog(
		all_matching,
		page=filters.get("page"),
		per_page=filters.get("per_page"),
		filters=filters,
	)
	return {
		"products": products,
		"pagination": pagination,
		"groups": sorted({row["item_group"] for row in all_for_groups if row["item_group"]}),
		"sizes": ["S", "M", "L", "XL"],
		"colors": sorted(
			{
				row.attribute_value
				for row in frappe.get_all(
					"Item Variant Attribute",
					filters={"attribute": "Màu"},
					fields=["attribute_value"],
					limit_page_length=1000,
				)
				if row.attribute_value
			}
		),
		"filters": filters,
	}


def _product_template(item_code):
	if not item_code:
		frappe.throw("Vui lòng chọn sản phẩm.")
	item = frappe.db.get_value(
		"Item",
		item_code,
		["name", "item_name", "item_group", "brand", "image", "description", "has_variants", "variant_of"],
		as_dict=True,
	)
	if not item:
		frappe.throw("Không tìm thấy sản phẩm.")
	template_code = item.name if cint(item.has_variants) else item.variant_of
	if not template_code:
		frappe.throw("Sản phẩm này chưa có biến thể để bán.")
	website = frappe.db.get_value(
		"Website Item",
		{"item_code": template_code, "published": 1},
		["web_item_name", "website_image", "thumbnail", "short_description", "route"],
		as_dict=True,
	)
	if not website:
		frappe.throw("Sản phẩm hiện không được mở bán trên website.")
	template = frappe.get_doc("Item", template_code)
	variants = frappe.get_all(
		"Item",
		filters={"variant_of": template_code, "disabled": 0, "is_sales_item": 1},
		fields=["name", "item_name", "image"],
		order_by="name asc",
	)
	attributes = frappe.get_all(
		"Item Variant Attribute",
		filters={"parent": ["in", [row.name for row in variants]]},
		fields=["parent", "attribute", "attribute_value"],
	) if variants else []
	by_variant = {}
	for row in attributes:
		by_variant.setdefault(row.parent, {})[row.attribute] = row.attribute_value
	for variant in variants:
		variant.attributes = by_variant.get(variant.name, {})
	if not variants:
		frappe.throw("Sản phẩm hiện chưa có biến thể.")
	return template, website, variants


def _variant_detail(template, website, variants, color=None, size=None):
	colors = sorted({v.attributes.get("Màu") for v in variants if v.attributes.get("Màu")})
	sizes = sorted({v.attributes.get("Kích cỡ") for v in variants if v.attributes.get("Kích cỡ")})
	selected_color = color if color in colors else (colors[0] if colors else None)
	selected_size = size if size in sizes else (sizes[0] if sizes else None)
	selected = next(
		(v for v in variants if v.attributes.get("Màu") == selected_color and v.attributes.get("Kích cỡ") == selected_size),
		variants[0],
	)
	price = _price_map([v.name for v in variants]).get(selected.name)
	stocks = frappe.db.sql(
		"""
		SELECT store.store_name, store.address, COALESCE(SUM(bin.actual_qty), 0) AS actual_qty
		FROM `tabRetail Store` store
		LEFT JOIN `tabBin` bin ON bin.warehouse = store.warehouse AND bin.item_code = %s
		WHERE store.is_active = 1
		GROUP BY store.name, store.store_name, store.address
		ORDER BY store.store_name
		""",
		(selected.name,),
		as_dict=True,
	)
	return {
		"item_code": selected.name,
		"item_name": selected.item_name,
		"color": selected.attributes.get("Màu"),
		"size": selected.attributes.get("Kích cỡ"),
		"price": price,
		"price_text": format_vnd(price) if price is not None else "Liên hệ",
		"colors": colors,
		"sizes": sizes,
		"stores": stocks,
		"image": selected.image or website.website_image or website.thumbnail or template.image or "/assets/omni_retail/images/product-placeholder.svg",
	}


def apply_offer_to_detail(detail, offer):
	"""Gán giá sau khuyến mãi cho biến thể, giống cách danh mục hiển thị.

	Trước đây chỉ gán original_price nên trang chi tiết hiện "giá gốc gạch giá gốc".
	"""
	if not offer:
		return detail
	offer["original_price_text"] = format_vnd(offer["original_price"])
	detail.update(
		{
			"price": offer["sale_price"],
			"price_text": format_vnd(offer["sale_price"]),
			"original_price": offer["original_price"],
			"original_price_text": offer["original_price_text"],
			"offer_title": offer["title"],
		}
	)
	return detail


def _variant_offer(template, detail):
	if detail["price"] is None:
		return {}
	return _item_offer(template, _active_pricing_rules(), detail["price"])


def get_product_data(item_code, color=None, size=None):
	template, website, variants = _product_template(item_code)
	detail = _variant_detail(template, website, variants, color, size)
	offer = _variant_offer(template, detail)
	apply_offer_to_detail(detail, offer)
	return {
		"product": {
			"item_code": template.name,
			"item_name": website.web_item_name or template.item_name,
			"item_group": template.item_group,
			"description": website.short_description or template.description or "",
			"image": website.website_image or website.thumbnail or template.image or "/assets/omni_retail/images/product-placeholder.svg",
		},
		"variant": detail,
		"offer": offer,
		"size_guide": detail["sizes"],
	}


@frappe.whitelist(allow_guest=True)
def get_variant_details(item_code, color=None, size=None):
	template, website, variants = _product_template(item_code)
	detail = _variant_detail(template, website, variants, color, size)
	return apply_offer_to_detail(detail, _variant_offer(template, detail))


def format_vnd(value):
	return f"{flt(value):,.0f}".replace(",", ".") + " đ"


def _latest_return_request(so_name):
	if not frappe.db.exists("DocType", "Return Request"):
		return None
	rows = frappe.get_all(
		"Return Request",
		filters={"sales_order": so_name},
		fields=[
			"name",
			"request_type",
			"status",
			"return_method",
			"return_store",
			"reason",
			"customer_note",
			"refund_method",
			"refund_amount",
			"bank_name",
			"bank_account_no",
			"bank_account_name",
			"review_note",
			"refund_reference",
			"posting_date",
		],
		order_by="creation desc",
		limit=1,
	)
	if not rows:
		return None
	rr = rows[0]
	if rr.get("return_store"):
		st = frappe.db.get_value(
			"Retail Store", rr.return_store, ["store_name", "address", "phone"], as_dict=True
		)
		if st:
			rr["return_store_name"] = st.store_name
			rr["return_store_address"] = st.address
			rr["return_store_phone"] = st.phone
	return rr


def _tracking_payload(so):
	from omni_retail.omni_retail.doctype.return_request.return_request import (
		ACTIVE_REQUEST_STATUSES,
		validate_cancel_eligibility,
		validate_return_eligibility,
	)

	steps = (
		[PENDING, PROCESSING, READY_PICKUP, DONE]
		if so.omni_delivery_method == DELIVERY_PICKUP
		else [PENDING, PROCESSING, READY_SHIP, SHIPPING, DONE]
	)
	logs = frappe.get_all(
		"Order Status Log",
		filters={"sales_order": so.name},
		fields=["from_status", "to_status", "log_time", "note"],
		order_by="log_time asc, creation asc",
	)
	settings = frappe.get_cached_doc("Omni Retail Settings")
	return_window = cint(settings.return_window_days) or 7
	rr = _latest_return_request(so.name)
	has_active_rr = bool(rr and rr.get("status") in ACTIVE_REQUEST_STATUSES)
	can_ret, _ = validate_return_eligibility(so.omni_status, so.get("omni_delivered_at"), return_window)
	can_can, _ = validate_cancel_eligibility(so.omni_status)

	stores = frappe.get_all(
		"Retail Store",
		filters={"is_active": 1},
		fields=["name", "store_name", "address", "phone"],
		order_by="store_name asc",
	)

	payload = {
		"name": so.name,
		"status": so.omni_status,
		"steps": steps,
		"delivery_method": so.omni_delivery_method,
		"payment_method": so.omni_payment_method,
		"payment_confirmed": cint(so.omni_payment_confirmed),
		"grand_total": flt(so.rounded_total or so.grand_total),
		"refund_required": cint(so.get("omni_refund_required")),
		"logs": logs,
		"can_cancel": so.omni_status == PENDING and not cint(so.omni_payment_confirmed) and not has_active_rr,
		"can_request_cancel": bool(can_can and not has_active_rr),
		"can_request_return": bool(can_ret and not has_active_rr),
		"return_window_days": return_window,
		"return_stores": stores,
		"return_request": rr,
	}
	if so.omni_delivery_method == DELIVERY_PICKUP and so.omni_pickup_store:
		payload["store"] = frappe.db.get_value(
			"Retail Store", so.omni_pickup_store, ["store_name", "address"], as_dict=True
		)
	if so.omni_payment_method == PAY_TRANSFER and not cint(so.omni_payment_confirmed) and so.omni_status not in (CANCELLED, RETURNED):
		from omni_retail.payments import payos

		payos_cfg = payos.get_config()
		if payos_cfg.enabled:
			link = payos.create_payos_payment(so)
			if link and link.get("paid"):
				payload["payment_confirmed"] = 1
			elif link:
				payload.update(
					{
						"payment_provider": "payos",
						"payos_checkout_url": link.get("checkout_url"),
						"payos_order_code": link.get("order_code"),
						"payos_qr_code": link.get("qr_code"),
						"payos_account_number": link.get("account_number"),
						"payos_account_name": link.get("account_name"),
						"vietqr_url": link.get("vietqr_url"),
						"payment_amount": link.get("payment_amount"),
						"payment_content": link.get("payment_content"),
					}
				)
			else:
				payload["payment_setup_required"] = True
		else:
			payload["payment_setup_required"] = True
	return payload


def _verify_order_access(so, contact):
	if not cint(so.omni_is_online) or so.docstatus != 1:
		frappe.throw("Không tìm thấy đơn hàng online.")
	user = frappe.session.user
	if user != "Guest":
		from omni_retail.orders.service import customer_of_user

		if customer_of_user(user) == so.customer or "System Manager" in frappe.get_roles(user):
			return False
	if not contact:
		frappe.throw("Vui lòng nhập email hoặc số điện thoại dùng khi đặt hàng.", frappe.PermissionError)
	contact = contact.strip()
	allowed = {
		(so.get("contact_email") or "").strip().lower(),
		(so.get("contact_mobile") or "").strip(),
		(so.get("contact_phone") or "").strip(),
	}
	address_name = so.get("shipping_address_name") or so.get("customer_address")
	if address_name:
		address_phone = frappe.db.get_value("Address", address_name, "phone")
		if address_phone:
			allowed.add(address_phone.strip())
	if contact.lower() not in allowed and re.sub(r"\D", "", contact) not in {
		re.sub(r"\D", "", value) for value in allowed if value
	}:
		frappe.throw("Thông tin xác minh không khớp với đơn hàng.", frappe.PermissionError)
	return True


@frappe.whitelist(allow_guest=True, methods=["POST"])
def lookup_order(order_name, contact=None):
	if not frappe.db.exists("Sales Order", order_name):
		frappe.throw("Không tìm thấy đơn hàng.")
	so = frappe.get_doc("Sales Order", order_name)
	_verify_order_access(so, contact)
	return _tracking_payload(so)


@frappe.whitelist(allow_guest=True, methods=["POST"])
def cancel_order(order_name, contact=None):
	if not frappe.db.exists("Sales Order", order_name):
		frappe.throw("Không tìm thấy đơn hàng.")
	so = frappe.get_doc("Sales Order", order_name)
	use_system_transition = _verify_order_access(so, contact)
	if so.omni_status != PENDING:
		frappe.throw("Chỉ có thể hủy đơn khi đang Chờ xác nhận.")
	from omni_retail.orders.state_machine import transition

	transition(
		so.name,
		CANCELLED,
		actor=frappe.session.user,
		reason="Khách hàng yêu cầu hủy đơn.",
		system=use_system_transition,
	)
	return _tracking_payload(frappe.get_doc("Sales Order", so.name))


@frappe.whitelist(allow_guest=True, methods=["POST"])
def submit_return_request(
	order_name,
	contact=None,
	request_type="Trả hàng hoàn tiền",
	return_method=None,
	return_store=None,
	reason=None,
	customer_note=None,
	refund_method=None,
	bank_name=None,
	bank_account_no=None,
	bank_account_name=None,
):
	"""Khách hàng gửi yêu cầu hủy đơn (chờ quản lý duyệt) hoặc trả hàng hoàn tiền (Online / BORIS tại chi nhánh)."""
	if not frappe.db.exists("Sales Order", order_name):
		frappe.throw("Không tìm thấy đơn hàng.")
	so = frappe.get_doc("Sales Order", order_name)
	_verify_order_access(so, contact)

	rr = frappe.get_doc(
		{
			"doctype": "Return Request",
			"sales_order": so.name,
			"request_type": request_type,
			"return_method": return_method,
			"return_store": return_store,
			"reason": reason or "Khác",
			"customer_note": (customer_note or "").strip(),
			"refund_method": refund_method,
			"bank_name": (bank_name or "").strip(),
			"bank_account_no": (bank_account_no or "").strip(),
			"bank_account_name": (bank_account_name or "").strip(),
		}
	)
	rr.flags.ignore_permissions = True
	rr.insert()
	return _tracking_payload(frappe.get_doc("Sales Order", so.name))
