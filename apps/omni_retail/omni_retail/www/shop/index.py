import frappe

from omni_retail.storefront import get_catalog_data


def get_context(context):
	context.title = "Danh mục sản phẩm"
	context.no_cache = 1
	context.full_width = 1
	context.active_nav = "shop"
	context.update(
		get_catalog_data(
			{
				"q": frappe.form_dict.get("q"),
				"group": frappe.form_dict.get("group"),
				"size": frappe.form_dict.get("size"),
				"color": frappe.form_dict.get("color"),
				"min_price": frappe.form_dict.get("min_price"),
				"max_price": frappe.form_dict.get("max_price"),
				"page": frappe.form_dict.get("page"),
				"per_page": frappe.form_dict.get("per_page"),
			}
		)
	)
