"""API POS gom biến thể theo (Sản phẩm mẫu + Màu) để nhân viên bấm chọn Size khi bán tại quầy."""

import json
import re
from urllib.parse import quote, urlencode

import frappe
from frappe.utils import cint, flt

SIZE_ORDER = {"XXS": 0, "XS": 1, "S": 2, "M": 3, "L": 4, "XL": 5, "XXL": 6, "2XL": 6, "3XL": 7}


def _size_sort_key(size_value):
	s = str(size_value or "").strip().upper()
	if s in SIZE_ORDER:
		return (0, SIZE_ORDER[s], s)
	try:
		return (1, float(s), s)
	except ValueError:
		return (2, 0, s)


def group_pos_items_by_color(raw_items, item_meta, variant_attrs, search_term=""):
	"""Gom danh sách item POS phẳng thành các thẻ theo (template_code, color).

	Hàm thuần Python (không truy vấn DB) để dễ unit test.
	"""
	groups = {}
	ordered_keys = []
	q = str(search_term or "").strip().lower()

	for row in raw_items or ():
		code = row.get("item_code")
		if not code:
			continue
		meta = item_meta.get(code) or {}
		template_code = meta.get("variant_of") or code
		template_name = meta.get("template_name") or row.get("item_name") or code
		item_group = meta.get("item_group") or row.get("item_group") or ""
		attrs = variant_attrs.get(code) or {}
		color = (attrs.get("Màu") or attrs.get("Color") or "").strip()
		size = (attrs.get("Kích cỡ") or attrs.get("Size") or "").strip()

		is_variant = bool(meta.get("variant_of"))
		group_key = f"{template_code}::{color}" if is_variant else code

		if group_key not in groups:
			ordered_keys.append(group_key)
			groups[group_key] = {
				"group_key": group_key,
				"item_code": code,
				"template_code": template_code,
				"item_name": template_name,
				"item_group": item_group,
				"color": color,
				"item_image": row.get("item_image") or meta.get("template_image") or "",
				"currency": row.get("currency") or "VND",
				"uom": row.get("uom") or row.get("stock_uom") or "Cái",
				"stock_uom": row.get("stock_uom") or row.get("uom") or "Cái",
				"is_stock_item": cint(row.get("is_stock_item", 1)),
				"price_list_rate": flt(row.get("price_list_rate")),
				"min_rate": flt(row.get("price_list_rate")),
				"max_rate": flt(row.get("price_list_rate")),
				"actual_qty": 0.0,
				"variants": [],
				"exact_match_code": None,
			}

		grp = groups[group_key]
		rate = flt(row.get("price_list_rate"))
		qty = flt(row.get("actual_qty"))
		grp["actual_qty"] += qty
		if rate > 0:
			if grp["min_rate"] <= 0 or rate < grp["min_rate"]:
				grp["min_rate"] = rate
			if rate > grp["max_rate"]:
				grp["max_rate"] = rate
			grp["price_list_rate"] = grp["min_rate"]
		if not grp["item_image"] and row.get("item_image"):
			grp["item_image"] = row.get("item_image")

		variant_entry = {
			"item_code": code,
			"item_name": row.get("item_name") or template_name,
			"size": size or "Free",
			"color": color,
			"actual_qty": qty,
			"price_list_rate": rate,
			"currency": row.get("currency") or grp["currency"],
			"uom": row.get("uom") or grp["uom"],
			"stock_uom": row.get("stock_uom") or grp["stock_uom"],
			"batch_no": row.get("batch_no"),
			"serial_no": row.get("serial_no"),
			"barcode": row.get("barcode"),
			"is_stock_item": cint(row.get("is_stock_item", 1)),
		}
		grp["variants"].append(variant_entry)

		if q and (code.lower() == q or str(row.get("barcode") or "").lower() == q):
			grp["exact_match_code"] = code

	result = []
	for key in ordered_keys:
		grp = groups[key]
		grp["variants"].sort(key=lambda v: _size_sort_key(v["size"]))
		result.append(grp)
	return result


@frappe.whitelist()
def get_grouped_items(start=0, page_length=100, price_list=None, item_group=None, search_term="", pos_profile=None):
	"""Lấy danh sách sản phẩm POS gom theo (Mẫu + Màu), kèm danh sách Size & tồn kho thực tế."""
	from erpnext.selling.page.point_of_sale.point_of_sale import get_items as erpnext_get_items

	# Lấy đủ tất cả biến thể từ API chuẩn của ERPNext (giữ nguyên logic giá, kho POS, batch, barcode)
	raw_res = erpnext_get_items(
		start=0,
		page_length=500,
		price_list=price_list,
		item_group=item_group,
		search_term=search_term or "",
		pos_profile=pos_profile,
	)
	raw_items = (raw_res or {}).get("items") or []

	item_codes = [r.get("item_code") for r in raw_items if r.get("item_code")]
	item_meta = {}
	variant_attrs = {}

	if item_codes:
		rows = frappe.get_all(
			"Item",
			filters={"name": ["in", item_codes]},
			fields=["name", "item_name", "variant_of", "item_group", "image"],
			limit_page_length=1000,
		)
		template_codes = sorted({r.variant_of for r in rows if r.variant_of})
		template_map = {}
		if template_codes:
			t_rows = frappe.get_all(
				"Item",
				filters={"name": ["in", template_codes]},
				fields=["name", "item_name", "item_group", "image"],
				limit_page_length=500,
			)
			template_map = {t.name: t for t in t_rows}

		for r in rows:
			t = template_map.get(r.variant_of) if r.variant_of else None
			item_meta[r.name] = {
				"variant_of": r.variant_of,
				"template_name": t.item_name if t else r.item_name,
				"template_image": (t.image if t else r.image) or "",
				"item_group": (t.item_group if t else r.item_group) or "",
			}

		attr_rows = frappe.get_all(
			"Item Variant Attribute",
			filters={"parent": ["in", item_codes]},
			fields=["parent", "attribute", "attribute_value"],
			limit_page_length=2000,
		)
		for a in attr_rows:
			variant_attrs.setdefault(a.parent, {})[a.attribute] = a.attribute_value

	grouped = group_pos_items_by_color(raw_items, item_meta, variant_attrs, search_term=search_term)

	# Lấy danh sách nhóm sản phẩm con để hiển thị thanh pill lọc nhanh trên POS
	item_groups = _get_pos_item_groups(pos_profile)

	start = cint(start)
	page_length = cint(page_length) or 100
	return {
		"items": grouped[start : start + page_length],
		"total_groups": len(grouped),
		"item_groups": item_groups,
	}


def _get_pos_item_groups(pos_profile=None):
	groups = []
	if pos_profile and frappe.db.exists("POS Profile", pos_profile):
		groups = frappe.get_all(
			"POS Item Group",
			filters={"parent": pos_profile},
			pluck="item_group",
			order_by="idx asc",
		)
	if not groups:
		groups = frappe.db.sql_list(
			"""
			SELECT DISTINCT item_group
			FROM `tabItem`
			WHERE disabled = 0 AND is_sales_item = 1 AND has_variants = 0
				AND item_group IS NOT NULL AND item_group != ''
			ORDER BY item_group ASC
			"""
		)
	return groups


