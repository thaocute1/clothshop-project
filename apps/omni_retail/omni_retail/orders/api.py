"""API whitelisted cho desk, webshop và cổng shipper."""

import frappe
from frappe.utils import add_days, cint, flt, getdate, now_datetime, nowdate

from omni_retail.constants import (
	ACTOR_CUSTOMER,
	ACTOR_SHIPPER,
	ACTOR_STAFF,
	CANCELLED,
	DELIVERY_PICKUP,
	DONE,
	DELIVERY_HOME,
	FAILED,
	PAY_COD,
	PAY_TRANSFER,
	PENDING,
	PROCESSING,
	READY_PICKUP,
	READY_SHIP,
	RETURNED,
	ROLE_SHIPPER,
	SHIPPING,
)
from omni_retail.orders import service


@frappe.whitelist()
def transition(sales_order, to_status, note=None):
	return service.transition(sales_order, to_status, note)


@frappe.whitelist()
def confirm_payment(sales_order, reference=None):
	return service.confirm_payment(sales_order, reference)


@frappe.whitelist()
def cancel_my_order(sales_order, note=None):
	return service.transition(sales_order, CANCELLED, note or "Khách hàng hủy đơn")


@frappe.whitelist()
def get_order_tracking(sales_order):
	"""Thông tin theo dõi đơn: trạng thái, timeline, thao tác được phép với người gọi."""
	so = frappe.get_doc("Sales Order", sales_order)
	if not cint(so.get("omni_is_online")):
		return None
	kinds = service.actor_kinds(so)
	is_staff = ACTOR_STAFF in kinds
	is_allowed_shipper = ACTOR_SHIPPER in kinds or so.get("omni_shipper") == frappe.session.user
	if not (is_staff or ACTOR_CUSTOMER in kinds or is_allowed_shipper):
		frappe.throw("Không có quyền xem đơn này.", frappe.PermissionError)

	logs = frappe.get_all(
		"Order Status Log",
		filters={"sales_order": so.name},
		fields=["from_status", "to_status", "log_time", "note", "actor_name"],
		order_by="log_time asc, creation asc",
	)
	if not is_staff:
		for row in logs:
			row.pop("actor_name", None)

	if so.omni_delivery_method == DELIVERY_PICKUP:
		steps = [PENDING, PROCESSING, READY_PICKUP, DONE]
	else:
		steps = [PENDING, PROCESSING, READY_SHIP, SHIPPING, DONE]

	store = None
	if so.get("omni_pickup_store"):
		store = frappe.db.get_value(
			"Retail Store", so.omni_pickup_store, ["store_name", "address", "phone"], as_dict=True
		)
	s = service.settings()
	transfer_pending = (
		so.omni_payment_method == PAY_TRANSFER
		and not cint(so.omni_payment_confirmed)
		and so.omni_status not in (CANCELLED, RETURNED)
	)
	vietqr_url = None
	payos_checkout_url = None
	payment_content = so.name if transfer_pending else None
	payment_amount = flt(so.grand_total) if transfer_pending else None
	bank_transfer_info = None
	payment_setup_required = False

	if transfer_pending:
		from omni_retail.payments import payos

		if payos.get_config().enabled:
			link = payos.create_payos_payment(so)
			if link and link.get("paid"):
				so.reload()
				transfer_pending = False
			elif link:
				vietqr_url = link.get("vietqr_url")
				payos_checkout_url = link.get("checkout_url")
				payment_content = link.get("payment_content") or so.name
				payment_amount = link.get("payment_amount") or flt(so.grand_total)
				if link.get("account_number"):
					bank_transfer_info = f"PayOS · STK: {link.get('account_number')} · Chủ TK: {link.get('account_name') or ''}"
			else:
				payment_setup_required = True
		else:
			payment_setup_required = True
	return_request = None
	if frappe.db.exists("DocType", "Return Request"):
		rr_rows = frappe.get_all(
			"Return Request",
			filters={"sales_order": so.name},
			fields=["name", "request_type", "status", "return_method", "return_store"],
			order_by="creation desc",
			limit=1,
		)
		if rr_rows:
			return_request = rr_rows[0]
	return {
		"name": so.name,
		"status": so.omni_status,
		"steps": steps,
		"delivery_method": so.omni_delivery_method,
		"payment_method": so.omni_payment_method,
		"payment_confirmed": cint(so.omni_payment_confirmed),
		"refund_required": cint(so.get("omni_refund_required")),
		"return_request": return_request,
		"bank_transfer_info": bank_transfer_info,
		"payment_amount": payment_amount,
		"payment_content": payment_content,
		"vietqr_url": vietqr_url,
		"payos_checkout_url": payos_checkout_url,
		"payment_setup_required": payment_setup_required,
		"store": store,
		"assigned_store": so.get("omni_assigned_store"),
		"shipper": frappe.utils.get_fullname(so.omni_shipper) if so.get("omni_shipper") else None,
		"shipper_dispatch_status": so.get("omni_shipper_dispatch_status"),
		"shipper_dispatch_note": so.get("omni_shipper_dispatch_note"),
		"logs": logs,
		"actions": service.allowed_actions(so),
		"is_staff": is_staff,
		"can_confirm_payment": bool(
			is_staff
			and so.omni_payment_method == PAY_TRANSFER
			and not cint(so.omni_payment_confirmed)
			and so.omni_status not in (CANCELLED, RETURNED, DONE)
			and so.docstatus == 1
		),
	}


