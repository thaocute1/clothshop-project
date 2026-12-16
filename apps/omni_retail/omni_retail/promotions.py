"""Hệ thống Khuyến mãi, Coupon & Voucher tập trung — đồng bộ giữa Admin, Website Checkout và POS."""

import json

import frappe
from frappe.utils import cint, flt, getdate, nowdate

from omni_retail.constants import ROLE_SALES_STAFF, ROLE_STORE_MANAGER


def _format_vnd(amount):
	return f"{int(round(flt(amount))):,}".replace(",", ".") + " đ"


def _effective_channel(cc_channel, pr_channel):
	c1 = (cc_channel or "Tất cả kênh").strip()
	c2 = (pr_channel or "Tất cả kênh").strip()
	if c1 != "Tất cả kênh":
		return c1
	return c2


def _channel_matches(allowed_channel, target_channel):
	allowed = (allowed_channel or "Tất cả kênh").strip()
	if allowed in ("", "Tất cả kênh", "Cả hai", "all"):
		return True
	tgt = (target_channel or "").strip().lower()
	if tgt in ("pos", "pos_hub", "tại quầy"):
		return allowed.upper() == "POS"
	if tgt in ("online", "web", "webshop"):
		return allowed.lower() == "online"
	return True


def _eligible_subtotal(pr_name, pr_apply_on, items, subtotal):
	"""Tính phần tiền hàng hợp lệ theo phạm vi apply_on (Transaction / Item Code / Item Group / Brand)."""
	total = flt(subtotal)
	if not items or pr_apply_on in ("", "Transaction", None):
		if total <= 0 and items:
			return sum(flt(r.get("amount") or (flt(r.get("qty")) * flt(r.get("rate")))) for r in items)
		return max(0.0, total)

	meta = frappe.get_meta("Pricing Rule")
	codes = set()
	groups = set()
	brands = set()
	if pr_apply_on == "Item Code":
		codes = set(frappe.get_all(meta.get_field("items").options, filters={"parent": pr_name}, pluck="item_code"))
	elif pr_apply_on == "Item Group":
		groups = set(frappe.get_all(meta.get_field("item_groups").options, filters={"parent": pr_name}, pluck="item_group"))
	elif pr_apply_on == "Brand":
		brands = set(frappe.get_all(meta.get_field("brands").options, filters={"parent": pr_name}, pluck="brand"))

	elig = 0.0
	for r in items:
		code = r.get("item_code")
		line_amt = flt(r.get("amount") or (flt(r.get("qty")) * flt(r.get("rate"))))
		if line_amt <= 0 or not code:
			continue
		if pr_apply_on == "Item Code" and code in codes:
			elig += line_amt
		elif pr_apply_on == "Item Group":
			ig = r.get("item_group") or frappe.get_cached_value("Item", code, "item_group")
			if ig in groups:
				elig += line_amt
		elif pr_apply_on == "Brand":
			br = r.get("brand") or frappe.get_cached_value("Item", code, "brand")
			if br in brands:
				elig += line_amt
	return elig


def _customer_coupon_usage_count(coupon_doc_name, coupon_code, customer):
	if not customer:
		return 0
	pos_cnt = 0
	so_cnt = 0
	if frappe.db.has_column("POS Invoice", "omni_applied_coupon_code"):
		pos_cnt = frappe.db.sql(
			"""
			SELECT COUNT(*) FROM `tabPOS Invoice`
			WHERE docstatus = 1 AND is_return = 0 AND customer = %s
				AND (UPPER(COALESCE(omni_applied_coupon_code, '')) = UPPER(%s) OR coupon_code = %s)
			""",
			(customer, coupon_code, coupon_doc_name),
		)[0][0]
	else:
		pos_cnt = frappe.db.count(
			"POS Invoice", {"docstatus": 1, "is_return": 0, "customer": customer, "coupon_code": coupon_doc_name}
		)

	if frappe.db.has_column("Sales Order", "omni_applied_coupon_code"):
		so_cnt = frappe.db.sql(
			"""
			SELECT COUNT(*) FROM `tabSales Order`
			WHERE docstatus = 1 AND customer = %s
				AND COALESCE(omni_status, '') NOT IN ('Đã hủy', 'Đã trả hàng')
				AND (UPPER(COALESCE(omni_applied_coupon_code, '')) = UPPER(%s) OR coupon_code = %s)
			""",
			(customer, coupon_code, coupon_doc_name),
		)[0][0]
	else:
		so_cnt = frappe.db.count("Sales Order", {"docstatus": 1, "customer": customer, "coupon_code": coupon_doc_name})
	return cint(pos_cnt) + cint(so_cnt)


