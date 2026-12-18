"""Quản lý yêu cầu Hủy đơn / Trả hàng (Online & BORIS tại chi nhánh) và Hoàn tiền cho khách."""

import frappe
from frappe.model.document import Document
from frappe.utils import cint, date_diff, flt, now_datetime, nowdate

from omni_retail.constants import (
	CANCELLED,
	DONE,
	PAY_TRANSFER,
	PENDING,
	PROCESSING,
	RETURNED,
	ROLE_SALES_STAFF,
	ROLE_SHIPPER,
	ROLE_STORE_MANAGER,
	ROLE_WAREHOUSE_MANAGER,
)

REQ_RETURN = "Trả hàng hoàn tiền"
REQ_CANCEL = "Hủy đơn hàng"

RETURN_BORIS = "Trả tại chi nhánh (BORIS)"
RETURN_SHIP = "Gửi vận chuyển về kho"

REFUND_TRANSFER = "Chuyển khoản ngân hàng"
REFUND_CASH = "Tiền mặt tại chi nhánh"
REFUND_NONE = "Không cần hoàn tiền"

ST_PENDING = "Chờ duyệt"
ST_WAIT_SHIPPER = "Chờ shipper lấy hàng hoàn"
ST_SHIPPER_PICKING = "Shipper đang lấy hàng hoàn"
ST_WAIT_GOODS = "Chờ nhận hàng hoàn"
ST_WAIT_REFUND = "Chờ hoàn tiền"
ST_REFUNDED = "Đã hoàn tiền"
ST_CANCELLED = "Đã hủy đơn"
ST_REJECTED = "Từ chối"

ACTIVE_REQUEST_STATUSES = (ST_PENDING, ST_WAIT_SHIPPER, ST_SHIPPER_PICKING, ST_WAIT_GOODS, ST_WAIT_REFUND)


def validate_return_eligibility(omni_status, delivered_at, return_window_days, today=None):
	"""Hàm thuần Python kiểm tra đơn có đủ điều kiện yêu cầu trả hàng hay không."""
	if omni_status != DONE:
		return False, "Chỉ có thể yêu cầu trả hàng cho đơn đã giao Thành công."
	if not delivered_at:
		return False, "Đơn hàng chưa có thời điểm giao thành công."
	days = cint(return_window_days) or 7
	elapsed = date_diff(today or nowdate(), delivered_at)
	if elapsed > days:
		return False, f"Đã quá thời hạn trả hàng ({days} ngày kể từ khi nhận hàng)."
	return True, ""


def validate_cancel_eligibility(omni_status):
	"""Hàm thuần Python kiểm tra đơn có đủ điều kiện gửi yêu cầu hủy hay không."""
	if omni_status not in (PENDING, PROCESSING):
		return False, "Chỉ có thể yêu cầu hủy khi đơn đang Chờ xác nhận hoặc Đang xử lý."
	return True, ""


def validate_partial_return_items(requested_items, purchased_map, already_returned_map=None):
	"""Hàm thuần Python kiểm tra danh sách sản phẩm trả hàng một phần: 0 < return_qty <= purchased_qty - already_returned_qty."""
	if not requested_items:
		return False, "Vui lòng chọn ít nhất một sản phẩm và số lượng trả lại."
	already_returned_map = already_returned_map or {}
	totals_by_item = {}
	for row in requested_items:
		code = row.get("item_code")
		qty = flt(row.get("return_qty"))
		if not code or code not in purchased_map:
			return False, f"Sản phẩm {code or '(trống)'} không có trong đơn hàng gốc."
		if qty <= 0:
			return False, f"Số lượng trả lại của {code} phải lớn hơn 0."
		totals_by_item[code] = totals_by_item.get(code, 0.0) + qty

	for code, total_qty in totals_by_item.items():
		purchased = flt(purchased_map.get(code, 0.0))
		already = flt(already_returned_map.get(code, 0.0))
		max_returnable = max(0.0, purchased - already)
		if total_qty > max_returnable + 1e-6:
			return (
				False,
				f"Sản phẩm {code}: số lượng trả ({total_qty:g}) vượt quá số lượng còn có thể trả ({max_returnable:g} / đã mua {purchased:g}, đã trả {already:g}).",
			)
	return True, ""


