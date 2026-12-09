import frappe


def get_context(context):
	context.title = "Theo dõi đơn hàng"
	context.no_cache = 1
	context.order_name = frappe.form_dict.get("order") or ""
