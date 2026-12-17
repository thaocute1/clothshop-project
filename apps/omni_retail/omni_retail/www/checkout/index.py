import frappe


def get_context(context):
	context.title = "Giỏ hàng & thanh toán"
	context.no_cache = 1
	context.full_width = 1
	context.is_guest = frappe.session.user == "Guest"