@frappe.whitelist()
def get_sales_order_returnable_items(sales_order, exclude_return_request=None):
	"""Tải danh sách SKU đã mua trên Sales Order kèm số lượng đã trả và số lượng còn có thể trả."""
	if not sales_order or not frappe.db.exists("Sales Order", sales_order):
		frappe.throw("Không tìm thấy đơn hàng online.")
	so = frappe.get_doc("Sales Order", sales_order)

	# Đơn giá thực tế từ Sales Invoice gốc nếu đã xuất hóa đơn
	inv_rate_map = {}
	if so.get("omni_sales_invoice") and frappe.db.exists("Sales Invoice", so.omni_sales_invoice):
		for si_row in frappe.get_all(
			"Sales Invoice Item",
			filters={"parent": so.omni_sales_invoice},
			fields=["item_code", "net_rate", "rate"],
		):
			inv_rate_map[si_row.item_code] = flt(si_row.net_rate or si_row.rate)

	# 1. Tổng SL đã trả từ các Credit Note đã submit
	returned_map = {}
	if so.get("omni_sales_invoice"):
		ret_invs = frappe.get_all(
			"Sales Invoice",
			filters={"return_against": so.omni_sales_invoice, "docstatus": 1, "is_return": 1},
			pluck="name",
		)
		if ret_invs:
			for row in frappe.get_all(
				"Sales Invoice Item",
				filters={"parent": ["in", ret_invs]},
				fields=["item_code", "qty"],
			):
				returned_map[row.item_code] = returned_map.get(row.item_code, 0.0) + abs(flt(row.qty))

	# 2. Tổng SL đang nằm trong các Return Request đang chờ xử lý khác (tránh tạo trùng vượt quá SL mua)
	if frappe.db.exists("DocType", "Return Request Item"):
		other_reqs = frappe.get_all(
			"Return Request",
			filters={
				"sales_order": so.name,
				"request_type": REQ_RETURN,
				"status": ["in", list(ACTIVE_REQUEST_STATUSES)],
				"name": ["!=", exclude_return_request or ""],
			},
			pluck="name",
		)
		if other_reqs:
			for rrow in frappe.get_all(
				"Return Request Item",
				filters={"parent": ["in", other_reqs]},
				fields=["item_code", "return_qty"],
			):
				returned_map[rrow.item_code] = returned_map.get(rrow.item_code, 0.0) + flt(rrow.return_qty)

	# Gom theo item_code trên Sales Order (bỏ qua hàng tặng khuyến mãi)
	agg = {}
	order_codes = []
	for d in so.items:
		if cint(d.get("is_free_item")):
			continue
		if d.item_code not in agg:
			order_codes.append(d.item_code)
			agg[d.item_code] = {
				"item_code": d.item_code,
				"item_name": d.item_name,
				"purchased_qty": 0.0,
				"rate": inv_rate_map.get(d.item_code) or flt(d.net_rate or d.rate),
			}
		agg[d.item_code]["purchased_qty"] += flt(d.qty)

	out = []
	for code in order_codes:
		info = agg[code]
		purchased = flt(info["purchased_qty"])
		already = flt(returned_map.get(code, 0.0))
		returnable = max(0.0, purchased - already)
		out.append(
			{
				"item_code": code,
				"item_name": info["item_name"],
				"purchased_qty": purchased,
				"already_returned_qty": already,
				"returnable_qty": returnable,
				"rate": flt(info["rate"]),
			}
		)
	return out


def _require_manager():
	roles = set(frappe.get_roles())
	if not roles.intersection({ROLE_STORE_MANAGER, "System Manager", "Administrator"}):
		frappe.throw("Chỉ Quản lý điểm bán lẻ hoặc Quản trị hệ thống mới có quyền thực hiện thao tác này.", frappe.PermissionError)


def _require_receive_staff():
	roles = set(frappe.get_roles())
	if not roles.intersection({ROLE_STORE_MANAGER, ROLE_SALES_STAFF, ROLE_WAREHOUSE_MANAGER, "System Manager", "Administrator"}):
		frappe.throw("Bạn không có quyền xác nhận nhận hàng hoàn.", frappe.PermissionError)