BIN_TO_BANK_NAME = {
	"970422": "MB Bank",
	"970436": "Vietcombank",
	"970407": "Techcombank",
	"970416": "ACB",
	"970418": "BIDV",
	"970415": "VietinBank",
	"970423": "TPBank",
	"970432": "VPBank",
	"970403": "Sacombank",
	"970441": "VIB",
	"970443": "SHB",
	"970426": "MSB",
	"970448": "OCB",
	"970437": "HDBank",
	"970431": "Eximbank",
	"970449": "LPBank",
	"970440": "SeABank",
	"970405": "Agribank",
	"970428": "Nam A Bank",
	"970425": "ABBank",
	"970409": "Bac A Bank",
	"546034": "CAKE by VPBank",
	"963388": "Timo",
}


def _create_or_reuse_pos_payos_qr(amt, raw_name, customer_name=None):
	"""Tạo hoặc tái sử dụng link thanh toán động PayOS cho hóa đơn POS tại quầy."""
	import requests

	from omni_retail.payments import payos

	cfg = payos.get_config()
	if not cfg.enabled or amt < 1000:
		return None

	inv_key = raw_name or f"USER-{frappe.session.user}"
	cache_key = f"omni_pos_payos_link:{inv_key}:{amt}"
	cached = frappe.cache().get_value(cache_key)
	if isinstance(cached, dict) and cached.get("order_code"):
		order_code = str(cached["order_code"])
		if frappe.cache().get_value(f"omni_pos_payos_paid:{order_code}"):
			return {**cached, "paid": True}
		info = payos._fetch_payment_request_info(order_code, cfg)
		if info and info.get("status") == "PAID":
			return {**cached, "paid": True}
		if info is None or info.get("status") == "PENDING":
			return cached

	order_code = payos._generate_order_code(raw_name or "POS")
	clean_tail = re.sub(r"[^A-Z0-9]", "", (raw_name or "POS").upper())[-12:] or str(order_code)[-8:]
	description = f"POS {clean_tail}"[:25]
	return_url = f"{cfg.public_base_url}/app/point-of-sale"
	cancel_url = f"{cfg.public_base_url}/app/point-of-sale"
	signature = payos.sign_payment_request(
		amt, cancel_url, description, order_code, return_url, cfg.checksum_key
	)

	body = {
		"orderCode": order_code,
		"amount": amt,
		"description": description,
		"buyerName": str(customer_name or "Khach mua tai quay")[:100],
		"returnUrl": return_url,
		"cancelUrl": cancel_url,
		"signature": signature,
	}

	try:
		resp = requests.post(
			f"{payos.PAYOS_API_BASE}/v2/payment-requests",
			headers=payos._headers(cfg),
			json=body,
			timeout=15,
		)
		res_json = resp.json() if resp.content else {}
	except Exception as exc:
		frappe.log_error(title="omni_retail: lỗi kết nối PayOS POS", message=str(exc))
		return None

	if resp.status_code >= 400 or str(res_json.get("code")) != "00":
		frappe.log_error(
			title="omni_retail: lỗi tạo QR PayOS POS",
			message=f"POS={raw_name} HTTP={resp.status_code} BODY={json.dumps(res_json, ensure_ascii=False)[:500]}",
		)
		return None

	data = res_json.get("data") or {}
	qr_raw = data.get("qrCode") or ""
	qr_svg_uri = payos.render_qr_svg_data_uri(qr_raw) if qr_raw else None
	bin_code = str(data.get("bin") or "").strip()
	acc_no = str(data.get("accountNumber") or "").strip()
	acc_name = str(data.get("accountName") or "").strip()
	memo = str(data.get("description") or description).strip()

	if not qr_svg_uri and bin_code and acc_no:
		path = f"{quote(bin_code, safe='')}-{quote(acc_no, safe='')}-qr_only.png"
		qr_svg_uri = f"https://img.vietqr.io/image/{path}?" + urlencode(
			{"amount": amt, "addInfo": memo, "accountName": acc_name}
		)

	payload = {
		"configured": True,
		"provider": "payos",
		"auto_complete": True,
		"paid": False,
		"order_code": str(order_code),
		"checkout_url": data.get("checkoutUrl") or "",
		"amount": int(round(flt(data.get("amount") or amt))),
		"qr_url": qr_svg_uri,
		"bank_id": BIN_TO_BANK_NAME.get(bin_code, bin_code or "Ngân hàng"),
		"account_no": acc_no,
		"account_name": acc_name,
		"memo": memo,
	}
	frappe.cache().set_value(cache_key, payload, expires_in_sec=1800)
	frappe.cache().set_value(
		f"omni_pos_payos_code:{order_code}",
		{"invoice_name": raw_name, "amount": amt, "user": frappe.session.user},
		expires_in_sec=3600,
	)
	return payload


@frappe.whitelist()
def get_pos_transfer_qr(amount=0, invoice_name=None, customer_name=None):
	"""Sinh mã QR chuyển khoản đúng theo số tiền hóa đơn POS (ưu tiên QR động PayOS tự động hoàn tất)."""
	amt = int(round(flt(amount)))
	raw_name = str(invoice_name or "").strip()

	if amt <= 0:
		return {
			"configured": True,
			"provider": "none",
			"auto_complete": False,
			"amount": 0,
			"qr_url": None,
			"bank_id": "",
			"account_no": "",
			"account_name": "",
			"memo": "",
		}

	# 1. Ưu tiên cổng PayOS để tự động nhận diện giao dịch & tự hoàn tất đơn POS
	payos_payload = _create_or_reuse_pos_payos_qr(amt, raw_name, customer_name=customer_name)
	if payos_payload:
		return payos_payload

	# 2. Dự phòng QR tĩnh từ Omni Retail Settings nếu chưa bật PayOS hoặc mất mạng
	settings = frappe.get_cached_doc("Omni Retail Settings")
	bank_id = (settings.get("vietqr_bank_id") or "").strip()
	account_no = (settings.get("vietqr_account_no") or "").strip()
	account_name = (settings.get("vietqr_account_name") or "").strip()

	if not all((bank_id, account_no, account_name)):
		return {
			"configured": False,
			"message": "Chưa cấu hình PayOS hoặc tài khoản ngân hàng trong Omni Retail Settings.",
		}

	memo = (
		"Thanh toan POS ClothShop"
		if (not raw_name or raw_name.lower().startswith("new-pos-invoice"))
		else f"POS {raw_name}"
	)
	path = f"{quote(bank_id, safe='')}-{quote(account_no, safe='')}-qr_only.png"
	query = urlencode(
		{
			"amount": amt,
			"addInfo": memo,
			"accountName": account_name,
		}
	)
	return {
		"configured": True,
		"provider": "static",
		"auto_complete": False,
		"paid": False,
		"amount": amt,
		"qr_url": f"https://img.vietqr.io/image/{path}?{query}",
		"bank_id": bank_id,
		"account_no": account_no,
		"account_name": account_name,
		"memo": memo,
	}


