import frappe

from omni_retail.orders.service import customer_of_user
from omni_retail.storefront import format_vnd


def get_context(context):
	context.title = "Tài khoản của tôi"
	context.no_cache = 1
	context.full_width = 1
	context.active_nav = "account"
	context.is_guest = frappe.session.user == "Guest"
	if context.is_guest:
		context.customer = None
		return
	customer = customer_of_user()
	if not customer:
		context.customer = None
		return

	context.customer = frappe.get_doc("Customer", customer)
	context.orders = frappe.get_all(
		"Sales Order",
		filters={"customer": customer, "docstatus": 1, "omni_is_online": 1},
		fields=["name", "transaction_date", "grand_total", "omni_status", "omni_payment_method"],
		order_by="transaction_date desc, creation desc",
		limit_page_length=30,
	)
	for order in context.orders:
		order.total_text = format_vnd(order.grand_total)

	context.addresses = frappe.db.sql(
		"""
		SELECT address.address_title, address.address_line1, address.address_line2,
			address.city, address.phone
		FROM `tabAddress` address
		INNER JOIN `tabDynamic Link` link ON link.parent = address.name
		WHERE link.parenttype = 'Address' AND link.link_doctype = 'Customer' AND link.link_name = %s
		ORDER BY address.is_primary_address DESC, address.address_title
		""",
		customer,
		as_dict=True,
	)
	context.loyalty_program = (
		context.customer.get("loyalty_program")
		if context.customer.meta.has_field("loyalty_program")
		else None
	)
	context.loyalty_points = frappe.db.sql(
		"SELECT COALESCE(SUM(loyalty_points), 0) FROM `tabLoyalty Point Entry` WHERE customer = %s",
		customer,
	)[0][0]