class ReturnRequest(Document):
	def validate(self):
		if not self.sales_order or not frappe.db.exists("Sales Order", self.sales_order):
			frappe.throw("Đơn hàng online không tồn tại.")
		so = frappe.get_doc("Sales Order", self.sales_order)
		if not cint(so.get("omni_is_online")):
			frappe.throw("Chỉ áp dụng cho đơn hàng online.")

		self.customer = so.customer
		self.customer_name = so.customer_name
		if not self.posting_date:
			self.posting_date = nowdate()

		# Kiểm tra trùng yêu cầu đang mở
		dup = frappe.db.exists(
			"Return Request",
			{
				"sales_order": self.sales_order,
				"name": ["!=", self.name or ""],
				"status": ["in", list(ACTIVE_REQUEST_STATUSES)],
			},
		)
		if dup:
			frappe.throw(f"Đơn hàng {self.sales_order} đang có yêu cầu {dup} chờ xử lý.")

		if self.request_type == REQ_RETURN:
			if self.is_new():
				settings = frappe.get_cached_doc("Omni Retail Settings")
				ok, msg = validate_return_eligibility(so.omni_status, so.get("omni_delivered_at"), settings.return_window_days)
				if not ok:
					frappe.throw(msg)
			if not self.return_method:
				self.return_method = RETURN_BORIS
			if self.return_method == RETURN_BORIS:
				if not self.return_store or not frappe.db.exists("Retail Store", self.return_store):
					frappe.throw("Vui lòng chọn chi nhánh nhận hàng hoàn (BORIS).")
				self.return_warehouse = frappe.db.get_value("Retail Store", self.return_store, "warehouse")
			else:
				self.return_store = None
				self.return_warehouse = frappe.db.get_single_value("Omni Retail Settings", "central_warehouse")
			if not self.refund_method or self.refund_method == REFUND_NONE:
				self.refund_method = REFUND_TRANSFER
			if self.refund_method == REFUND_CASH and self.return_method != RETURN_BORIS:
				frappe.throw("Hoàn tiền mặt tại chi nhánh chỉ áp dụng khi trả hàng tại chi nhánh (BORIS).")

			returnable_items = get_sales_order_returnable_items(
				self.sales_order, exclude_return_request=self.name
			)
			item_map = {r["item_code"]: r for r in returnable_items}
			purchased_map = {r["item_code"]: r["purchased_qty"] for r in returnable_items}
			already_map = {r["item_code"]: r["already_returned_qty"] for r in returnable_items}

			if self.meta.has_field("items"):
				if not self.get("items"):
					for r in returnable_items:
						if flt(r["returnable_qty"]) > 0:
							self.append(
								"items",
								{
									"item_code": r["item_code"],
									"item_name": r["item_name"],
									"purchased_qty": r["purchased_qty"],
									"return_qty": r["returnable_qty"],
									"rate": r["rate"],
									"amount": flt(r["returnable_qty"]) * flt(r["rate"]),
								},
							)
				if not self.get("items"):
					frappe.throw("Đơn hàng này đã hoàn trả hết số lượng sản phẩm.", frappe.ValidationError)

				# Khi đơn đã sang bước nhận hàng/hoàn tiền, chỉ cần giữ nguyên số tiền đã tính từ Credit Note nếu có
				if self.status in (ST_PENDING, ST_WAIT_SHIPPER, ST_SHIPPER_PICKING, ST_WAIT_GOODS):
					req_rows = []
					for row in self.items:
						src = item_map.get(row.item_code)
						if not src:
							frappe.throw(f"Sản phẩm {row.item_code} không thuộc đơn hàng {self.sales_order}.", frappe.ValidationError)
						row.item_name = src["item_name"]
						row.purchased_qty = src["purchased_qty"]
						row.rate = src["rate"]
						row.amount = flt(row.return_qty) * flt(src["rate"])
						req_rows.append({"item_code": row.item_code, "return_qty": row.return_qty})

					ok_items, err_items = validate_partial_return_items(req_rows, purchased_map, already_map)
					if not ok_items:
						frappe.throw(err_items, frappe.ValidationError)
					self.refund_amount = sum(flt(row.amount) for row in self.items)
				elif not flt(self.refund_amount):
					self.refund_amount = sum(flt(row.amount) for row in self.items)
			else:
				self.refund_amount = flt(so.rounded_total or so.grand_total)
		else:
			if self.is_new():
				ok, msg = validate_cancel_eligibility(so.omni_status)
				if not ok:
					frappe.throw(msg)
			self.return_method = None
			self.return_store = None
			self.return_warehouse = None
			paid = cint(so.get("omni_payment_confirmed")) and so.omni_payment_method == PAY_TRANSFER
			if paid:
				if not self.refund_method or self.refund_method == REFUND_NONE:
					self.refund_method = REFUND_TRANSFER
				self.refund_amount = flt(so.rounded_total or so.grand_total)
			else:
				self.refund_method = REFUND_NONE
				self.refund_amount = 0.0

		if self.refund_method == REFUND_TRANSFER and flt(self.refund_amount) > 0:
			if not (self.bank_name and self.bank_account_no and self.bank_account_name):
				frappe.throw("Vui lòng nhập đầy đủ Ngân hàng, Số tài khoản và Tên chủ tài khoản để nhận hoàn tiền.")