# ----------------------------------------------------------------------------
# Shipper
# ----------------------------------------------------------------------------


def _require_shipper():
	roles = frappe.get_roles()
	if ROLE_SHIPPER not in roles and "System Manager" not in roles:
		frappe.throw("Chỉ dành cho shipper.", frappe.PermissionError)


def shipper_collection(payment_method, payment_confirmed, total, advance_paid=0):
	"""Số tiền shipper phải thu và nhãn hiển thị trên thẻ đơn.

	Chỉ đơn COD mới thu hộ. Đơn chuyển khoản không bao giờ thu tiền mặt, kể cả khi
	chưa xác nhận tiền về (trường hợp này cửa hàng phải xử lý, shipper không thu).
	"""
	if payment_method == PAY_COD and not cint(payment_confirmed):
		return max(flt(total) - flt(advance_paid), 0), "cod"
	if payment_method == PAY_TRANSFER and not cint(payment_confirmed):
		return 0, "transfer_unconfirmed"
	return 0, "paid"


def _order_card(name, include_details=True):
	so = frappe.get_doc("Sales Order", name)
	if not include_details:
		return {
			"name": so.name,
			"status": so.omni_status,
			"customer_name": "Đơn giao hàng đang chờ nhận",
			"details_hidden": True,
		}

	collect, payment_state = shipper_collection(
		so.omni_payment_method,
		so.omni_payment_confirmed,
		so.rounded_total or so.grand_total,
		so.advance_paid,
	)
	addr_name = so.get("shipping_address_name") or so.get("customer_address")
	address, addr_phone = "", ""
	if addr_name:
		a = frappe.db.get_value(
			"Address", addr_name, ["address_line1", "address_line2", "city", "state", "phone"], as_dict=True
		)
		if a:
			address = ", ".join(x.strip() for x in (a.address_line1, a.address_line2, a.city, a.state) if x and x.strip())
			addr_phone = a.phone or ""
	return {
		"name": so.name,
		"status": so.omni_status,
		"customer_name": so.customer_name,
		"phone": so.get("contact_mobile") or so.get("contact_phone") or addr_phone,
		"address": address,
		"grand_total": flt(so.rounded_total or so.grand_total),
		"collect_amount": collect,
		"payment_state": payment_state,
		"payment_method": so.omni_payment_method,
		"attempts": cint(so.omni_delivery_attempts),
		"items": [
			{"item_name": d.item_name + (" (quà tặng)" if cint(d.get("is_free_item")) else ""), "qty": d.qty}
			for d in so.items
		],
		"modified": so.modified,
	}


def _fmt_vnd(amount):
	return f"{int(round(flt(amount))):,}".replace(",", ".") + " đ"


