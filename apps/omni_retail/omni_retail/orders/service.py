"""Compatibility facade and shared order authorization/audit helpers."""

import frappe
from frappe.utils import cint, now_datetime

from omni_retail.constants import (
	ACTOR_CUSTOMER,
	ACTOR_SHIPPER,
	ACTOR_STAFF,
	ACTOR_SYSTEM,
	CANCELLED,
	DELIVERY_HOME,
	DISPATCH_WAITING,
	DONE,
	FAILED,
	PAY_TRANSFER,
	READY_PICKUP,
	ROLE_SHIPPER,
	RETURNED,
	STAFF_ROLES,
)
from omni_retail.orders.state_machine import next_statuses


def settings():
	return frappe.get_cached_doc("Omni Retail Settings")


def add_log(sales_order, from_status, to_status, note=None, actor=None, actor_name=None):
	actor = actor or frappe.session.user
	frappe.get_doc(
		{
			"doctype": "Order Status Log",
			"sales_order": sales_order,
			"from_status": from_status,
			"to_status": to_status,
			"actor": actor if frappe.db.exists("User", actor) else None,
			"actor_name": actor_name or frappe.utils.get_fullname(actor),
			"log_time": now_datetime(),
			"note": note,
		}
	).insert(ignore_permissions=True)


def customer_of_user(user=None):
	user = user or frappe.session.user
	if user in ("Guest", "Administrator"):
		return None
	contact = frappe.db.get_value("Contact", {"user": user}, "name") or frappe.db.get_value(
		"Contact", {"email_id": user}, "name"
	)
	if not contact:
		return None
	return frappe.db.get_value(
		"Dynamic Link",
		{"parenttype": "Contact", "parent": contact, "link_doctype": "Customer"},
		"link_name",
	)


def actor_kinds(so, user=None, system=False):
	"""Xác định các vai trò nghiệp vụ mà người dùng hiện tại có trên đơn."""
	user = user or frappe.session.user
	kinds = set()
	if system:
		kinds.add(ACTOR_SYSTEM)

	roles = set(frappe.get_roles(user))
	if roles.intersection(STAFF_ROLES):
		kinds.add(ACTOR_STAFF)
	if "System Manager" in roles:
		kinds.add(ACTOR_SHIPPER)
	if ROLE_SHIPPER in roles:
		if "System Manager" in roles or roles.intersection(STAFF_ROLES):
			if not so.get("omni_shipper") or so.omni_shipper == user:
				kinds.add(ACTOR_SHIPPER)
		else:
			from omni_retail.omni_retail.doctype.pos_shipper.pos_shipper import get_shipper_profile

			profile = get_shipper_profile(user)
			same_shipper = not so.get("omni_shipper") or so.omni_shipper == user
			if profile and cint(profile.is_active):
				order_store = so.get("omni_assigned_store")
				same_store = (not order_store) or (order_store == profile.retail_store)
				if same_shipper and same_store:
					kinds.add(ACTOR_SHIPPER)
			elif so.get("omni_shipper") == user:
				# Cho phép shipper hoàn tất đơn cũ đã lỡ gán trực tiếp trước khi thiết lập POS Shipper
				kinds.add(ACTOR_SHIPPER)
	if so.customer and customer_of_user(user) == so.customer:
		kinds.add(ACTOR_CUSTOMER)
	return kinds


def allowed_actions(so, user=None):
	if not cint(so.get("omni_is_online")) or so.docstatus == 0:
		return []
	return next_statuses(
		so.omni_status,
		so.omni_delivery_method,
		actor_kinds(so, user),
	)


def transition(sales_order, to_status, note=None, system=False):
	"""Giữ API nội bộ cũ, chuyển toàn bộ xử lý qua state_machine.transition."""
	from omni_retail.orders.state_machine import transition as run_transition

	return run_transition(
		sales_order,
		to_status,
		actor="Hệ thống" if system else frappe.session.user,
		reason=note,
		system=system,
	)


def confirm_payment(sales_order, reference=None, system=False, source=None):
	"""Đánh dấu chuyển khoản đã xác nhận; bút toán chỉ được tạo khi đơn hoàn tất."""
	so = frappe.get_doc("Sales Order", sales_order, for_update=True)
	if not system and ACTOR_STAFF not in actor_kinds(so):
		frappe.throw("Bạn không có quyền xác nhận thanh toán.", frappe.PermissionError)
	if so.omni_payment_method != PAY_TRANSFER:
		frappe.throw("Chỉ xác nhận được đơn thanh toán chuyển khoản.")
	if so.docstatus != 1 or so.omni_status in (CANCELLED, RETURNED, DONE):
		frappe.throw("Không thể xác nhận thanh toán cho đơn ở trạng thái này.")
	if cint(so.omni_payment_confirmed):
		frappe.throw("Đơn đã được xác nhận thanh toán.")

	actor = "Guest" if system else frappe.session.user
	note = f"Xác nhận đã nhận chuyển khoản ({reference or so.name})"
	if source:
		note = f"{source}: {note}"
	frappe.db.set_value(
		"Sales Order",
		so.name,
		{"omni_payment_confirmed": 1, "omni_payment_reference": reference or so.name},
	)
	add_log(
		so.name,
		so.omni_status,
		so.omni_status,
		note,
		actor=actor,
		actor_name=source or ("Hệ thống" if system else None),
	)
	shipper_dispatch = None
	if (
		so.omni_delivery_method == DELIVERY_HOME
		and so.get("omni_assigned_store")
		and not so.get("omni_shipper")
		and so.get("omni_shipper_dispatch_status") == DISPATCH_WAITING
	):
		from omni_retail.orders.dispatch import auto_dispatch_shipper_for_order

		shipper_dispatch = auto_dispatch_shipper_for_order(so.name, system_auto=True)
	return {"sales_order": so.name, "confirmed": True, "shipper_dispatch": shipper_dispatch}


def notify_customer(so, status, note=None):
	try:
		email = so.get("contact_email") or frappe.db.get_value("Customer", so.customer, "email_id")
		if not email:
			return
		host = frappe.utils.get_url()
		extra = ""
		if status == READY_PICKUP and so.get("omni_pickup_store"):
			store = frappe.db.get_value(
				"Retail Store", so.omni_pickup_store, ["store_name", "address"], as_dict=True
			)
			days = cint(settings().pickup_expiry_days) or 5
			extra = (
				f"<p>Mời bạn đến nhận hàng tại <b>{store.store_name}</b> ({store.address or ''}) "
				f"trong vòng {days} ngày.</p>"
			)
		if note and status in (FAILED, CANCELLED):
			extra += f"<p>Ghi chú: {frappe.utils.escape_html(note)}</p>"
		frappe.sendmail(
			recipients=[email],
			subject=f"Đơn hàng {so.name}: {status}",
			message=(
				f"<p>Xin chào {frappe.utils.escape_html(so.customer_name or '')},</p>"
				f"<p>Đơn hàng <b>{so.name}</b> của bạn đã chuyển sang trạng thái: <b>{status}</b>.</p>"
				f"{extra}<p><a href='{host}/orders/{so.name}'>Xem chi tiết đơn hàng</a></p>"
			),
			reference_doctype="Sales Order",
			reference_name=so.name,
		)
	except Exception:
		frappe.log_error(title="omni_retail: gửi email trạng thái đơn thất bại")