def _log_order_event(so_name, status, note):
	frappe.get_doc(
		{
			"doctype": "Order Status Log",
			"sales_order": so_name,
			"from_status": status,
			"to_status": status,
			"actor": frappe.session.user,
			"actor_name": frappe.utils.get_fullname(frappe.session.user),
			"log_time": now_datetime(),
			"note": note,
		}
	).insert(ignore_permissions=True)


@frappe.whitelist()
def approve_request(name, note=None):
	"""Quản lý duyệt yêu cầu hủy đơn hoặc trả hàng (Online / BORIS)."""
	_require_manager()
	rr = frappe.get_doc("Return Request", name)
	if rr.status != ST_PENDING:
		frappe.throw(f"Yêu cầu đang ở trạng thái «{rr.status}», không thể duyệt.")

	so = frappe.get_doc("Sales Order", rr.sales_order)
	rr.reviewed_by = frappe.session.user
	rr.reviewed_on = now_datetime()
	if note:
		rr.review_note = note

	if rr.request_type == REQ_CANCEL:
		from omni_retail.orders.state_machine import transition

		transition(
			so.name,
			CANCELLED,
			actor=frappe.session.user,
			reason=f"Quản lý duyệt hủy ({rr.name}): {note or rr.reason}",
		)
		so.reload()
		if cint(so.get("omni_refund_required")) and flt(rr.refund_amount) > 0:
			rr.status = ST_WAIT_REFUND
		else:
			rr.status = ST_CANCELLED
	else:
		# Trả hàng hoàn tiền:
		# - BORIS -> Chờ nhận hàng hoàn (khách tự mang ra chi nhánh)
		# - Gửi vận chuyển về kho -> Chờ shipper lấy hàng hoàn (chuyển sang cổng /shipper)
		if rr.return_method == RETURN_SHIP:
			rr.status = ST_WAIT_SHIPPER
			_log_order_event(
				so.name,
				so.omni_status,
				f"Quản lý duyệt yêu cầu trả hàng {rr.name} ({rr.return_method}) — đã chuyển sang Shipper lấy hàng hoàn.",
			)
		else:
			rr.status = ST_WAIT_GOODS
			loc = (
				f"chi nhánh {frappe.db.get_value('Retail Store', rr.return_store, 'store_name')}"
				if rr.return_store
				else "chi nhánh"
			)
			_log_order_event(
				so.name,
				so.omni_status,
				f"Quản lý duyệt yêu cầu trả hàng {rr.name} ({rr.return_method} - {loc}).",
			)

	rr.save(ignore_permissions=True)
	return rr.as_dict()