def validate_and_calculate_coupon(
	coupon_code,
	channel="POS",
	subtotal=0,
	items=None,
	customer=None,
	has_auto_discount=False,
):
	"""Kiểm tra & tính số tiền giảm từ mã Coupon / Voucher đồng bộ POS & Website."""
	raw = str(coupon_code or "").strip()
	if not raw:
		return {"ok": False, "message": "Vui lòng nhập mã giảm giá."}

	if isinstance(items, str):
		items = json.loads(items or "[]")

	extra_cc = []
	for col in ("omni_apply_channel", "omni_promo_kind", "omni_max_uses_per_customer"):
		if frappe.db.has_column("Coupon Code", col):
			extra_cc.append(col)
	extra_sql = (", " + ", ".join(extra_cc)) if extra_cc else ""

	rows = frappe.db.sql(
		f"""
		SELECT name, coupon_name, coupon_code, coupon_type, pricing_rule,
			valid_from, valid_upto, maximum_use, used, customer {extra_sql}
		FROM `tabCoupon Code`
		WHERE UPPER(coupon_code) = UPPER(%s) OR UPPER(name) = UPPER(%s)
		LIMIT 1
		""",
		(raw, raw),
		as_dict=True,
	)
	if not rows:
		return {"ok": False, "message": f"Không tìm thấy mã giảm giá '{raw}'."}
	cc = rows[0]

	today = getdate(nowdate())
	if cc.valid_from and getdate(cc.valid_from) > today:
		return {"ok": False, "message": f"Mã {cc.coupon_code} chưa tới ngày áp dụng."}
	if cc.valid_upto and getdate(cc.valid_upto) < today:
		return {"ok": False, "message": f"Mã {cc.coupon_code} đã hết hạn sử dụng."}
	if cint(cc.maximum_use) > 0 and cint(cc.used) >= cint(cc.maximum_use):
		return {"ok": False, "message": f"Mã {cc.coupon_code} đã hết lượt sử dụng."}

	if not cc.pricing_rule or not frappe.db.exists("Pricing Rule", cc.pricing_rule):
		return {"ok": False, "message": f"Mã {cc.coupon_code} chưa gắn quy tắc khuyến mãi."}

	pr_fields = [
		"name", "title", "disable", "apply_on", "min_amt", "valid_from", "valid_upto",
		"rate_or_discount", "discount_percentage", "discount_amount",
	]
	for col in ("omni_apply_channel", "omni_promo_kind", "omni_allow_stacking"):
		if frappe.db.has_column("Pricing Rule", col):
			pr_fields.append(col)
	pr = frappe.db.get_value("Pricing Rule", cc.pricing_rule, pr_fields, as_dict=True)
	if not pr or cint(pr.disable):
		return {"ok": False, "message": f"Chương trình khuyến mãi của mã {cc.coupon_code} đang tạm ngưng."}
	if pr.valid_from and getdate(pr.valid_from) > today:
		return {"ok": False, "message": f"Chương trình khuyến mãi của mã {cc.coupon_code} chưa bắt đầu."}
	if pr.valid_upto and getdate(pr.valid_upto) < today:
		return {"ok": False, "message": f"Chương trình khuyến mãi của mã {cc.coupon_code} đã hết hạn."}

	eff_channel = _effective_channel(cc.get("omni_apply_channel"), pr.get("omni_apply_channel"))
	if not _channel_matches(eff_channel, channel):
		return {
			"ok": False,
			"message": f"Mã {cc.coupon_code} chỉ áp dụng cho kênh {eff_channel}, không áp dụng tại {channel}.",
		}

	if cc.customer and customer and cc.customer != customer:
		return {"ok": False, "message": f"Mã {cc.coupon_code} chỉ áp dụng riêng cho khách hàng {cc.customer}."}
	if cc.customer and not customer:
		return {"ok": False, "message": f"Mã {cc.coupon_code} là ưu đãi cá nhân, vui lòng chọn đúng khách hàng."}

	max_per_cust = cint(cc.get("omni_max_uses_per_customer"))
	if max_per_cust > 0 and customer and customer != "Khách lẻ":
		used_by_cust = _customer_coupon_usage_count(cc.name, cc.coupon_code, customer)
		if used_by_cust >= max_per_cust:
			return {
				"ok": False,
				"message": f"Khách hàng đã sử dụng tối đa {max_per_cust} lần mã {cc.coupon_code}.",
			}

	if has_auto_discount and not cint(pr.get("omni_allow_stacking")):
		return {
			"ok": False,
			"message": f"Mã {cc.coupon_code} không áp dụng cộng dồn với chương trình giảm giá khác.",
		}

	total = flt(subtotal)
	if total <= 0 and items:
		total = sum(flt(r.get("amount") or (flt(r.get("qty")) * flt(r.get("rate")))) for r in items)

	min_amt = flt(pr.min_amt)
	if min_amt > 0 and total > 0 and total < min_amt:
		return {
			"ok": False,
			"message": f"Mã {cc.coupon_code} chỉ áp dụng cho đơn từ {_format_vnd(min_amt)}.",
		}

	elig = _eligible_subtotal(pr.name, pr.apply_on, items, total)
	if items and elig <= 0:
		return {
			"ok": False,
			"message": f"Giỏ hàng chưa có sản phẩm thuộc phạm vi áp dụng của mã {cc.coupon_code}.",
		}

	discount_val = 0.0
	if pr.rate_or_discount == "Discount Percentage" and flt(pr.discount_percentage) > 0:
		desc = f"Giảm {flt(pr.discount_percentage):g}%"
		if elig > 0:
			discount_val = round(elig * flt(pr.discount_percentage) / 100.0)
	elif flt(pr.discount_amount) > 0:
		desc = f"Giảm {_format_vnd(pr.discount_amount)}"
		discount_val = round(flt(pr.discount_amount))
		if total > 0:
			discount_val = min(discount_val, round(elig if items else total))
	else:
		desc = pr.title or cc.coupon_name

	promo_kind = cc.get("omni_promo_kind") or (
		"Voucher" if cc.customer else (pr.get("omni_promo_kind") if pr.get("omni_promo_kind") in ("Coupon", "Voucher") else "Coupon")
	)

	return {
		"ok": True,
		"coupon_doc_name": cc.name,
		"coupon_code": cc.coupon_code,
		"coupon_name": cc.coupon_name,
		"promo_kind": promo_kind,
		"apply_channel": eff_channel,
		"pricing_rule": pr.name,
		"allow_stacking": cint(pr.get("omni_allow_stacking")),
		"discount_percentage": flt(pr.discount_percentage) if pr.rate_or_discount == "Discount Percentage" else 0.0,
		"discount_amount": discount_val,
		"eligible_subtotal": round(elig),
		"final_total": max(0, round(total - discount_val)) if total > 0 else 0,
		"description": desc,
	}