@frappe.whitelist()
def check_pos_payos_status(order_code):
	"""Kiểm tra trạng thái thanh toán PayOS cho hóa đơn POS tại quầy."""
	from omni_retail.payments import payos

	code = str(order_code or "").strip()
	if not code:
		return {"paid": False, "status": "EMPTY"}

	cached_paid = frappe.cache().get_value(f"omni_pos_payos_paid:{code}")
	if isinstance(cached_paid, dict):
		return {
			"paid": True,
			"status": "PAID",
			"order_code": code,
			"amount": cached_paid.get("amount"),
			"reference": cached_paid.get("reference") or f"PAYOS-{code}",
		}

	cfg = payos.get_config()
	if not cfg.enabled:
		return {"paid": False, "status": "PAYOS_DISABLED", "order_code": code}

	info = payos._fetch_payment_request_info(code, cfg)
	if not info:
		return {"paid": False, "status": "UNREACHABLE", "order_code": code}

	status = str(info.get("status") or "PENDING").upper()
	if status == "PAID":
		ref = payos._extract_reference(info, code)
		frappe.cache().set_value(
			f"omni_pos_payos_paid:{code}",
			{"amount": info.get("amount"), "reference": ref},
			expires_in_sec=3600,
		)
		return {
			"paid": True,
			"status": "PAID",
			"order_code": code,
			"amount": info.get("amount"),
			"reference": ref,
		}
	return {"paid": False, "status": status, "order_code": code}


def ensure_pos_promotions():
	"""Tạo bổ sung các chương trình khuyến mãi tự động (Mua 2 tặng 1, mua nhiều giảm giá...) và mã Coupon POS (idempotent)."""
	from frappe.utils import add_days, nowdate

	company = frappe.db.get_single_value("Global Defaults", "default_company") or "ClothShop"
	today = nowdate()
	valid_from = add_days(today, -7)
	valid_upto = add_days(today, 365)

	# 1. Các chương trình khuyến mãi TỰ ĐỘNG tại POS (không cần nhập mã)
	auto_rules = [
		{
			"title": "Quần short - Mua 2 tặng 1",
			"apply_on": "Item Group",
			"item_group": "Quần short",
			"price_or_product_discount": "Product",
			"min_qty": 2,
			"same_item": 1,
			"free_qty": 1,
			"is_recursive": 1,
			"recurse_for": 2,
			"rule_description": "Mua 2 quần short tặng 1 cùng loại miễn phí",
		},
		{
			"title": "Áo sơ mi - Mua từ 2 giảm 15%",
			"apply_on": "Item Group",
			"item_group": "Áo sơ mi",
			"price_or_product_discount": "Price",
			"rate_or_discount": "Discount Percentage",
			"min_qty": 2,
			"discount_percentage": 15,
			"rule_description": "Mua từ 2 áo sơ mi được giảm ngay 15%",
		},
		{
			"title": "Váy đầm - Mua từ 2 giảm 12%",
			"apply_on": "Item Group",
			"item_group": "Váy đầm",
			"price_or_product_discount": "Price",
			"rate_or_discount": "Discount Percentage",
			"min_qty": 2,
			"discount_percentage": 12,
			"rule_description": "Mua từ 2 váy đầm được giảm ngay 12%",
		},
		{
			"title": "Đơn từ 1.000.000đ - Giảm ngay 8%",
			"apply_on": "Transaction",
			"price_or_product_discount": "Price",
			"rate_or_discount": "Discount Percentage",
			"min_amt": 1000000,
			"discount_percentage": 8,
			"priority": "2",
			"has_priority": 1,
			"rule_description": "Tự động giảm 8% cho hóa đơn từ 1.000.000 đ",
		},
		{
			"title": "Đơn từ 2.000.000đ - Giảm ngay 250.000đ",
			"apply_on": "Transaction",
			"price_or_product_discount": "Price",
			"rate_or_discount": "Discount Amount",
			"min_amt": 2000000,
			"discount_amount": 250000,
			"priority": "3",
			"has_priority": 1,
			"rule_description": "Tự động giảm 250.000 đ cho hóa đơn từ 2.000.000 đ",
		},
	]

	created = []
	for spec in auto_rules:
		if frappe.db.exists("Pricing Rule", {"title": spec["title"]}):
			continue
		doc_data = {
			"doctype": "Pricing Rule",
			"title": spec["title"],
			"apply_on": spec["apply_on"],
			"price_or_product_discount": spec["price_or_product_discount"],
			"selling": 1,
			"buying": 0,
			"coupon_code_based": 0,
			"company": company,
			"currency": "VND",
			"valid_from": valid_from,
			"valid_upto": valid_upto,
			"min_qty": spec.get("min_qty", 0),
			"min_amt": spec.get("min_amt", 0),
			"same_item": spec.get("same_item", 0),
			"free_qty": spec.get("free_qty", 0),
			"is_recursive": spec.get("is_recursive", 0),
			"recurse_for": spec.get("recurse_for", 0),
			"rate_or_discount": spec.get("rate_or_discount", "Discount Percentage"),
			"discount_percentage": spec.get("discount_percentage", 0),
			"discount_amount": spec.get("discount_amount", 0),
			"apply_discount_on": "Grand Total",
			"has_priority": spec.get("has_priority", 0),
			"priority": spec.get("priority", ""),
			"rule_description": spec.get("rule_description", ""),
		}
		if spec.get("item_group") and frappe.db.exists("Item Group", spec["item_group"]):
			doc_data["item_groups"] = [{"item_group": spec["item_group"]}]
		pr = frappe.get_doc(doc_data)
		pr.insert(ignore_permissions=True)
		created.append(pr.title)

	# 2. Các mã Coupon áp dụng tại quầy POS & Webshop
	coupon_specs = [
		{
			"coupon_code": "GIAM10",
			"coupon_name": "Giảm 10% tại quầy",
			"rule_title": "Coupon GIAM10 - Giảm 10% đơn từ 200.000đ",
			"rate_or_discount": "Discount Percentage",
			"discount_percentage": 10,
			"min_amt": 200000,
		},
		{
			"coupon_code": "GIAM30K",
			"coupon_name": "Giảm 30.000đ đơn từ 250K",
			"rule_title": "Coupon GIAM30K - Giảm 30.000đ đơn từ 250.000đ",
			"rate_or_discount": "Discount Amount",
			"discount_amount": 30000,
			"min_amt": 250000,
		},
		{
			"coupon_code": "VIP100K",
			"coupon_name": "Khách VIP giảm 100.000đ",
			"rule_title": "Coupon VIP100K - Giảm 100.000đ đơn từ 1.000.000đ",
			"rate_or_discount": "Discount Amount",
			"discount_amount": 100000,
			"min_amt": 1000000,
		},
		{
			"coupon_code": "SALE20",
			"coupon_name": "Siêu ưu đãi giảm 20%",
			"rule_title": "Coupon SALE20 - Giảm 20% đơn từ 1.500.000đ",
			"rate_or_discount": "Discount Percentage",
			"discount_percentage": 20,
			"min_amt": 1500000,
		},
	]

	for c in coupon_specs:
		pr_name = frappe.db.get_value("Pricing Rule", {"title": c["rule_title"]}, "name")
		if not pr_name:
			pr = frappe.get_doc(
				{
					"doctype": "Pricing Rule",
					"title": c["rule_title"],
					"apply_on": "Transaction",
					"price_or_product_discount": "Price",
					"selling": 1,
					"buying": 0,
					"coupon_code_based": 1,
					"apply_multiple_pricing_rules": 0,
					"company": company,
					"currency": "VND",
					"valid_from": valid_from,
					"valid_upto": valid_upto,
					"min_amt": c.get("min_amt", 0),
					"rate_or_discount": c["rate_or_discount"],
					"discount_percentage": c.get("discount_percentage", 0),
					"discount_amount": c.get("discount_amount", 0),
					"apply_discount_on": "Grand Total",
				}
			)
			pr.insert(ignore_permissions=True)
			pr_name = pr.name

		if not frappe.db.exists("Coupon Code", {"coupon_code": c["coupon_code"]}):
			cc = frappe.get_doc(
				{
					"doctype": "Coupon Code",
					"coupon_name": c["coupon_name"],
					"coupon_type": "Promotional",
					"coupon_code": c["coupon_code"],
					"pricing_rule": pr_name,
					"valid_from": valid_from,
					"valid_upto": valid_upto,
					"maximum_use": 1000,
				}
			)
			cc.insert(ignore_permissions=True)
			created.append(f"Coupon {c['coupon_code']}")

	frappe.db.commit()
	return {"created": created}