def get_shipper_cod_status(user=None):
	"""Đánh giá trạng thái giữ tiền COD, hạn mức & quá hạn nộp đối soát của 1 shipper."""
	user = user or frappe.session.user
	settings = frappe.get_cached_doc("Omni Retail Settings")
	cod_limit = flt(settings.get("cod_hold_limit"))
	if settings.get("cod_hold_limit") is None:
		cod_limit = 5000000.0
	overdue_days = cint(settings.get("cod_overdue_days"))
	if settings.get("cod_overdue_days") is None:
		overdue_days = 1
	reminder_time = (settings.get("cod_reminder_time") or "20:30").strip()

	rows = frappe.db.sql(
		"""
		SELECT name, COALESCE(NULLIF(rounded_total, 0), grand_total) AS cod_amount,
			omni_delivered_at, modified
		FROM `tabSales Order`
		WHERE docstatus = 1
			AND omni_is_online = 1
			AND omni_status = %s
			AND omni_payment_method = %s
			AND COALESCE(omni_cod_remitted, 0) = 0
			AND omni_shipper = %s
		ORDER BY COALESCE(omni_delivered_at, modified) ASC
		""",
		(DONE, PAY_COD, user),
		as_dict=True,
	)

	today = getdate(nowdate())
	overdue_cutoff = add_days(today, -overdue_days) if overdue_days > 0 else None

	held_cod = 0.0
	overdue_orders = []
	overdue_amount = 0.0
	for r in rows:
		amt = flt(r.cod_amount)
		held_cod += amt
		delivered_date = getdate(r.omni_delivered_at or r.modified)
		if overdue_cutoff and delivered_date <= overdue_cutoff:
			overdue_orders.append(
				{
					"name": r.name,
					"amount": amt,
					"delivered_date": str(delivered_date),
				}
			)
			overdue_amount += amt

	is_over_limit = bool(cod_limit > 0 and held_cod >= cod_limit)
	is_overdue = bool(len(overdue_orders) > 0)
	pickup_blocked = is_over_limit or is_overdue
	near_limit = bool(not pickup_blocked and cod_limit > 0 and held_cod >= cod_limit * 0.8)

	block_reasons = []
	if is_over_limit:
		block_reasons.append(
			f"Vượt hạn mức giữ COD ({_fmt_vnd(held_cod)} / {_fmt_vnd(cod_limit)})"
		)
	if is_overdue:
		block_reasons.append(
			f"Có {len(overdue_orders)} đơn COD quá hạn nộp ({_fmt_vnd(overdue_amount)} từ ngày {overdue_orders[0]['delivered_date']})"
		)

	now_dt = now_datetime()
	reminder_window = bool(held_cod > 0 and 18 <= now_dt.hour < 21)

	return {
		"shipper": user,
		"held_cod": held_cod,
		"held_count": len(rows),
		"cod_hold_limit": cod_limit,
		"cod_overdue_days": overdue_days,
		"overdue_count": len(overdue_orders),
		"overdue_amount": overdue_amount,
		"overdue_orders": overdue_orders,
		"is_over_limit": is_over_limit,
		"is_overdue": is_overdue,
		"pickup_blocked": pickup_blocked,
		"near_limit": near_limit,
		"reminder_window": reminder_window,
		"reminder_time": reminder_time,
		"block_reasons": block_reasons,
	}


