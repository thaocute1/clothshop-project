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


def _is_pure_shipper(user):
	if not user or user in ("Guest", "Administrator"):
		return False
	roles = set(frappe.get_roles(user))
	return ROLE_SHIPPER in roles and not roles.intersection(STAFF_ROLES)


def _shipper_store(user):
	from omni_retail.omni_retail.doctype.pos_shipper.pos_shipper import get_shipper_profile

	profile = get_shipper_profile(user)
	if not profile or not profile.get("retail_store"):
		return None
	return profile.retail_store


def pos_shipper_query_conditions(user=None):
	user = user or frappe.session.user
	if not _is_pure_shipper(user):
		return ""
	return f"`tabPOS Shipper`.shipper_user = {frappe.db.escape(user)}"


def pos_shipper_has_permission(doc, ptype=None, user=None):
	user = user or frappe.session.user
	if not _is_pure_shipper(user):
		return None
	if ptype not in (None, "read", "select"):
		return False
	return doc.get("shipper_user") == user


def sales_order_query_conditions(user=None):
	"""Shipper chỉ được xem đơn online thuộc đúng chi nhánh POS được gán."""
	user = user or frappe.session.user
	if not _is_pure_shipper(user):
		return ""
	store = _shipper_store(user)
	if not store:
		return "1=0"
	esc_store = frappe.db.escape(store)
	esc_user = frappe.db.escape(user)
	return (
		f"(`tabSales Order`.omni_is_online = 1 "
		f"AND `tabSales Order`.omni_assigned_store = {esc_store} "
		f"AND (`tabSales Order`.omni_shipper = {esc_user} OR COALESCE(`tabSales Order`.omni_shipper, '') = ''))"
	)


def sales_order_has_permission(doc, ptype=None, user=None):
	"""Phân quyền Sales Order cho Shipper: chỉ xem/xử lý đơn thuộc chi nhánh POS được giao."""
	user = user or frappe.session.user
	request = getattr(frappe.local, "request", None)
	is_upload = (
		ptype == "write"
		and user == frappe.session.user
		and bool(request)
		and request.path.rstrip("/") == "/api/method/upload_file"
		and ROLE_SHIPPER in frappe.get_roles(user)
	)
	if is_upload:
		if (
			doc
			and doc.doctype == "Sales Order"
			and doc.docstatus == 1
			and doc.get("omni_is_online")
			and doc.get("omni_shipper") == user
			and doc.get("omni_status") == SHIPPING
		):
			if _is_pure_shipper(user):
				store = _shipper_store(user)
				if store and doc.get("omni_assigned_store") and doc.get("omni_assigned_store") != store:
					return False
			return True
		return None

	if not _is_pure_shipper(user):
		return None

	if ptype not in (None, "read", "select"):
		return False

	store = _shipper_store(user)
	if not store or not doc or doc.doctype != "Sales Order":
		return False
	if not doc.get("omni_is_online"):
		return False
	if doc.get("omni_assigned_store") != store:
		return False
	return not doc.get("omni_shipper") or doc.get("omni_shipper") == user
