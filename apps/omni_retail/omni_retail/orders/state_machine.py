"""Trạng thái hợp lệ và điểm vào duy nhất cho vòng đời đơn online."""

import frappe
from frappe.utils import cint, now_datetime

from omni_retail.constants import (
	ACTOR_CUSTOMER,
	ACTOR_SHIPPER,
	ACTOR_STAFF,
	ACTOR_SYSTEM,
	CANCELLED,
	DELIVERY_HOME,
	DELIVERY_PICKUP,
	DONE,
	FAILED,
	PENDING,
	PROCESSING,
	READY_PICKUP,
	READY_SHIP,
	RETURNED,
	SHIPPING,
)


class TransitionError(Exception):
	pass


_BOTH = (DELIVERY_HOME, DELIVERY_PICKUP)

# (trạng thái hiện tại, trạng thái đích): (actor được phép, hình thức nhận hàng)
TRANSITIONS = {
	(PENDING, PROCESSING): ((ACTOR_STAFF,), _BOTH),
	# Shipper nhận đơn đã được xác nhận: hệ thống hoàn tất bước chuẩn bị giao.
	(PROCESSING, READY_SHIP): ((ACTOR_STAFF, ACTOR_SYSTEM), (DELIVERY_HOME,)),
	(PROCESSING, READY_PICKUP): ((ACTOR_STAFF,), (DELIVERY_PICKUP,)),
	(READY_SHIP, SHIPPING): ((ACTOR_SHIPPER, ACTOR_SYSTEM), (DELIVERY_HOME,)),
	(SHIPPING, DONE): ((ACTOR_SHIPPER,), (DELIVERY_HOME,)),
	(SHIPPING, FAILED): ((ACTOR_SHIPPER,), (DELIVERY_HOME,)),
	(FAILED, READY_SHIP): ((ACTOR_STAFF,), (DELIVERY_HOME,)),
	(READY_PICKUP, DONE): ((ACTOR_STAFF,), (DELIVERY_PICKUP,)),
	(DONE, RETURNED): ((ACTOR_STAFF,), _BOTH),
	(PENDING, CANCELLED): ((ACTOR_CUSTOMER, ACTOR_STAFF, ACTOR_SYSTEM), _BOTH),
	(PROCESSING, CANCELLED): ((ACTOR_STAFF, ACTOR_SYSTEM), _BOTH),
	(READY_SHIP, CANCELLED): ((ACTOR_STAFF, ACTOR_SYSTEM), (DELIVERY_HOME,)),
	(READY_PICKUP, CANCELLED): ((ACTOR_STAFF, ACTOR_SYSTEM), (DELIVERY_PICKUP,)),
	(FAILED, CANCELLED): ((ACTOR_STAFF, ACTOR_SYSTEM), (DELIVERY_HOME,)),
}


def next_statuses(current, delivery_method, actors):
	"""Trả về trạng thái đích hợp lệ với một trong các actor được cung cấp."""
	actors = set(actors or ())
	return [
		target
		for (source, target), (allowed, methods) in TRANSITIONS.items()
		if source == current and delivery_method in methods and actors.intersection(allowed)
	]


def check_transition(current, target, delivery_method, actors):
	"""Ném TransitionError nếu bước chuyển trạng thái không hợp lệ."""
	rule = TRANSITIONS.get((current, target))
	if not rule:
		raise TransitionError(f"Không thể chuyển đơn từ «{current}» sang «{target}».")

	allowed, methods = rule
	if delivery_method not in methods:
		raise TransitionError(f"Trạng thái «{target}» không áp dụng cho đơn «{delivery_method}».")
	if not set(actors or ()).intersection(allowed):
		raise TransitionError(f"Bạn không có quyền chuyển đơn sang «{target}».")
	return True


def should_cancel_after_delivery_failure(failure_count, max_attempts):
	"""Sau N lần thất bại vẫn cho phép thử lại; lần N+1 sẽ tự hủy."""
	return cint(failure_count) > cint(max_attempts)


def transition(so_name, to_status, actor=None, reason=None, system=False):
	"""Thực hiện một chuyển trạng thái, action nghiệp vụ và audit log trong cùng transaction."""
	actor = actor or frappe.session.user
	if not system and actor != frappe.session.user:
		frappe.throw("Không được chuyển trạng thái thay cho người dùng khác.", frappe.PermissionError)

	so = frappe.get_doc("Sales Order", so_name, for_update=True)
	if not cint(so.get("omni_is_online")):
		frappe.throw("Đơn này không phải đơn online.")
	if so.docstatus != 1:
		frappe.throw("Đơn hàng chưa được ghi nhận hoặc đã hủy.")

	return _perform_transition(
		so,
		so.omni_status,
		to_status,
		actor=actor,
		reason=reason,
		system=system,
		status_already_saved=False,
	)


def validate_before_save(doc, _method=None):
	"""Chặn thay đổi trực tiếp bỏ qua bước trạng thái hoặc quyền trên Sales Order."""
	if doc.doctype != "Sales Order" or not cint(doc.get("omni_is_online")) or doc.docstatus != 1:
		return

	old_doc = doc.get_doc_before_save()
	if not old_doc or old_doc.get("omni_status") == doc.get("omni_status"):
		return

	from omni_retail.orders import service

	try:
		check_transition(
			old_doc.get("omni_status"),
			doc.get("omni_status"),
			doc.get("omni_delivery_method"),
			service.actor_kinds(doc),
		)
	except TransitionError as exc:
		frappe.throw(str(exc), frappe.PermissionError)


def process_saved_transition(doc, _method=None):
	"""Chạy cùng action/log pipeline khi người dùng đổi đúng một bước qua form hoặc Kanban."""
	if doc.doctype != "Sales Order" or not cint(doc.get("omni_is_online")) or doc.docstatus != 1:
		return

	old_doc = doc.get_doc_before_save()
	if not old_doc or old_doc.get("omni_status") == doc.get("omni_status"):
		return

	_perform_transition(
		doc,
		old_doc.get("omni_status"),
		doc.get("omni_status"),
		actor=frappe.session.user,
		reason=frappe.form_dict.get("reason"),
		system=False,
		status_already_saved=True,
	)


def _perform_transition(so, current, target, actor, reason, system, status_already_saved):
	from omni_retail.orders import actions, service

	try:
		check_transition(
			current,
			target,
			so.omni_delivery_method,
			service.actor_kinds(so, system=system),
		)
	except TransitionError as exc:
		frappe.throw(str(exc), frappe.PermissionError)

	updates = actions.run_transition_actions(so, target, actor, reason)
	if not status_already_saved:
		updates["omni_status"] = target

	if updates:
		frappe.db.set_value("Sales Order", so.name, updates, update_modified=False)
	if not status_already_saved:
		frappe.db.set_value("Sales Order", so.name, "modified", now_datetime(), update_modified=False)

	log_actor = frappe.session.user
	service.add_log(
		so.name,
		current,
		target,
		reason,
		actor=log_actor,
		actor_name="Hệ thống" if system else None,
	)
	service.notify_customer(so, target, reason)

	if target == FAILED:
		failure_count = updates.get("omni_delivery_failures")
		if failure_count is None:
			failure_count = cint(so.get("omni_delivery_failures"))
		max_attempts = cint(service.settings().max_delivery_attempts) or 3
		if should_cancel_after_delivery_failure(failure_count, max_attempts):
			return transition(
				so.name,
				CANCELLED,
				actor="Hệ thống",
				reason=f"Đơn tự hủy sau {failure_count} lần giao thất bại.",
				system=True,
			)

	return {"sales_order": so.name, "status": target}