@frappe.whitelist()
def shipper_board():
	_require_shipper()
	from omni_retail.omni_retail.doctype.pos_shipper.pos_shipper import get_shipper_profile

	user = frappe.session.user
	roles = set(frappe.get_roles(user))
	is_admin = "System Manager" in roles or user == "Administrator"
	profile = get_shipper_profile(user)

	base = {"docstatus": 1, "omni_is_online": 1}
	today_orders = frappe.db.sql(
		"""
		SELECT COUNT(DISTINCT osl.sales_order)
		FROM `tabOrder Status Log` osl
		INNER JOIN `tabSales Order` so ON so.name = osl.sales_order
		WHERE osl.actor = %s
			AND DATE(osl.log_time) = %s
			AND so.docstatus = 1
			AND so.omni_is_online = 1
		""",
		(user, nowdate()),
	)[0][0]
	cod_control = get_shipper_cod_status(user)
	held_cod = cod_control["held_cod"]

	# Đơn chờ nhận: phân quyền chặt theo chi nhánh POS được gán của Shipper
	available = []
	if is_admin:
		available = [
			r.name
			for r in frappe.db.sql(
				"""
				SELECT name
				FROM `tabSales Order`
				WHERE docstatus = 1
					AND omni_is_online = 1
					AND omni_delivery_method = %s
					AND omni_status IN (%s, %s)
					AND (omni_payment_method != %s OR COALESCE(omni_payment_confirmed, 0) = 1)
				ORDER BY omni_ready_at ASC, modified ASC
				""",
				(DELIVERY_HOME, PROCESSING, READY_SHIP, PAY_TRANSFER),
				as_dict=True,
			)
		]
	elif profile and cint(profile.is_active) and profile.get("retail_store"):
		available = [
			r.name
			for r in frappe.db.sql(
				"""
				SELECT name
				FROM `tabSales Order`
				WHERE docstatus = 1
					AND omni_is_online = 1
					AND omni_delivery_method = %s
					AND omni_status IN (%s, %s)
					AND omni_assigned_store = %s
					AND (COALESCE(omni_shipper, '') = '' OR omni_shipper = %s)
					AND (omni_payment_method != %s OR COALESCE(omni_payment_confirmed, 0) = 1)
				ORDER BY omni_ready_at ASC, modified ASC
				""",
				(DELIVERY_HOME, PROCESSING, READY_SHIP, profile.retail_store, user, PAY_TRANSFER),
				as_dict=True,
			)
		]

	mine = frappe.get_all(
		"Sales Order",
		filters={**base, "omni_status": SHIPPING, "omni_shipper": user},
		pluck="name",
		order_by="modified asc",
	)
	history = frappe.get_all(
		"Sales Order",
		filters={"omni_is_online": 1, "omni_status": ["in", [DONE, FAILED]], "omni_shipper": user},
		pluck="name",
		order_by="modified desc",
		limit=15,
	)
	today_remittances = []
	if frappe.db.exists("DocType", "COD Remittance"):
		today_remittances = frappe.get_all(
			"COD Remittance",
			filters={"shipper": user, "posting_date": nowdate(), "docstatus": ["in", [0, 1]]},
			fields=["name", "docstatus", "expected_amount", "actual_amount"],
			order_by="modified desc",
			limit=10,
		)

	max_orders = cint(profile.max_active_orders) if profile else 0
	active_deliveries = len(mine)
	store_name = (
		frappe.db.get_value("Retail Store", profile.retail_store, "store_name")
		if profile and profile.get("retail_store")
		else None
	)
	store_info = {
		"retail_store": profile.retail_store if profile else None,
		"store_name": store_name or (profile.retail_store if profile else None),
		"is_active": cint(profile.is_active) if profile else 0,
		"can_accept_orders": cint(profile.can_accept_orders) if profile else 0,
		"max_active_orders": max_orders,
		"active_deliveries": active_deliveries,
		"capacity_reached": bool(max_orders > 0 and active_deliveries >= max_orders),
		"unassigned_store": bool(not is_admin and not (profile and profile.get("retail_store"))),
	}
	return {
		"user": frappe.utils.get_fullname(user),
		"summary": {
			"today_orders": cint(today_orders),
			"held_cod": flt(held_cod),
			"cod_control": cod_control,
			"today_remittances": today_remittances,
			"store_info": store_info,
		},
		"available": [_order_card(n, include_details=False) for n in available],
		"mine": [_order_card(n) for n in mine],
		"history": [_order_card(n) for n in history],
	}