def increment_coupon_used(coupon_doc_name):
	if coupon_doc_name and frappe.db.exists("Coupon Code", coupon_doc_name):
		frappe.db.sql(
			"UPDATE `tabCoupon Code` SET used = COALESCE(used, 0) + 1 WHERE name = %s",
			(coupon_doc_name,),
		)


def get_channel_promotions(channel="POS"):
	"""Trả danh sách chương trình khuyến mãi tự động & mã Coupon/Voucher đang hoạt động theo kênh."""
	today = getdate(nowdate())

	pr_fields = [
		"name", "title", "apply_on", "price_or_product_discount",
		"rate_or_discount", "discount_percentage", "discount_amount",
		"min_qty", "min_amt", "free_qty", "valid_from", "valid_upto",
	]
	for col in ("omni_apply_channel", "omni_promo_kind", "omni_allow_stacking"):
		if frappe.db.has_column("Pricing Rule", col):
			pr_fields.append(col)

	rules = frappe.get_all(
		"Pricing Rule",
		filters={"selling": 1, "disable": 0, "coupon_code_based": 0},
		fields=pr_fields,
		order_by="creation desc",
		limit_page_length=50,
	)
	auto_promos = []
	for r in rules:
		if r.valid_from and getdate(r.valid_from) > today:
			continue
		if r.valid_upto and getdate(r.valid_upto) < today:
			continue
		if not _channel_matches(r.get("omni_apply_channel"), channel):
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
				"apply_channel": r.get("omni_apply_channel") or "Tất cả kênh",
			}
		)

	cc_fields = ["name", "coupon_name", "coupon_code", "pricing_rule", "valid_from", "valid_upto", "maximum_use", "used", "customer"]
	for col in ("omni_apply_channel", "omni_promo_kind", "omni_max_uses_per_customer"):
		if frappe.db.has_column("Coupon Code", col):
			cc_fields.append(col)
	coupon_rows = frappe.get_all("Coupon Code", fields=cc_fields, order_by="creation asc", limit_page_length=60)
	rule_names = [c.pricing_rule for c in coupon_rows if c.pricing_rule]
	rule_map = {}
	if rule_names:
		r_fields = ["name", "title", "rate_or_discount", "discount_percentage", "discount_amount", "min_amt", "apply_on"]
		for col in ("omni_apply_channel", "omni_promo_kind", "omni_allow_stacking"):
			if frappe.db.has_column("Pricing Rule", col):
				r_fields.append(col)
		for pr in frappe.get_all("Pricing Rule", filters={"name": ["in", rule_names], "disable": 0}, fields=r_fields):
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
		eff_channel = _effective_channel(c.get("omni_apply_channel"), pr.get("omni_apply_channel"))
		if not _channel_matches(eff_channel, channel):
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
				"promo_kind": c.get("omni_promo_kind") or ("Voucher" if c.customer else "Coupon"),
				"apply_channel": eff_channel,
				"short_label": short_label,
				"min_amt": flt(pr.min_amt),
				"discount_percentage": flt(pr.discount_percentage),
				"discount_amount": flt(pr.discount_amount),
				"title": pr.title or c.coupon_name,
			}
		)

	return {"auto_promos": auto_promos, "coupons": coupons}


