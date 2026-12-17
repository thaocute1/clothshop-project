import frappe


def get_context(context):
	context.title = "Theo dõi đơn hàng"
	context.no_cache = 1
	context.full_width = 1
	context.active_nav = "account"
	context.order_name = frappe.form_dict.get("order") or ""
	context.is_logged_in = frappe.session.user != "Guest"
	context.default_contact = frappe.session.user if context.is_logged_in else ""