@frappe.whitelist()
def get_pos_promotions():
	"""Trả về danh sách chương trình khuyến mãi tự động & mã Coupon đang có hiệu lực cho POS."""
	from frappe.utils import getdate, nowdate

	today = getdate(nowdate())

	# 1. Chương trình khuyến mãi tự động
	rules = frappe.get_all(
		"Pricing Rule",
		filters={"selling": 1, "disable": 0, "coupon_code_based": 0},
		fields=[
			"name",
			"title",
			"apply_on",
			"price_or_product_discount",
			"rate_or_discount",
			"discount_percentage",
			"discount_amount",
			"min_qty",
			"min_amt",
			"free_qty",
			"valid_from",
			"valid_upto",
		],
		order_by="creation desc",
		limit_page_length=30,
	)
	auto_promos = []
	for r in rules:
		if r.valid_from and getdate(r.valid_from) > today:
			continue
		if r.valid_upto and getdate(r.valid_upto) < today:
			continue
		auto_promos.append(
			{
				"name": r.name,
				"title": r.title or r.name,
				"is_free_item": r.price_or_product_discount == "Product",
				"min_qty": flt(r.min_qty),
				"min_amt": flt(r.min_amt),
				"free_qty": flt(r.free_qty),
				"discount_percentage": flt(r.discount_percentage),
				"discount_amount": flt(r.discount_amount),
			}
		)

	# 2. Mã Coupon đang hoạt động
	coupon_rows = frappe.get_all(
		"Coupon Code",
		fields=["name", "coupon_name", "coupon_code", "pricing_rule", "valid_from", "valid_upto", "maximum_use", "used"],
		order_by="creation asc",
		limit_page_length=30,
	)
	rule_names = [c.pricing_rule for c in coupon_rows if c.pricing_rule]
	rule_map = {}
	if rule_names:
		for pr in frappe.get_all(
			"Pricing Rule",
			filters={"name": ["in", rule_names], "disable": 0},
			fields=["name", "title", "rate_or_discount", "discount_percentage", "discount_amount", "min_amt"],
		):
			rule_map[pr.name] = pr

	coupons = []
	for c in coupon_rows:
		if c.valid_from and getdate(c.valid_from) > today:
			continue
		if c.valid_upto and getdate(c.valid_upto) < today:
			continue
		if cint(c.maximum_use) > 0 and cint(c.used) >= cint(c.maximum_use):
			continue
		pr = rule_map.get(c.pricing_rule)
		if not pr:
			continue
		if pr.rate_or_discount == "Discount Percentage" and flt(pr.discount_percentage) > 0:
			short_label = f"-{flt(pr.discount_percentage):g}%"
		elif flt(pr.discount_amount) > 0:
			amt_k = int(round(flt(pr.discount_amount) / 1000))
			short_label = f"-{amt_k}K" if amt_k >= 1 else f"-{int(flt(pr.discount_amount))}đ"
		else:
			short_label = "Ưu đãi"
		coupons.append(
			{
				"name": c.name,
				"coupon_code": c.coupon_code,
				"coupon_name": c.coupon_name,
				"short_label": short_label,
				"min_amt": flt(pr.min_amt),
				"discount_percentage": flt(pr.discount_percentage),
				"discount_amount": flt(pr.discount_amount),
				"title": pr.title or c.coupon_name,
			}
		)

	return {"auto_promos": auto_promos, "coupons": coupons}


@frappe.whitelist()
def validate_pos_coupon(coupon_code, net_total=0):
	"""Kiểm tra mã coupon trước khi áp dụng lên POS Invoice, trả về tên doc Coupon Code để gắn vào hóa đơn."""
	from frappe.utils import getdate, nowdate

	raw = str(coupon_code or "").strip()
	if not raw:
		return {"ok": False, "message": "Vui lòng nhập mã giảm giá."}

	row = frappe.db.sql(
		"""
		SELECT name, coupon_name, coupon_code, pricing_rule, valid_from, valid_upto, maximum_use, used
		FROM `tabCoupon Code`
		WHERE UPPER(coupon_code) = UPPER(%s) OR UPPER(name) = UPPER(%s)
		LIMIT 1
		""",
		(raw, raw),
		as_dict=True,
	)
	if not row:
		return {"ok": False, "message": f"Không tìm thấy mã giảm giá '{raw}'."}
	cc = row[0]

	today = getdate(nowdate())
	if cc.valid_from and getdate(cc.valid_from) > today:
		return {"ok": False, "message": f"Mã {cc.coupon_code} chưa tới ngày áp dụng."}
	if cc.valid_upto and getdate(cc.valid_upto) < today:
		return {"ok": False, "message": f"Mã {cc.coupon_code} đã hết hạn sử dụng."}
	if cint(cc.maximum_use) > 0 and cint(cc.used) >= cint(cc.maximum_use):
		return {"ok": False, "message": f"Mã {cc.coupon_code} đã hết lượt sử dụng."}

	if not cc.pricing_rule or not frappe.db.exists("Pricing Rule", cc.pricing_rule):
		return {"ok": False, "message": f"Mã {cc.coupon_code} chưa gắn quy tắc giảm giá."}

	pr = frappe.db.get_value(
		"Pricing Rule",
		cc.pricing_rule,
		["title", "disable", "min_amt", "rate_or_discount", "discount_percentage", "discount_amount"],
		as_dict=True,
	)
	if not pr or cint(pr.disable):
		return {"ok": False, "message": f"Chương trình khuyến mãi của mã {cc.coupon_code} đang tạm tắt."}

	total = flt(net_total)
	min_amt = flt(pr.min_amt)
	if min_amt > 0 and total > 0 and total < min_amt:
		min_text = f"{int(round(min_amt)):,}".replace(",", ".") + " ₫"
		return {
			"ok": False,
			"message": f"Mã {cc.coupon_code} chỉ áp dụng cho đơn từ {min_text}.",
		}

	if pr.rate_or_discount == "Discount Percentage" and flt(pr.discount_percentage) > 0:
		desc = f"Giảm {flt(pr.discount_percentage):g}%"
	elif flt(pr.discount_amount) > 0:
		desc = f"Giảm {int(round(flt(pr.discount_amount))):,}".replace(",", ".") + " ₫"
	else:
		desc = pr.title or cc.coupon_name

	return {
		"ok": True,
		"coupon_doc_name": cc.name,
		"coupon_code": cc.coupon_code,
		"coupon_name": cc.coupon_name,
		"description": desc,
	}


def _normalize_vn_phone(phone):
	raw = re.sub(r"[^0-9+]", "", str(phone or "").strip())
	if raw.startswith("+84"):
		raw = "0" + raw[3:]
	elif raw.startswith("84") and len(raw) >= 11:
		raw = "0" + raw[2:]
	return re.sub(r"\D", "", raw)