@frappe.whitelist()
def reject_request(name, note=None):
	"""Quản lý từ chối yêu cầu hủy đơn hoặc trả hàng."""
	_require_manager()
	if not (note or "").strip():
		frappe.throw("Vui lòng nhập lý do từ chối.")
	rr = frappe.get_doc("Return Request", name)
	if rr.status not in (ST_PENDING, ST_WAIT_SHIPPER, ST_WAIT_GOODS):
		frappe.throw(f"Không thể từ chối yêu cầu ở trạng thái «{rr.status}».")

	so = frappe.get_doc("Sales Order", rr.sales_order)
	rr.status = ST_REJECTED
	rr.reviewed_by = frappe.session.user
	rr.reviewed_on = now_datetime()
	rr.review_note = note.strip()
	rr.save(ignore_permissions=True)

	_log_order_event(so.name, so.omni_status, f"Từ chối yêu cầu {rr.name}: {note.strip()}")
	return rr.as_dict()


@frappe.whitelist(methods=["POST"])
def confirm_goods_received(name, note=None):
	"""Nhân viên chi nhánh (BORIS) hoặc kho xác nhận đã nhận hàng hoàn -> tự nhập kho đúng chi nhánh & tạo Credit Note theo đúng SKU/SL trả."""
	_require_receive_staff()
	if not frappe.db.transaction_writes:
		from omni_retail.warehouse_hub import _use_current_stock_transaction

		_use_current_stock_transaction()
	rr = frappe.get_doc("Return Request", name, for_update=True)
	rr.check_permission("read")
	central = frappe.db.get_single_value("Omni Retail Settings", "central_warehouse")
	target_warehouse = rr.return_warehouse or (central if rr.return_method != RETURN_BORIS else None)
	if not target_warehouse:
		frappe.throw("Chưa xác định kho nhận hàng hoàn.")
	frappe.get_doc("Warehouse", target_warehouse, for_update=True).check_permission("read")
	if rr.request_type == REQ_RETURN and rr.status in (ST_WAIT_REFUND, ST_REFUNDED) and rr.return_delivery_note:
		return rr.as_dict()
	if rr.request_type != REQ_RETURN or rr.status != ST_WAIT_GOODS:
		frappe.throw("Chỉ xác nhận nhận hàng hoàn khi yêu cầu đang ở trạng thái Chờ nhận hàng hoàn.")

	from omni_retail.orders import actions
	from omni_retail.orders.actions import _delivery_note_names
	from omni_retail.orders.state_machine import transition

	so = frappe.get_doc("Sales Order", rr.sales_order, for_update=True)
	return_items_map = {}
	for row in rr.get("items") or []:
		if flt(row.return_qty) > 0:
			return_items_map[row.item_code] = return_items_map.get(row.item_code, 0.0) + flt(row.return_qty)

	# Xác định trả hết 100% phần còn lại hay trả một phần
	returnable_before = get_sales_order_returnable_items(so.name, exclude_return_request=rr.name)
	if not return_items_map:
		return_items_map = {r["item_code"]: flt(r["returnable_qty"]) for r in returnable_before if flt(r["returnable_qty"]) > 0}

	fully_returned = all(
		return_items_map.get(r["item_code"], 0.0) >= flt(r["returnable_qty"]) - 1e-6
		for r in returnable_before
		if flt(r["returnable_qty"]) > 0
	)

	prev_msgs = list(getattr(frappe.local, "message_log", []) or [])
	return_dn = None
	return_si = None
	try:
		if fully_returned:
			frappe.flags.omni_return_warehouse = target_warehouse
			frappe.flags.omni_return_items = return_items_map
			transition(
				rr.sales_order,
				RETURNED,
				actor=frappe.session.user,
				reason=f"Đã nhận đủ hàng hoàn ({rr.name} · {rr.return_method}): {note or rr.reason}",
			)
		else:
			return_dn, return_si = actions.create_partial_return_documents(
				so,
				return_items_map,
				target_warehouse=target_warehouse,
			)
			summary_txt = ", ".join(f"{k} x {v:g}" for k, v in return_items_map.items())
			_log_order_event(
				so.name,
				so.omni_status,
				f"Đã nhận hàng hoàn một phần ({rr.name} · {rr.return_method}): {summary_txt}. DN={return_dn.name}, Credit Note={return_si.name}.",
			)
	finally:
		frappe.flags.omni_return_warehouse = None
		frappe.flags.omni_return_items = None
		# Ẩn thông báo kỹ thuật Credit Note mặc định của ERPNext để giao diện gọn gàng
		if hasattr(frappe.local, "message_log"):
			frappe.local.message_log = prev_msgs

	so.reload()
	if not return_dn:
		ret_dns = _delivery_note_names(so.name, is_return=1)
		rr.return_delivery_note = ret_dns[-1] if ret_dns else None
	else:
		rr.return_delivery_note = return_dn.name
	rr.return_sales_invoice = return_si.name if return_si else so.get("omni_return_sales_invoice")
	if rr.return_sales_invoice and frappe.db.exists("Sales Invoice", rr.return_sales_invoice):
		si_doc = frappe.get_doc("Sales Invoice", rr.return_sales_invoice)
		rr.refund_amount = abs(flt(si_doc.rounded_total or si_doc.grand_total))
	rr.received_by = frappe.session.user
	rr.received_on = now_datetime()
	rr.status = ST_WAIT_REFUND
	rr.save(ignore_permissions=True)
	return rr.as_dict()


