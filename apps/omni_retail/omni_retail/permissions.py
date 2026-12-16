"""Phân quyền bổ sung.

Trang đơn hàng của Webshop đọc điểm tích lũy của khách, việc này yêu cầu quyền đọc DocType Customer.
Ta cấp quyền đọc cho vai trò cổng "Customer" nhưng giới hạn chặt: khách chỉ đọc được hồ sơ của chính mình.
"""

import frappe

from omni_retail.constants import (
	ROLE_SALES_STAFF,
	ROLE_SHIPPER,
	ROLE_STORE_MANAGER,
	ROLE_WAREHOUSE_MANAGER,
	SHIPPING,
	STAFF_ROLES,
)


def resolve_home_page_for_roles(user, roles):
	"""Xác định trang mặc định sau đăng nhập theo vai trò nghiệp vụ (Zero-ERP)."""
	if user == "Guest":
		return None
	roles_set = set(roles or ())
	if user == "Administrator" or "System Manager" in roles_set:
		return "/boss"
	if ROLE_STORE_MANAGER in roles_set:
		return "/boss"
	if ROLE_WAREHOUSE_MANAGER in roles_set:
		return "/warehouse-hub"
	if ROLE_SALES_STAFF in roles_set:
		return "/pos-hub"
	if ROLE_SHIPPER in roles_set and not roles_set.intersection(STAFF_ROLES):
		return "/shipper"
	return None


def website_home_page(user=None):
	"""Hook get_website_user_home_page: đưa từng Role về đúng màn hình làm việc."""
	user = user or frappe.session.user
	if user == "Guest":
		return None
	target = resolve_home_page_for_roles(user, frappe.get_roles(user))
	return target.lstrip("/") if target else None


def on_session_creation(login_manager=None):
	"""Hook on_session_creation: tự động điều hướng từng Role khi đăng nhập thành công."""
	user = getattr(login_manager, "user", None) or frappe.session.user
	if user == "Guest":
		return
	target = resolve_home_page_for_roles(user, frappe.get_roles(user))
	if not target:
		return

	frappe.flags.omni_login_home_page = target
	frappe.local.response["home_page"] = target


def enforce_login_home_page():
	"""Hook before_request: giữ nguyên home_page theo Role sau khi LoginManager.set_user_info() chạy."""
	target = getattr(frappe.flags, "omni_login_home_page", None)
	if not target:
		return
	resp = getattr(frappe.local, "response", None)
	if not isinstance(resp, dict):
		return
	resp["home_page"] = target
	if resp.get("message") == "No App":
		resp["redirect_to"] = target


def enforce_operational_desk_lock():
	"""Hook before_request: chặn user vận hành (quanly, kho, banhang, shipper) truy cập Desk /app và /app/*."""
	request = getattr(frappe.local, "request", None)
	if not request or getattr(request, "method", "GET") not in ("GET", "HEAD"):
		return
	user = getattr(frappe.session, "user", None)
	if not user or user in ("Guest", "Administrator"):
		return
	from omni_retail.guest_redirect import desk_redirect_target

	target = desk_redirect_target(getattr(request, "path", ""), user, frappe.get_roles(user))
	if not target:
		return
	from werkzeug.exceptions import HTTPException
	from werkzeug.utils import redirect

	raise HTTPException(response=redirect(target, code=302))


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
