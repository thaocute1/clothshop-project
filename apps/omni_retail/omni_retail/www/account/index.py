import frappe

from omni_retail.account import get_account_dashboard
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

	dashboard = get_account_dashboard(frappe.session.user)
	context.dashboard = dashboard
	context.customer = frappe.get_doc("Customer", customer)
	context.orders = [
		frappe._dict(
			{
				"name": o["name"],
				"transaction_date": o["transaction_date"],
				"omni_status": o["omni_status"],
				"total_text": o["total_text"],
			}
		)
		for o in dashboard["orders"]
	]
	context.addresses = [frappe._dict(a) for a in dashboard["addresses"]]
	context.loyalty_program = dashboard["loyalty"]["program"]
	context.loyalty_points = dashboard["loyalty"]["total_points"]
	context.stores = dashboard["support"]["stores"]
	context.total_spent_text = format_vnd(dashboard["loyalty"]["total_spent"])