def _member_loyalty_summary(customer_name):
	cust = frappe.get_doc("Customer", customer_name)
	lp_name = cust.get("loyalty_program")
	if not lp_name and frappe.db.exists("Loyalty Program", "Thành viên ClothShop"):
		lp_name = "Thành viên ClothShop"
		frappe.db.set_value("Customer", cust.name, "loyalty_program", lp_name, update_modified=False)

	pts = 0
	spent = 0.0
	conv = 100.0
	tier_name = "Bạc"
	if lp_name and frappe.db.exists("Loyalty Program", lp_name):
		conv = flt(frappe.db.get_value("Loyalty Program", lp_name, "conversion_factor")) or 100.0
		row = frappe.db.sql(
			"""
			SELECT COALESCE(SUM(loyalty_points), 0) AS pts,
				COALESCE(SUM(CASE WHEN loyalty_points > 0 THEN purchase_amount ELSE 0 END), 0) AS spent
			FROM `tabLoyalty Point Entry`
			WHERE customer = %s AND loyalty_program = %s
				AND (expiry_date IS NULL OR expiry_date >= CURDATE())
			""",
			(cust.name, lp_name),
			as_dict=True,
		)
		if row:
			pts = max(0, int(flt(row[0].pts)))
			spent = flt(row[0].spent)
		tiers = frappe.get_all(
			"Loyalty Program Collection",
			filters={"parent": lp_name},
			fields=["tier_name", "min_spent"],
			order_by="min_spent asc",
		)
		for t in tiers:
			if spent >= flt(t.min_spent):
				tier_name = t.tier_name

	return {
		"found": True,
		"customer": cust.name,
		"customer_name": cust.customer_name,
		"mobile_no": cust.get("mobile_no") or "",
		"email_id": cust.get("email_id") or "",
		"loyalty_program": lp_name or "",
		"loyalty_points": pts,
		"tier_name": tier_name,
		"conversion_factor": conv,
		"max_redeemable": round(pts * conv),
	}


@frappe.whitelist()
def lookup_pos_customer_by_phone(mobile_no):
	"""Tra cứu nhanh khách hàng thành viên theo SĐT tại quầy POS."""
	phone = _normalize_vn_phone(mobile_no)
	if len(phone) < 9:
		return {"found": False, "mobile_no": phone, "message": "Vui lòng nhập đủ 9–11 chữ số điện thoại."}

	cust_name = frappe.db.get_value("Customer", {"mobile_no": phone, "disabled": 0}, "name")
	if not cust_name:
		rows = frappe.db.sql(
			"""
			SELECT dl.link_name AS customer
			FROM `tabContact` c
			INNER JOIN `tabDynamic Link` dl
				ON dl.parent = c.name AND dl.parenttype = 'Contact' AND dl.link_doctype = 'Customer'
			LEFT JOIN `tabContact Phone` cp ON cp.parent = c.name
			INNER JOIN `tabCustomer` cust ON cust.name = dl.link_name AND cust.disabled = 0
			WHERE REPLACE(REPLACE(COALESCE(c.mobile_no, ''), ' ', ''), '-', '') = %s
				OR REPLACE(REPLACE(COALESCE(c.phone, ''), ' ', ''), '-', '') = %s
				OR REPLACE(REPLACE(COALESCE(cp.phone, ''), ' ', ''), '-', '') = %s
			LIMIT 1
			""",
			(phone, phone, phone),
			as_dict=True,
		)
		if rows:
			cust_name = rows[0].customer

	if not cust_name:
		return {"found": False, "mobile_no": phone}

	data = _member_loyalty_summary(cust_name)
	if not data.get("mobile_no"):
		data["mobile_no"] = phone
	return data


@frappe.whitelist()
def create_pos_member_customer(mobile_no, customer_name, email_id=None):
	"""Tạo nhanh hồ sơ khách hàng thành viên bằng SĐT + Họ tên ngay tại quầy POS."""
	phone = _normalize_vn_phone(mobile_no)
	full_name = str(customer_name or "").strip()
	email = str(email_id or "").strip()

	if len(phone) < 9 or len(phone) > 12:
		frappe.throw("Số điện thoại không hợp lệ (cần từ 9 đến 12 chữ số).")
	if not full_name:
		frappe.throw("Vui lòng nhập họ tên khách hàng.")

	# Tránh tạo trùng nếu SĐT đã có sẵn
	existing = lookup_pos_customer_by_phone(phone)
	if existing.get("found"):
		existing["already_existed"] = True
		return existing

	customer_group = (
		frappe.db.get_value("Customer Group", {"name": "Individual", "is_group": 0}, "name")
		or frappe.db.get_value("Customer Group", {"is_group": 0}, "name")
		or "All Customer Groups"
	)
	territory = (
		frappe.db.get_value("Territory", {"name": "Vietnam", "is_group": 0}, "name")
		or frappe.db.get_value("Territory", {"is_group": 0}, "name")
		or "All Territories"
	)
	lp_name = "Thành viên ClothShop" if frappe.db.exists("Loyalty Program", "Thành viên ClothShop") else None

	cust = frappe.get_doc(
		{
			"doctype": "Customer",
			"customer_name": full_name,
			"customer_type": "Individual",
			"customer_group": customer_group,
			"territory": territory,
			"loyalty_program": lp_name,
			"mobile_no": phone,
			"email_id": email or None,
		}
	)
	cust.insert(ignore_permissions=True)

	contact_data = {
		"doctype": "Contact",
		"first_name": full_name,
		"mobile_no": phone,
		"phone_nos": [{"phone": phone, "is_primary_mobile_no": 1}],
		"links": [{"link_doctype": "Customer", "link_name": cust.name}],
	}
	if email:
		contact_data["email_ids"] = [{"email_id": email, "is_primary": 1}]
	contact = frappe.get_doc(contact_data)
	contact.insert(ignore_permissions=True)

	frappe.db.set_value(
		"Customer",
		cust.name,
		{"customer_primary_contact": contact.name, "mobile_no": phone, "email_id": email or None},
		update_modified=False,
	)
	frappe.db.commit()

	res = _member_loyalty_summary(cust.name)
	res["created"] = True
	return res


def _fmt_vnd_plain(value):
	return f"{int(round(flt(value))):,}".replace(",", ".") + " ₫"


