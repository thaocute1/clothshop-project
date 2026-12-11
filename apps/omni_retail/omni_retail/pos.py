"""API POS gom biến thể theo (Sản phẩm mẫu + Màu) để nhân viên bấm chọn Size khi bán tại quầy."""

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
