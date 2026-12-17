import frappe

from omni_retail.storefront import get_product_data


def get_context(context):
	context.title = "Chi tiết sản phẩm"
	context.no_cache = 1
	context.full_width = 1
	context.active_nav = "shop"
	item_code = frappe.form_dict.get("item_code")
	if item_code:
		context.update(get_product_data(item_code, frappe.form_dict.get("color"), frappe.form_dict.get("size")))
