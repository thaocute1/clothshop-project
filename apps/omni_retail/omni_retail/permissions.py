"""Phân quyền bổ sung.

Trang đơn hàng của Webshop đọc điểm tích lũy của khách, việc này yêu cầu quyền đọc DocType Customer.
Ta cấp quyền đọc cho vai trò cổng "Customer" nhưng giới hạn chặt: khách chỉ đọc được hồ sơ của chính mình.
"""

import frappe

from omni_retail.constants import ROLE_SHIPPER, SHIPPING, STAFF_ROLES


def website_home_page(user=None):
	"""Hook get_website_user_home_page: chỉ tài khoản shipper thuần mới vào thẳng /shipper."""
	user = user or frappe.session.user
	if user in ("Guest", "Administrator"):
		return None
	roles = set(frappe.get_roles(user))
	if ROLE_SHIPPER in roles and not roles.intersection(STAFF_ROLES):
		return "shipper"
	return None


def _is_portal_user(user):
	return frappe.get_cached_value("User", user, "user_type") == "Website User"


def _own_customer(user):
	from omni_retail.orders.service import customer_of_user

	return customer_of_user(user)


def customer_query_conditions(user=None):
	user = user or frappe.session.user
	if not _is_portal_user(user):
		return ""
	own = _own_customer(user)
	if not own:
		return "1=0"
	return f"`tabCustomer`.name = {frappe.db.escape(own)}"


def customer_has_permission(doc, ptype=None, user=None):
	user = user or frappe.session.user
	if not _is_portal_user(user):
		return None
	if ptype not in (None, "read", "select"):
		return False
	return doc.name == _own_customer(user)


def sales_order_has_permission(doc, ptype=None, user=None):
	"""Allow an assigned shipper to attach delivery proof, but not edit the order."""
	user = user or frappe.session.user
	request = getattr(frappe.local, "request", None)
	if (
		ptype != "write"
		or user != frappe.session.user
		or not request
		or request.path.rstrip("/") != "/api/method/upload_file"
		or ROLE_SHIPPER not in frappe.get_roles(user)
	):
		return None

	if (
		doc
		and doc.doctype == "Sales Order"
		and doc.docstatus == 1
		and doc.get("omni_is_online")
		and doc.get("omni_shipper") == user
		and doc.get("omni_status") == SHIPPING
	):
		return True
	return None