def get_promotions_module(start, end, warehouses=None, kind="all", channel="all", search=""):
	"""Dữ liệu quản trị tập trung Promotion / Discount / Coupon / Voucher & hiệu quả thực tế."""
	today = getdate(nowdate())
	q = (search or "").strip().lower()
	params = {"start": start, "end": end}
	wh_pi = ""
	wh_so = ""
	if warehouses is not None:
		if not warehouses:
			wh_pi = " AND 1=0"
			wh_so = " AND 1=0"
		else:
			params["whs"] = tuple(warehouses)
			wh_pi = " AND COALESCE(NULLIF(set_warehouse, ''), '') IN %(whs)s"
			wh_so = " AND COALESCE(NULLIF(set_warehouse, ''), '') IN %(whs)s"

	# Tổng hợp sử dụng thực tế theo mã Coupon từ POS Invoice & Sales Order
	usage_by_code = {}
	for r in frappe.db.sql(
		f"""
		SELECT UPPER(COALESCE(NULLIF(omni_applied_coupon_code, ''), coupon_code)) AS code,
			COUNT(*) AS uses,
			COALESCE(SUM(COALESCE(NULLIF(omni_promo_discount_amount, 0), discount_amount, 0)), 0) AS discount_val,
			COALESCE(SUM(base_net_total), 0) AS revenue
		FROM `tabPOS Invoice`
		WHERE docstatus = 1 AND is_return = 0
			AND posting_date BETWEEN %(start)s AND %(end)s
			AND (COALESCE(omni_applied_coupon_code, '') != '' OR COALESCE(coupon_code, '') != '')
			{wh_pi}
		GROUP BY UPPER(COALESCE(NULLIF(omni_applied_coupon_code, ''), coupon_code))
		""",
		params,
		as_dict=True,
	):
		if not r.code:
			continue
		b = usage_by_code.setdefault(r.code, {"pos_uses": 0, "online_uses": 0, "discount_amount": 0.0, "revenue": 0.0})
		b["pos_uses"] += cint(r.uses)
		b["discount_amount"] += flt(r.discount_val)
		b["revenue"] += flt(r.revenue)

	so_code_expr = (
		"UPPER(COALESCE(NULLIF(so.omni_applied_coupon_code, ''), cc.coupon_code, so.coupon_code))"
		if frappe.db.has_column("Sales Order", "omni_applied_coupon_code")
		else "UPPER(COALESCE(cc.coupon_code, so.coupon_code))"
	)
	so_disc_expr = (
		"COALESCE(NULLIF(so.omni_promo_discount_amount, 0), so.discount_amount, 0)"
		if frappe.db.has_column("Sales Order", "omni_promo_discount_amount")
		else "COALESCE(so.discount_amount, 0)"
	)
	so_where_code = (
		"(COALESCE(so.omni_applied_coupon_code, '') != '' OR COALESCE(so.coupon_code, '') != '')"
		if frappe.db.has_column("Sales Order", "omni_applied_coupon_code")
		else "COALESCE(so.coupon_code, '') != ''"
	)
	for r in frappe.db.sql(
		f"""
		SELECT {so_code_expr} AS code,
			COUNT(*) AS uses,
			COALESCE(SUM({so_disc_expr}), 0) AS discount_val,
			COALESCE(SUM(COALESCE(NULLIF(so.rounded_total, 0), so.grand_total)), 0) AS revenue
		FROM `tabSales Order` so
		LEFT JOIN `tabCoupon Code` cc ON cc.name = so.coupon_code
		WHERE so.docstatus = 1 AND so.omni_is_online = 1
			AND so.omni_status NOT IN ('Đã hủy', 'Đã trả hàng')
			AND so.transaction_date BETWEEN %(start)s AND %(end)s
			AND {so_where_code}
			{wh_so}
		GROUP BY {so_code_expr}
		""",
		params,
		as_dict=True,
	):
		if not r.code:
			continue
		b = usage_by_code.setdefault(r.code, {"pos_uses": 0, "online_uses": 0, "discount_amount": 0.0, "revenue": 0.0})
		b["online_uses"] += cint(r.uses)
		b["discount_amount"] += flt(r.discount_val)
		b["revenue"] += flt(r.revenue)

	pr_fields = [
		"name", "title", "disable", "apply_on", "rate_or_discount",
		"discount_percentage", "discount_amount", "min_amt", "valid_from", "valid_upto", "coupon_code_based",
	]
	for col in ("omni_apply_channel", "omni_promo_kind", "omni_allow_stacking"):
		if frappe.db.has_column("Pricing Rule", col):
			pr_fields.append(col)
	rules = []
	for pr in frappe.get_all("Pricing Rule", fields=pr_fields, order_by="disable asc, modified desc", limit_page_length=100):
		pkind = pr.get("omni_promo_kind") or ("Coupon" if cint(pr.coupon_code_based) else "Promotion")
		pchan = pr.get("omni_apply_channel") or "Tất cả kênh"
		if kind != "all" and pkind != kind:
			continue
		if channel != "all" and not _channel_matches(pchan, channel):
			continue
		if q and q not in (pr.title or "").lower() and q not in pr.name.lower():
			continue
		is_active = not cint(pr.disable) and (not pr.valid_upto or getdate(pr.valid_upto) >= today)
		rules.append(
			{
				"name": pr.name,
				"title": pr.title or pr.name,
				"promo_kind": pkind,
				"apply_channel": pchan,
				"apply_on": pr.apply_on or "Transaction",
				"allow_stacking": cint(pr.get("omni_allow_stacking")),
				"disable": cint(pr.disable),
				"is_active": is_active,
				"rate_or_discount": pr.rate_or_discount,
				"discount_percentage": flt(pr.discount_percentage),
				"discount_amount": flt(pr.discount_amount),
				"min_amt": flt(pr.min_amt),
				"valid_from": str(pr.valid_from or ""),
				"valid_upto": str(pr.valid_upto or ""),
				"coupon_code_based": cint(pr.coupon_code_based),
			}
		)

	cc_fields = ["name", "coupon_name", "coupon_code", "coupon_type", "pricing_rule", "used", "maximum_use", "valid_from", "valid_upto", "customer"]
	for col in ("omni_apply_channel", "omni_promo_kind", "omni_max_uses_per_customer"):
		if frappe.db.has_column("Coupon Code", col):
			cc_fields.append(col)
	pr_lookup = {r["name"]: r for r in rules}
	all_pr_status = {
		p.name: cint(p.disable)
		for p in frappe.get_all("Pricing Rule", fields=["name", "disable"], limit_page_length=200)
	}
	pr_full = {}
	for p in frappe.get_all(
		"Pricing Rule",
		fields=["name", "rate_or_discount", "discount_percentage", "discount_amount", "min_amt", "apply_on"]
		+ ([ "omni_apply_channel" ] if frappe.db.has_column("Pricing Rule", "omni_apply_channel") else []),
		limit_page_length=200,
	):
		pr_full[p.name] = p

	coupons = []
	for cc in frappe.get_all("Coupon Code", fields=cc_fields, order_by="modified desc", limit_page_length=100):
		p_info = pr_full.get(cc.pricing_rule) or frappe._dict()
		ckind = cc.get("omni_promo_kind") or ("Voucher" if cc.customer else "Coupon")
		cchan = _effective_channel(cc.get("omni_apply_channel"), p_info.get("omni_apply_channel"))
		if kind != "all" and ckind != kind:
			continue
		if channel != "all" and not _channel_matches(cchan, channel):
			continue
		if q and q not in (cc.coupon_code or "").lower() and q not in (cc.coupon_name or "").lower():
			continue
		u = usage_by_code.get((cc.coupon_code or "").upper(), {"pos_uses": 0, "online_uses": 0, "discount_amount": 0.0, "revenue": 0.0})
		rule_disabled = all_pr_status.get(cc.pricing_rule, 0)
		expired = bool(cc.valid_upto and getdate(cc.valid_upto) < today)
		exhausted = bool(cint(cc.maximum_use) > 0 and cint(cc.used) >= cint(cc.maximum_use))
		is_active = (not rule_disabled) and (not expired) and (not exhausted)
		status_label = "Đang hoạt động" if is_active else ("Tạm ngưng" if rule_disabled else ("Hết hạn" if expired else "Hết lượt"))

		coupons.append(
			{
				"name": cc.name,
				"coupon_name": cc.coupon_name,
				"coupon_code": cc.coupon_code,
				"promo_kind": ckind,
				"apply_channel": cchan,
				"pricing_rule": cc.pricing_rule,
				"customer": cc.customer or "",
				"used": cint(cc.used),
				"maximum_use": cint(cc.maximum_use),
				"max_uses_per_customer": cint(cc.get("omni_max_uses_per_customer")),
				"valid_from": str(cc.valid_from or ""),
				"valid_upto": str(cc.valid_upto or ""),
				"discount_percentage": flt(p_info.get("discount_percentage")),
				"discount_amount_rule": flt(p_info.get("discount_amount")),
				"min_amt": flt(p_info.get("min_amt")),
				"apply_on": p_info.get("apply_on") or "Transaction",
				"pos_uses": u["pos_uses"],
				"online_uses": u["online_uses"],
				"period_uses": u["pos_uses"] + u["online_uses"],
				"total_discount_value": round(u["discount_amount"]),
				"attributed_revenue": round(u["revenue"]),
				"is_active": is_active,
				"status_label": status_label,
			}
		)

	return {
		"summary": {
			"active_rules_count": sum(1 for r in rules if r["is_active"]),
			"active_coupons_count": sum(1 for c in coupons if c["is_active"]),
			"total_uses": sum(c["period_uses"] for c in coupons) or sum(c["used"] for c in coupons),
			"total_discount_value": sum(c["total_discount_value"] for c in coupons),
			"attributed_revenue": sum(c["attributed_revenue"] for c in coupons),
		},
		"pricing_rules": rules,
		"coupons": coupons,
	}