@frappe.whitelist()
def get_refund_qr(name):
	"""Sinh mã VietQR hoàn tiền từ thông tin ngân hàng khách đã nhập trên Return Request."""
	_require_manager()
	rr = frappe.get_doc("Return Request", name)
	from omni_retail.payments.payos import build_refund_vietqr_url

	memo = f"Hoan tien {rr.sales_order}"
	qr_url = build_refund_vietqr_url(
		rr.bank_name, rr.bank_account_no, rr.bank_account_name, rr.refund_amount, memo
	)
	return {
		"qr_url": qr_url,
		"bank_name": rr.bank_name,
		"bank_account_no": rr.bank_account_no,
		"bank_account_name": rr.bank_account_name,
		"amount": flt(rr.refund_amount),
		"memo": memo,
	}


@frappe.whitelist()
def confirm_refund(name, refund_method=None, refund_reference=None):
	"""Quản lý xác nhận đã hoàn tiền -> tự sinh Payment Entry (Pay) và tắt cờ omni_refund_required."""
	_require_manager()
	rr = frappe.get_doc("Return Request", name)
	if rr.status != ST_WAIT_REFUND:
		frappe.throw(f"Yêu cầu đang ở trạng thái «{rr.status}», chưa sẵn sàng để hoàn tiền.")
	if rr.refund_payment_entry:
		frappe.throw(f"Yêu cầu này đã được hoàn tiền theo phiếu {rr.refund_payment_entry}.")

	method = refund_method or rr.refund_method or REFUND_TRANSFER
	if method == REFUND_TRANSFER and not (refund_reference or "").strip():
		frappe.throw("Vui lòng nhập mã giao dịch chuyển khoản hoàn tiền.")

	so = frappe.get_doc("Sales Order", rr.sales_order)
	pe = _create_refund_payment_entry(so, rr, method, (refund_reference or "").strip() or rr.name)

	rr.refund_method = method
	rr.refund_reference = (refund_reference or "").strip() or rr.name
	rr.refunded_on = now_datetime()
	rr.refund_payment_entry = pe.name
	rr.status = ST_REFUNDED
	rr.save(ignore_permissions=True)

	frappe.db.set_value("Sales Order", so.name, "omni_refund_required", 0, update_modified=False)
	_log_order_event(
		so.name,
		so.omni_status,
		f"Đã hoàn tiền {flt(rr.refund_amount):,.0f} đ ({method}, mã GD: {rr.refund_reference}, phiếu chi: {pe.name}).",
	)
	return rr.as_dict()