@frappe.whitelist()
def shipper_action(sales_order, action, note=None):
	_require_shipper()
	from omni_retail.omni_retail.doctype.pos_shipper.pos_shipper import get_shipper_profile

	target = {"pickup": SHIPPING, "delivered": DONE, "failed": FAILED}.get(action)
	if not target:
		frappe.throw("Thao tác không hợp lệ.")

	user = frappe.session.user
	roles = set(frappe.get_roles(user))
	is_admin = "System Manager" in roles or user == "Administrator"
	so = frappe.get_doc("Sales Order", sales_order)

	if not is_admin:
		profile = get_shipper_profile(user)
		if not profile or not profile.get("retail_store"):
			if action == "pickup" or so.get("omni_shipper") != user:
				frappe.throw(
					"Tài khoản Shipper chưa được gán vào chi nhánh POS nào. Vui lòng liên hệ Quản lý.",
					frappe.PermissionError,
				)
		else:
			if so.get("omni_shipper") and so.get("omni_shipper") != user:
				frappe.throw("Đơn hàng này đã được phân công cho Shipper khác.", frappe.PermissionError)
			if so.get("omni_assigned_store") != profile.retail_store:
				# Cho phép hoàn tất đơn cũ đã lỡ gán trực tiếp trước khi đổi chi nhánh, nhưng chặn nhận mới/đơn chi nhánh khác
				if not (action in ("delivered", "failed") and so.get("omni_shipper") == user):
					frappe.throw(
						f"Bạn thuộc chi nhánh {profile.retail_store}, không có quyền xử lý đơn của chi nhánh {so.get('omni_assigned_store') or 'chưa phân'}.",
						frappe.PermissionError,
					)

	if action == "pickup":
		if not is_admin:
			profile = get_shipper_profile(user)
			if not profile or not cint(profile.is_active):
				frappe.throw("Tài khoản Shipper đang ngừng hoạt động.", frappe.ValidationError)
			if not cint(profile.can_accept_orders):
				frappe.throw("Tài khoản Shipper đang tạm ngưng nhận đơn mới.", frappe.ValidationError)
			max_orders = cint(profile.max_active_orders)
			if max_orders > 0:
				active_cnt = frappe.db.count(
					"Sales Order",
					{
						"docstatus": 1,
						"omni_is_online": 1,
						"omni_status": SHIPPING,
						"omni_shipper": user,
					},
				)
				if active_cnt >= max_orders:
					frappe.throw(
						f"Bạn đã đạt giới hạn tối đa {max_orders} đơn đang giao cùng lúc ({active_cnt}/{max_orders}). Vui lòng hoàn tất đơn hiện tại trước khi nhận thêm.",
						frappe.ValidationError,
					)

		cod_status = get_shipper_cod_status(user)
		if cod_status["pickup_blocked"]:
			reasons = "; ".join(cod_status["block_reasons"])
			frappe.throw(
				f"Tạm khóa nhận đơn mới: {reasons}. Vui lòng nộp tiền đối soát COD tại cửa hàng trước khi tiếp tục nhận đơn.",
				frappe.ValidationError,
			)
		if so.omni_status == PROCESSING:
			# Chạy kiểm tra tồn kho và ghi nhận trạng thái sẵn sàng trước khi shipper nhận.
			service.transition(sales_order, READY_SHIP, "Đơn được chuyển sẵn sàng giao khi shipper nhận.", system=True)
	return service.transition(sales_order, target, note)


@frappe.whitelist()
def upload_delivery_proof(sales_order=None):
	"""Cho phép shipper đang giao đơn tải ảnh xác nhận giao hàng đính kèm vào Sales Order."""
	_require_shipper()
	sales_order = sales_order or frappe.form_dict.get("sales_order") or frappe.form_dict.get("docname")
	if not sales_order or not frappe.db.exists("Sales Order", sales_order):
		frappe.throw("Không tìm thấy đơn hàng.")

	so = frappe.get_doc("Sales Order", sales_order)
	user = frappe.session.user
	is_admin = "System Manager" in frappe.get_roles(user) or user == "Administrator"
	if not cint(so.get("omni_is_online")) or so.docstatus != 1:
		frappe.throw("Đơn hàng không hợp lệ.")
	if not is_admin and (so.get("omni_status") != SHIPPING or so.get("omni_shipper") != user):
		frappe.throw("Bạn chỉ có thể tải ảnh cho đơn hàng mình đang trực tiếp giao.", frappe.PermissionError)

	uploaded = frappe.request.files.get("file") if getattr(frappe, "request", None) else None
	if not uploaded:
		frappe.throw("Vui lòng chọn ảnh xác nhận giao hàng.")

	content_type = (uploaded.mimetype or "").lower()
	if not content_type.startswith("image/") or content_type == "image/svg+xml":
		frappe.throw("Chỉ chấp nhận tệp hình ảnh (JPG, PNG, WEBP...).")

	content = uploaded.stream.read()
	if not content:
		frappe.throw("Tệp ảnh rỗng.")
	if len(content) > 10 * 1024 * 1024:
		frappe.throw("Ảnh quá lớn (tối đa 10MB).")

	file_doc = frappe.get_doc(
		{
			"doctype": "File",
			"file_name": uploaded.filename or f"proof-{so.name}.jpg",
			"attached_to_doctype": "Sales Order",
			"attached_to_name": so.name,
			"is_private": 1,
			"content": content,
		}
	)
	file_doc.flags.ignore_permissions = True
	file_doc.insert(ignore_permissions=True)
	return {"name": file_doc.name, "file_url": file_doc.file_url}