@frappe.whitelist()
def evaluate_and_apply_best_pos_promotion(invoice_name, coupon_code=None, clear_coupon=0):
	"""Bộ chọn ƯU ĐÃI TỐI ƯU NHẤT (KHÔNG CHỒNG CHÉO) cho hóa đơn POS.

	So sánh tất cả khuyến mãi tự động đủ điều kiện (Mua 2 tặng 1, Giảm theo nhóm hàng,
	Giảm theo tổng đơn) và mã Coupon (nếu có), sau đó CHỈ áp dụng DUY NHẤT 1 ưu đãi
	mang lại số tiền tiết kiệm lớn nhất cho khách hàng.
	"""
	from frappe.utils import getdate, nowdate

	if not invoice_name or not frappe.db.exists("POS Invoice", invoice_name):
		return {"ok": False, "message": "Không tìm thấy hóa đơn POS."}

	doc = frappe.get_doc("POS Invoice", invoice_name)
	if cint(doc.docstatus) != 0:
		return {"ok": False, "message": "Hóa đơn đã hoàn tất, không thể đổi ưu đãi."}

	today = getdate(nowdate())
	paid_items = [it for it in (doc.items or []) if not cint(it.get("is_free_item"))]
	if not paid_items:
		return {"ok": True, "winner": None, "promo_label": "", "discount_amount": 0, "grand_total": 0}

	# Lấy item_group & đơn giá gốc cho từng dòng hàng
	item_codes = list({it.item_code for it in paid_items if it.item_code})
	group_map = {}
	if item_codes:
		for row in frappe.get_all("Item", filters={"name": ["in", item_codes]}, fields=["name", "item_group"]):
			group_map[row.name] = row.item_group

	base_total = 0.0
	item_base_rates = {}
	for it in paid_items:
		unit_rate = flt(it.price_list_rate) or flt(it.rate)
		item_base_rates[it.name] = unit_rate
		base_total += flt(it.qty) * unit_rate

	# Xác định mã Coupon cần xét (mã mới nhập hoặc mã đang gắn trên hóa đơn nếu không gỡ)
	explicit_coupon = str(coupon_code or "").strip()
	active_coupon_input = ""
	if not cint(clear_coupon):
		active_coupon_input = explicit_coupon or str(doc.get("omni_applied_coupon_code") or doc.get("coupon_code") or "").strip()

	coupon_candidate = None
	if active_coupon_input:
		v = validate_pos_coupon(active_coupon_input, net_total=base_total)
		if not v.get("ok"):
			if explicit_coupon:
				return {"ok": False, "message": v.get("message") or "Mã giảm giá không hợp lệ."}
		else:
			cc_doc = frappe.get_doc("Coupon Code", v["coupon_doc_name"])
			pr = frappe.get_doc("Pricing Rule", cc_doc.pricing_rule)
			if pr.rate_or_discount == "Discount Percentage" and flt(pr.discount_percentage) > 0:
				c_save = min(base_total, round(base_total * flt(pr.discount_percentage) / 100.0))
			else:
				c_save = min(base_total, round(flt(pr.discount_amount)))
			if c_save > 0:
				coupon_candidate = {
					"kind": "coupon",
					"rule_name": pr.name,
					"title": f"Mã {v['coupon_code']} ({v['description']})",
					"savings": c_save,
					"coupon_code": v["coupon_code"],
					"coupon_doc_name": v["coupon_doc_name"],
				}

	# Thu thập tất cả khuyến mãi TỰ ĐỘNG đủ điều kiện
	candidates = []
	if coupon_candidate:
		candidates.append(coupon_candidate)

	auto_rules = frappe.get_all(
		"Pricing Rule",
		filters={"selling": 1, "disable": 0, "coupon_code_based": 0},
		fields=[
			"name",
			"title",
			"apply_on",
			"price_or_product_discount",
			"rate_or_discount",
			"discount_percentage",
			"discount_amount",
			"min_qty",
			"min_amt",
			"same_item",
			"free_qty",
			"is_recursive",
			"recurse_for",
			"valid_from",
			"valid_upto",
		],
	)
	rule_names = [r.name for r in auto_rules]
	rule_groups_map = {}
	if rule_names:
		for rg in frappe.get_all(
			"Pricing Rule Item Group",
			filters={"parent": ["in", rule_names]},
			fields=["parent", "item_group"],
		):
			rule_groups_map.setdefault(rg.parent, set()).add(rg.item_group)

	for r in auto_rules:
		if r.valid_from and getdate(r.valid_from) > today:
			continue
		if r.valid_upto and getdate(r.valid_upto) < today:
			continue

		if r.apply_on == "Item Group":
			target_groups = rule_groups_map.get(r.name) or set()
			matched = [it for it in paid_items if group_map.get(it.item_code) in target_groups]
			if not matched:
				continue
			grp_qty = sum(flt(it.qty) for it in matched)
			grp_amt = sum(flt(it.qty) * item_base_rates[it.name] for it in matched)
			if grp_qty < flt(r.min_qty) or grp_amt < flt(r.min_amt):
				continue

			if r.price_or_product_discount == "Product" and flt(r.free_qty) > 0:
				# Mua N tặng M: quy đổi giá trị tiết kiệm theo giá sản phẩm được tặng
				free_specs = []
				total_save = 0.0
				# Nhóm theo item_code (nếu same_item=1) hoặc chọn sản phẩm giá thấp nhất trong nhóm
				min_q = max(1, int(flt(r.min_qty) or 1))
				step = max(1, int(flt(r.recurse_for) or min_q)) if cint(r.is_recursive) else min_q
				total_free = int(grp_qty // step) * int(flt(r.free_qty)) if cint(r.is_recursive) else int(flt(r.free_qty))
				if total_free > 0:
					# Tặng sản phẩm có giá thấp nhất trong các sản phẩm thuộc nhóm đạt điều kiện (chuẩn bán lẻ)
					cheapest = min(matched, key=lambda x: item_base_rates[x.name])
					save_val = round(total_free * item_base_rates[cheapest.name])
					if save_val > 0:
						free_specs.append(
							{
								"item_code": cheapest.item_code,
								"item_name": cheapest.item_name,
								"uom": cheapest.uom,
								"warehouse": cheapest.warehouse,
								"qty": total_free,
								"ref_rate": item_base_rates[cheapest.name],
							}
						)
						total_save += save_val
				if total_save > 0:
					candidates.append(
						{
							"kind": "free_item",
							"rule_name": r.name,
							"title": r.title or r.name,
							"savings": total_save,
							"free_items": free_specs,
							"coupon_code": "",
							"coupon_doc_name": "",
						}
					)
			elif r.price_or_product_discount == "Price":
				if r.rate_or_discount == "Discount Percentage" and flt(r.discount_percentage) > 0:
					save_val = round(grp_amt * flt(r.discount_percentage) / 100.0)
				else:
					save_val = min(grp_amt, round(flt(r.discount_amount)))
				if save_val > 0:
					candidates.append(
						{
							"kind": "item_discount",
							"rule_name": r.name,
							"title": r.title or r.name,
							"savings": save_val,
							"target_groups": list(target_groups),
							"discount_percentage": flt(r.discount_percentage),
							"discount_amount": flt(r.discount_amount),
							"rate_or_discount": r.rate_or_discount,
							"coupon_code": "",
							"coupon_doc_name": "",
						}
					)
		elif r.apply_on == "Transaction" and r.price_or_product_discount == "Price":
			if base_total < flt(r.min_amt):
				continue
			if r.rate_or_discount == "Discount Percentage" and flt(r.discount_percentage) > 0:
				save_val = min(base_total, round(base_total * flt(r.discount_percentage) / 100.0))
			else:
				save_val = min(base_total, round(flt(r.discount_amount)))
			if save_val > 0:
				candidates.append(
					{
						"kind": "tx_discount",
						"rule_name": r.name,
						"title": r.title or r.name,
						"savings": save_val,
						"coupon_code": "",
						"coupon_doc_name": "",
					}
				)

	# Chọn DUY NHẤT 1 ưu đãi có lợi nhất cho khách (ưu tiên tiền tiết kiệm cao nhất; bằng nhau ưu tiên Coupon)
	winner = None
	if candidates:
		candidates.sort(key=lambda c: (-round(flt(c["savings"])), 0 if c["kind"] == "coupon" else 1))
		winner = candidates[0]

	notice = ""
	if explicit_coupon and coupon_candidate and winner and winner["kind"] != "coupon":
		notice = (
			f"Đơn đang hưởng ưu đãi tốt hơn: {winner['title']} (tiết kiệm {_fmt_vnd_plain(winner['savings'])}), "
			f"không cộng dồn với mã {coupon_candidate['coupon_code']} ({_fmt_vnd_plain(coupon_candidate['savings'])})."
		)

	# Áp dụng DUY NHẤT winner lên POS Invoice (tắt ignore_pricing_rule=1 để ERPNext không tự chồng thêm rule khác)
	doc.ignore_pricing_rule = 1
	doc.coupon_code = None
	doc.apply_discount_on = "Grand Total"
	doc.additional_discount_percentage = 0
	doc.discount_amount = 0

	# Xóa dòng hàng tặng cũ và đưa toàn bộ dòng mua về giá gốc trước khi áp duy nhất 1 ưu đãi tối ưu
	doc.items = [it for it in doc.items if not cint(it.get("is_free_item"))]
	for it in doc.items:
		base_r = item_base_rates.get(it.name) or flt(it.price_list_rate) or flt(it.rate)
		it.price_list_rate = base_r
		it.discount_percentage = 0
		it.discount_amount = 0
		it.rate = base_r
		it.pricing_rules = ""

	if winner:
		if winner["kind"] == "free_item":
			for fi in winner.get("free_items") or []:
				doc.append(
					"items",
					{
						"item_code": fi["item_code"],
						"item_name": fi["item_name"],
						"qty": fi["qty"],
						"uom": fi["uom"],
						"warehouse": fi["warehouse"],
						"price_list_rate": fi["ref_rate"],
						"discount_percentage": 100,
						"rate": 0,
						"is_free_item": 1,
					},
				)
		elif winner["kind"] == "item_discount":
			target_set = set(winner.get("target_groups") or [])
			for it in doc.items:
				if group_map.get(it.item_code) in target_set:
					if winner["rate_or_discount"] == "Discount Percentage" and flt(winner["discount_percentage"]) > 0:
						it.discount_percentage = flt(winner["discount_percentage"])
						it.rate = round(flt(it.price_list_rate) * (1 - it.discount_percentage / 100.0))
					else:
						it.discount_amount = flt(winner["discount_amount"])
						it.rate = max(0, flt(it.price_list_rate) - it.discount_amount)
		elif winner["kind"] in ("tx_discount", "coupon"):
			if winner["kind"] == "coupon":
				doc.coupon_code = winner["coupon_doc_name"]
			doc.apply_discount_on = "Grand Total"
			doc.discount_amount = round(flt(winner["savings"]))

		doc.omni_applied_promo_label = winner["title"]
		doc.omni_applied_coupon_code = winner.get("coupon_code") or ""
		doc.omni_promo_discount_amount = round(flt(winner["savings"]))
	else:
		doc.omni_applied_promo_label = ""
		doc.omni_applied_coupon_code = ""
		doc.omni_promo_discount_amount = 0

	doc.calculate_taxes_and_totals()
	doc.save(ignore_permissions=True)
	frappe.db.commit()

	return {
		"ok": True,
		"winner": {
			"kind": winner["kind"],
			"title": winner["title"],
			"savings": round(flt(winner["savings"])),
			"coupon_code": winner.get("coupon_code") or "",
		}
		if winner
		else None,
		"notice": notice,
		"base_total": round(base_total),
		"grand_total": round(flt(doc.rounded_total or doc.grand_total)),
		"discount_amount": round(flt(doc.omni_promo_discount_amount)),
		"promo_label": doc.omni_applied_promo_label or "",
		"coupon_code": doc.omni_applied_coupon_code or "",
		"candidates_count": len(candidates),
	}


POS_BILL_PRINT_HTML = """
{% macro vnd(v) %}{{ "{:,.0f}".format((v or 0)|float).replace(",", ".") }} đ{% endmacro %}
{% set store = frappe.db.get_value("Retail Store", {"warehouse": doc.set_warehouse}, ["store_name", "address", "phone"], as_dict=True) if doc.set_warehouse else None %}
{% set cust_phone = doc.contact_mobile or frappe.db.get_value("Customer", doc.customer, "mobile_no") or "" %}
{% set base_total = namespace(val=0.0) %}
{% for item in doc.items %}
	{% if not item.is_free_item %}
		{% set base_total.val = base_total.val + (item.qty|float * (item.price_list_rate or item.rate)|float) %}
	{% endif %}
{% endfor %}
{% set promo_save = (doc.omni_promo_discount_amount or doc.discount_amount or 0)|float %}
{% set loyalty_used = (doc.loyalty_amount or 0)|float if doc.redeem_loyalty_points else 0.0 %}
{% set earned_pts = frappe.db.sql("SELECT COALESCE(SUM(loyalty_points), 0) FROM `tabLoyalty Point Entry` WHERE invoice = %s AND loyalty_points > 0", doc.name)[0][0] or 0 %}
{% set total_pts = frappe.db.sql("SELECT COALESCE(SUM(loyalty_points), 0) FROM `tabLoyalty Point Entry` WHERE customer = %s AND (expiry_date IS NULL OR expiry_date >= CURDATE())", doc.customer)[0][0] or 0 %}

<style>
	.cs-bill { font-family: "Be Vietnam Pro", "Segoe UI", Arial, sans-serif; color: #1e293b; max-width: 340px; margin: 0 auto; font-size: 12px; line-height: 1.45; }
	.cs-bill-head { text-align: center; padding-bottom: 10px; border-bottom: 1px dashed #94a3b8; margin-bottom: 10px; }
	.cs-bill-brand { font-size: 18px; font-weight: 800; letter-spacing: 0.06em; color: #243746; margin: 0; }
	.cs-bill-store { font-size: 11.5px; color: #475569; margin: 2px 0 0; }
	.cs-bill-title { font-size: 13px; font-weight: 700; text-transform: uppercase; margin: 8px 0 2px; color: #0f172a; }
	.cs-bill-meta { display: grid; gap: 2px; padding-bottom: 8px; border-bottom: 1px dashed #cbd5e1; margin-bottom: 8px; font-size: 11.5px; }
	.cs-bill-meta-row { display: flex; justify-content: space-between; gap: 8px; }
	.cs-bill-table { width: 100%; border-collapse: collapse; margin-bottom: 8px; }
	.cs-bill-table th { text-align: left; font-size: 11px; color: #64748b; padding: 4px 0; border-bottom: 1px solid #cbd5e1; }
	.cs-bill-table th.r, .cs-bill-table td.r { text-align: right; }
	.cs-bill-table td { padding: 5px 0; border-bottom: 1px dotted #e2e8f0; vertical-align: top; }
	.cs-bill-gift { display: inline-block; padding: 1px 5px; border-radius: 4px; background: #e6f6ec; color: #166c3c; font-size: 10px; font-weight: 700; }
	.cs-bill-promo-box { padding: 7px 9px; border-radius: 6px; background: #f8fafc; border: 1px dashed #64748b; margin: 8px 0; font-size: 11.5px; }
	.cs-bill-promo-title { font-weight: 700; color: #0f172a; margin-bottom: 3px; }
	.cs-bill-totals { display: grid; gap: 4px; padding-top: 6px; border-top: 1px dashed #94a3b8; font-size: 12px; }
	.cs-bill-row { display: flex; justify-content: space-between; gap: 8px; }
	.cs-bill-row.is-discount { color: #b91c1c; font-weight: 700; }
	.cs-bill-row.is-grand { font-size: 15px; font-weight: 800; color: #0f172a; padding-top: 5px; margin-top: 3px; border-top: 1px solid #1e293b; }
	.cs-bill-loyalty { margin-top: 9px; padding: 7px 9px; border-radius: 6px; background: #f1f5f9; font-size: 11.5px; }
	.cs-bill-foot { text-align: center; margin-top: 12px; padding-top: 8px; border-top: 1px dashed #94a3b8; font-size: 11px; color: #475569; }
</style>

<div class="cs-bill">
	<div class="cs-bill-head">
		<p class="cs-bill-brand">CLOTHSHOP</p>
		<p class="cs-bill-store">{{ (store and store.store_name) or doc.company }}</p>
		{% if store and store.address %}<p class="cs-bill-store">{{ store.address }}</p>{% endif %}
		{% if store and store.phone %}<p class="cs-bill-store">Hotline: {{ store.phone }}</p>{% endif %}
		<div class="cs-bill-title">Hóa đơn bán lẻ</div>
	</div>

	<div class="cs-bill-meta">
		<div class="cs-bill-meta-row"><span>Số HĐ:</span><strong>{{ doc.name }}</strong></div>
		<div class="cs-bill-meta-row"><span>Ngày giờ:</span><span>{{ frappe.utils.format_date(doc.posting_date) }} {{ (doc.posting_time|string)[:5] }}</span></div>
		<div class="cs-bill-meta-row"><span>Khách hàng:</span><strong>{{ doc.customer_name or doc.customer }}</strong></div>
		{% if cust_phone %}<div class="cs-bill-meta-row"><span>Số điện thoại:</span><span>{{ cust_phone }}</span></div>{% endif %}
	</div>

	<table class="cs-bill-table">
		<thead>
			<tr>
				<th>Sản phẩm</th>
				<th class="r">SL</th>
				<th class="r">Thành tiền</th>
			</tr>
		</thead>
		<tbody>
			{% for item in doc.items %}
			<tr>
				<td>
					<div>{{ item.item_name }}</div>
					{% if item.is_free_item %}
						<span class="cs-bill-gift">TẶNG KHUYẾN MÃI (0 đ)</span>
					{% elif item.discount_percentage and item.discount_percentage > 0 %}
						<div style="font-size:10.5px;color:#64748b;">
							<del>{{ vnd(item.price_list_rate) }}</del> → {{ vnd(item.rate) }} (-{{ "%g"|format(item.discount_percentage) }}%)
						</div>
					{% else %}
						<div style="font-size:10.5px;color:#64748b;">{{ vnd(item.rate) }}</div>
					{% endif %}
				</td>
				<td class="r">{{ "%g"|format(item.qty) }}</td>
				<td class="r"><strong>{{ vnd(item.amount) }}</strong></td>
			</tr>
			{% endfor %}
		</tbody>
	</table>

	{% if doc.omni_applied_promo_label or doc.omni_applied_coupon_code or promo_save > 0 %}
	<div class="cs-bill-promo-box">
		<div class="cs-bill-promo-title">ƯU ĐÃI / MÃ GIẢM GIÁ ÁP DỤNG</div>
		{% if doc.omni_applied_promo_label %}
		<div class="cs-bill-row"><span>Chương trình:</span><strong>{{ doc.omni_applied_promo_label }}</strong></div>
		{% endif %}
		{% if doc.omni_applied_coupon_code %}
		<div class="cs-bill-row"><span>Mã Coupon:</span><strong>{{ doc.omni_applied_coupon_code }}</strong></div>
		{% endif %}
		{% if promo_save > 0 %}
		<div class="cs-bill-row is-discount"><span>Tiền trừ giảm giá:</span><strong>-{{ vnd(promo_save) }}</strong></div>
		{% endif %}
	</div>
	{% endif %}

	<div class="cs-bill-totals">
		<div class="cs-bill-row"><span>Tiền gốc trước giảm:</span><span>{{ vnd(base_total.val) }}</span></div>
		{% if doc.omni_applied_coupon_code or doc.omni_applied_promo_label %}
		<div class="cs-bill-row"><span>Mã giảm áp dụng:</span><strong>{{ doc.omni_applied_coupon_code or doc.omni_applied_promo_label }}</strong></div>
		{% endif %}
		{% if promo_save > 0 %}
		<div class="cs-bill-row is-discount"><span>Tiền trừ giảm giá:</span><span>-{{ vnd(promo_save) }}</span></div>
		{% endif %}
		{% if loyalty_used > 0 %}
		<div class="cs-bill-row is-discount"><span>Đổi điểm tích lũy (-{{ doc.loyalty_points|int }} điểm):</span><span>-{{ vnd(loyalty_used) }}</span></div>
		{% endif %}
		<div class="cs-bill-row is-grand"><span>TIỀN SAU GIẢM:</span><span>{{ vnd((doc.rounded_total or doc.grand_total)|float - loyalty_used) }}</span></div>
		{% for pay in doc.payments %}
			{% if (pay.amount or 0)|float > 0 %}
			<div class="cs-bill-row"><span>Tiền khách đưa ({{ pay.mode_of_payment }}):</span><strong>{{ vnd(pay.amount) }}</strong></div>
			{% endif %}
		{% endfor %}
		<div class="cs-bill-row"><span>Tiền thừa trả lại khách:</span><strong>{{ vnd(doc.change_amount or 0) }}</strong></div>
	</div>

	{% if doc.customer != "Khách lẻ" and (earned_pts > 0 or total_pts > 0) %}
	<div class="cs-bill-loyalty">
		<div class="cs-bill-row"><span>Điểm tích thêm đơn này:</span><strong>+{{ earned_pts|int }} điểm</strong></div>
		<div class="cs-bill-row"><span>Tổng điểm thành viên hiện có:</span><strong>{{ total_pts|int }} điểm</strong></div>
	</div>
	{% endif %}

	<div class="cs-bill-foot">
		<div style="font-size:12.5px;font-weight:800;color:#243746;margin-bottom:2px;">ClothShop xin cảm ơn quý khách!</div>
		<div>Hẹn gặp lại · Đổi trả trong 7 ngày kèm hóa đơn.</div>
	</div>
</div>
"""


def ensure_pos_bill_print_format():
	"""Tạo/cập nhật mẫu in Bill POS ClothShop (hiển thị rõ mã ưu đãi, tiền giảm & điểm) và gán vào tất cả POS Profile."""
	pf_name = "ClothShop POS Bill"
	if frappe.db.exists("Print Format", pf_name):
		pf = frappe.get_doc("Print Format", pf_name)
		pf.html = POS_BILL_PRINT_HTML.strip()
		pf.disabled = 0
		pf.save(ignore_permissions=True)
	else:
		pf = frappe.get_doc(
			{
				"doctype": "Print Format",
				"name": pf_name,
				"doc_type": "POS Invoice",
				"module": "Omni Retail",
				"standard": "No",
				"custom_format": 1,
				"print_format_type": "Jinja",
				"html": POS_BILL_PRINT_HTML.strip(),
				"disabled": 0,
			}
		)
		pf.insert(ignore_permissions=True)

	profiles = frappe.get_all("POS Profile", pluck="name")
	for prof in profiles:
		frappe.db.set_value("POS Profile", prof, "print_format", pf_name, update_modified=False)

	frappe.db.commit()
	return {"print_format": pf_name, "profiles": profiles}