def _create_refund_payment_entry(so, rr, refund_method, reference_no):
	from erpnext.accounts.doctype.payment_entry.payment_entry import get_payment_entry
	from erpnext.accounts.doctype.sales_invoice.sales_invoice import get_bank_cash_account
	from erpnext.accounts.party import get_party_account

	settings = frappe.get_cached_doc("Omni Retail Settings")
	mop = (
		settings.cod_mode_of_payment
		if refund_method == REFUND_CASH
		else settings.transfer_mode_of_payment
	)
	paid_from = (get_bank_cash_account(mop, so.company) or {}).get("account") if mop else None
	if not paid_from:
		paid_from = frappe.get_cached_value("Company", so.company, "default_cash_account")

	# Nếu có Credit Note (Sales Invoice Return), sinh Payment Entry trực tiếp từ Credit Note
	if rr.return_sales_invoice and frappe.db.exists("Sales Invoice", rr.return_sales_invoice):
		pe = get_payment_entry("Sales Invoice", rr.return_sales_invoice)
		pe.payment_type = "Pay"
		if mop:
			pe.mode_of_payment = mop
		if paid_from:
			pe.paid_from = paid_from
		pe.reference_no = reference_no
		pe.reference_date = nowdate()
		pe.flags.ignore_permissions = True
		pe.insert()
		pe.submit()
		return pe

	# Trường hợp hủy đơn đã chuyển khoản (chưa xuất hóa đơn): tạo Payment Entry Pay hoàn trực tiếp cho khách
	receivable_account = get_party_account("Customer", so.customer, so.company)
	amount = flt(rr.refund_amount or so.rounded_total or so.grand_total)
	pe = frappe.get_doc(
		{
			"doctype": "Payment Entry",
			"payment_type": "Pay",
			"company": so.company,
			"posting_date": nowdate(),
			"mode_of_payment": mop,
			"party_type": "Customer",
			"party": so.customer,
			"paid_from": paid_from,
			"paid_to": receivable_account,
			"paid_amount": amount,
			"received_amount": amount,
			"reference_no": reference_no,
			"reference_date": nowdate(),
			"remarks": f"Hoàn tiền đơn hủy {so.name} ({rr.name})",
		}
	)
	pe.flags.ignore_permissions = True
	pe.insert()
	pe.submit()
	return pe


def _require_shipper_role():
	roles = set(frappe.get_roles())
	if ROLE_SHIPPER not in roles and "System Manager" not in roles and frappe.session.user != "Administrator":
		frappe.throw("Chỉ dành cho shipper.", frappe.PermissionError)


def _return_card(rr_name, include_details=True):
	rr = frappe.get_doc("Return Request", rr_name)
	if not include_details:
		return {
			"name": rr.name,
			"sales_order": rr.sales_order,
			"status": rr.status,
			"customer_name": "Yêu cầu lấy hàng hoàn đang chờ nhận",
			"reason": rr.reason,
			"details_hidden": True,
		}
	so = frappe.get_doc("Sales Order", rr.sales_order)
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
		"name": rr.name,
		"sales_order": rr.sales_order,
		"status": rr.status,
		"customer_name": so.customer_name,
		"phone": so.get("contact_mobile") or so.get("contact_phone") or addr_phone,
		"address": address,
		"reason": rr.reason,
		"customer_note": rr.customer_note or "",
		"items": [
			{"item_name": d.item_name or d.item_code, "qty": d.return_qty}
			for d in (rr.get("items") or [])
		] or [{"item_name": d.item_name, "qty": d.qty} for d in so.items],
		"return_warehouse": rr.return_warehouse or "Kho trung tâm",
		"details_hidden": False,
	}


@frappe.whitelist()
def shipper_return_board():
	"""Danh sách yêu cầu lấy hàng hoàn (Online) cho cổng Shipper."""
	_require_shipper_role()
	user = frappe.session.user
	avail = frappe.get_all(
		"Return Request",
		filters={"request_type": REQ_RETURN, "return_method": RETURN_SHIP, "status": ST_WAIT_SHIPPER},
		pluck="name",
		order_by="reviewed_on asc, creation asc",
	)
	mine = frappe.get_all(
		"Return Request",
		filters={
			"request_type": REQ_RETURN,
			"return_method": RETURN_SHIP,
			"status": ST_SHIPPER_PICKING,
			"return_shipper": user,
		},
		pluck="name",
		order_by="modified asc",
	)
	return {
		"available": [_return_card(n, include_details=False) for n in avail],
		"mine": [_return_card(n, include_details=True) for n in mine],
	}


