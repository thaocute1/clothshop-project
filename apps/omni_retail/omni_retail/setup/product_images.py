"""Gắn ảnh sản phẩm thật (trong public/images/products/) cho Item (POS/Desk) và Website Item (Webshop)."""

import os

import frappe

ASSET_PREFIX = "/assets/omni_retail/images/products"


def _available_image_map():
	"""Trả về dict {item_code: '/assets/omni_retail/images/products/<CODE>.jpg'} từ thư mục ảnh có sẵn."""
	img_dir = frappe.get_app_path("omni_retail", "public", "images", "products")
	if not os.path.isdir(img_dir):
		return {}
	out = {}
	for fname in os.listdir(img_dir):
		if fname.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
			code = os.path.splitext(fname)[0]
			out[code] = f"{ASSET_PREFIX}/{fname}"
	return out


def apply_product_images(overwrite=False):
	"""Cập nhật Item.image (cả mẫu và biến thể cho POS) và Website Item (cho Webshop)."""
	image_map = _available_image_map()
	if not image_map:
		return {"items_updated": 0, "website_items_updated": 0}

	items = frappe.get_all(
		"Item",
		filters={"disabled": 0},
		fields=["name", "variant_of", "image"],
		limit_page_length=2000,
	)
	item_image_resolved = {}
	items_updated = 0

	for it in items:
		template_code = it.variant_of or it.name
		target_img = image_map.get(it.name) or image_map.get(template_code)
		if not target_img:
			continue
		item_image_resolved[it.name] = target_img
		if overwrite or not it.image:
			if it.image != target_img:
				frappe.db.set_value("Item", it.name, "image", target_img, update_modified=False)
				items_updated += 1

	website_items = frappe.get_all(
		"Website Item",
		fields=["name", "item_code", "website_image", "thumbnail"],
		limit_page_length=2000,
	)
	website_items_updated = 0
	for wi in website_items:
		target_img = item_image_resolved.get(wi.item_code) or image_map.get(wi.item_code)
		if not target_img:
			continue
		updates = {}
		if overwrite or not wi.website_image:
			if wi.website_image != target_img:
				updates["website_image"] = target_img
		if overwrite or not wi.thumbnail:
			if wi.thumbnail != target_img:
				updates["thumbnail"] = target_img
		if updates:
			frappe.db.set_value("Website Item", wi.name, updates, update_modified=False)
			website_items_updated += 1

	frappe.db.commit()
	return {"items_updated": items_updated, "website_items_updated": website_items_updated}