def save_promotion_bundle(payload):
	"""Tạo hoặc cập nhật tập trung Quy tắc khuyến mãi + Mã Coupon/Voucher."""
	if isinstance(payload, str):
		payload = json.loads(payload or "{}")
	company = frappe.defaults.get_global_default("company") or frappe.db.get_value("Company", {}, "name") or "ClothShop"
	title = (payload.get("title") or "").strip()
	code = (payload.get("coupon_code") or "").strip().upper()
	promo_kind = (payload.get("promo_kind") or ("Coupon" if code else "Promotion")).strip()
	apply_channel = (payload.get("apply_channel") or "Tất cả kênh").strip()
	discount_type = (payload.get("rate_or_discount") or "Discount Percentage").strip()
	pct = max(0.0, flt(payload.get("discount_percentage")))
	amt = max(0.0, flt(payload.get("discount_amount")))
	min_amt = max(0.0, flt(payload.get("min_amt")))
	apply_on = (payload.get("apply_on") or "Transaction").strip()
	valid_from = payload.get("valid_from") or nowdate()
	valid_upto = payload.get("valid_upto") or None
	allow_stacking = cint(payload.get("allow_stacking"))
	disable = cint(payload.get("disable"))

	if not title and code:
		title = f"Mã ưu đãi {code}"
	if not title:
		frappe.throw("Vui lòng nhập tên chương trình khuyến mãi.")
	if discount_type == "Discount Percentage" and (pct <= 0 or pct > 100):
		frappe.throw("Tỷ lệ giảm (%) phải trong khoảng 1–100%.")
	if discount_type == "Discount Amount" and amt <= 0:
		frappe.throw("Số tiền giảm phải lớn hơn 0.")

	pr_name = payload.get("pricing_rule")
	if pr_name and frappe.db.exists("Pricing Rule", pr_name):
		pr = frappe.get_doc("Pricing Rule", pr_name)
	else:
		pr = frappe.new_doc("Pricing Rule")
		pr.selling = 1
		pr.buying = 0
		pr.company = company
		pr.currency = "VND"
		pr.price_or_product_discount = "Price"
		pr.apply_discount_on = "Grand Total"

	pr.title = title
	pr.apply_on = apply_on if apply_on in ("Transaction", "Item Code", "Item Group") else "Transaction"
	pr.coupon_code_based = 1 if code or promo_kind in ("Coupon", "Voucher") else 0
	pr.rate_or_discount = discount_type
	pr.discount_percentage = pct if discount_type == "Discount Percentage" else 0.0
	pr.discount_amount = amt if discount_type == "Discount Amount" else 0.0
	pr.min_amt = min_amt
	pr.valid_from = valid_from
	pr.valid_upto = valid_upto
	pr.disable = disable
	if frappe.db.has_column("Pricing Rule", "omni_apply_channel"):
		pr.omni_apply_channel = apply_channel
	if frappe.db.has_column("Pricing Rule", "omni_promo_kind"):
		pr.omni_promo_kind = promo_kind
	if frappe.db.has_column("Pricing Rule", "omni_allow_stacking"):
		pr.omni_allow_stacking = allow_stacking

	if apply_on == "Item Code" and payload.get("target_item_code"):
		pr.set("items", [{"item_code": payload.get("target_item_code")}])
	elif apply_on == "Item Group" and payload.get("target_item_group"):
		pr.set("item_groups", [{"item_group": payload.get("target_item_group")}])

	pr.flags.ignore_permissions = True
	if pr.is_new():
		pr.insert()
	else:
		pr.save()

	cc_name = payload.get("coupon_doc_name")
	if code:
		if cc_name and frappe.db.exists("Coupon Code", cc_name):
			cc = frappe.get_doc("Coupon Code", cc_name)
		elif frappe.db.exists("Coupon Code", {"coupon_code": code}):
			cc = frappe.get_doc("Coupon Code", {"coupon_code": code})
		else:
			cc = frappe.new_doc("Coupon Code")
			cc.coupon_code = code
			cc.coupon_type = "Gift Card" if promo_kind == "Voucher" else "Promotional"

		cc.coupon_name = (payload.get("coupon_name") or title)[:140]
		cc.pricing_rule = pr.name
		cc.maximum_use = max(1, cint(payload.get("maximum_use")) or 100)
		cc.valid_from = valid_from
		cc.valid_upto = valid_upto
		cc.customer = (payload.get("customer") or "").strip() or None
		if frappe.db.has_column("Coupon Code", "omni_apply_channel"):
			cc.omni_apply_channel = apply_channel
		if frappe.db.has_column("Coupon Code", "omni_promo_kind"):
			cc.omni_promo_kind = "Voucher" if promo_kind == "Voucher" else "Coupon"
		if frappe.db.has_column("Coupon Code", "omni_max_uses_per_customer"):
			cc.omni_max_uses_per_customer = max(0, cint(payload.get("max_uses_per_customer")))
		cc.flags.ignore_permissions = True
		if cc.is_new():
			cc.insert()
		else:
			cc.save()
		cc_name = cc.name

	return {"pricing_rule": pr.name, "coupon_doc_name": cc_name, "coupon_code": code}