@frappe.whitelist()
def shipper_return_action(return_request, action, note=None):
	"""Shipper nhận đi lấy hàng hoàn hoặc xác nhận đã lấy & bàn giao về Kho trung tâm."""
	_require_shipper_role()
	if not frappe.db.exists("Return Request", return_request):
		frappe.throw("Không tìm thấy yêu cầu trả hàng.")
	rr = frappe.get_doc("Return Request", return_request)
	user = frappe.session.user
	is_admin = "System Manager" in frappe.get_roles(user) or user == "Administrator"

	if action == "pickup":
		if rr.status != ST_WAIT_SHIPPER:
			frappe.throw("Yêu cầu này không còn ở trạng thái Chờ shipper lấy hàng hoàn.")
		rr.status = ST_SHIPPER_PICKING
		rr.return_shipper = user
		rr.save(ignore_permissions=True)
		_log_order_event(
			rr.sales_order,
			frappe.db.get_value("Sales Order", rr.sales_order, "omni_status"),
			f"Shipper {frappe.utils.get_fullname(user)} đã nhận đi lấy hàng hoàn ({rr.name}).",
		)
		return rr.as_dict()

	if action == "delivered_to_warehouse":
		if rr.status != ST_SHIPPER_PICKING:
			frappe.throw("Yêu cầu không ở trạng thái Shipper đang lấy hàng hoàn.")
		if not is_admin and rr.return_shipper != user:
			frappe.throw("Bạn không phải shipper đang phụ trách lấy hàng hoàn cho yêu cầu này.", frappe.PermissionError)
		rr.status = ST_WAIT_GOODS
		rr.shipper_picked_on = now_datetime()
		rr.save(ignore_permissions=True)
		_log_order_event(
			rr.sales_order,
			frappe.db.get_value("Sales Order", rr.sales_order, "omni_status"),
			f"Shipper {frappe.utils.get_fullname(user)} đã lấy hàng hoàn ({rr.name}) và bàn giao về Kho trung tâm.",
		)
		return rr.as_dict()

	frappe.throw("Thao tác shipper không hợp lệ.")


@frappe.whitelist()
def upload_return_proof(return_request=None):
	"""Shipper tải ảnh xác nhận đã lấy hàng hoàn đính kèm vào Return Request."""
	_require_shipper_role()
	return_request = return_request or frappe.form_dict.get("return_request")
	if not return_request or not frappe.db.exists("Return Request", return_request):
		frappe.throw("Không tìm thấy yêu cầu trả hàng.")
	rr = frappe.get_doc("Return Request", return_request)
	user = frappe.session.user
	is_admin = "System Manager" in frappe.get_roles(user) or user == "Administrator"
	if not is_admin and (rr.status != ST_SHIPPER_PICKING or rr.return_shipper != user):
		frappe.throw("Bạn chỉ có thể tải ảnh cho yêu cầu lấy hàng hoàn mình đang phụ trách.", frappe.PermissionError)

	uploaded = frappe.request.files.get("file") if getattr(frappe, "request", None) else None
	if not uploaded:
		frappe.throw("Vui lòng chọn ảnh xác nhận lấy hàng hoàn.")
	content_type = (uploaded.mimetype or "").lower()
	if not content_type.startswith("image/") or content_type == "image/svg+xml":
		frappe.throw("Chỉ chấp nhận tệp hình ảnh.")
	content = uploaded.stream.read()
	if not content or len(content) > 10 * 1024 * 1024:
		frappe.throw("Tệp ảnh không hợp lệ hoặc vượt quá 10MB.")

	file_doc = frappe.get_doc(
		{
			"doctype": "File",
			"file_name": uploaded.filename or f"return-proof-{rr.name}.jpg",
			"attached_to_doctype": "Return Request",
			"attached_to_name": rr.name,
			"is_private": 1,
			"content": content,
		}
	)
	file_doc.flags.ignore_permissions = True
	file_doc.insert(ignore_permissions=True)
	return {"name": file_doc.name, "file_url": file_doc.file_url}
