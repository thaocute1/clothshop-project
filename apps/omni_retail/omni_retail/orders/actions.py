"""Side effects for online Sales Order status transitions."""

from contextlib import contextmanager

import frappe
from frappe.utils import cint, date_diff, flt, now_datetime, nowdate

from omni_retail.constants import (
	CANCELLED,
	DELIVERY_HOME,
	DELIVERY_PICKUP,
	DISPATCH_ASSIGNED,
	DISPATCH_WAITING,
	DONE,
	FAILED,
	PAY_COD,
	PAY_TRANSFER,
	PROCESSING,
	READY_PICKUP,
	READY_SHIP,
	RETURNED,
	SHIPPING,
)


@contextmanager
def as_system():
	user = frappe.session.user
	frappe.set_user("Administrator")
	try:
		yield
	finally:
		frappe.set_user(user)


def run_transition_actions(so, target, actor, reason=None):
	updates = {}

	if target == PROCESSING:
		updates["omni_handled_by"] = actor

	elif target in (READY_SHIP, READY_PICKUP):
		if so.omni_payment_method == PAY_TRANSFER and not cint(so.omni_payment_confirmed):
			frappe.throw("Đơn chuyển khoản: cần xác nhận đã nhận tiền trước khi báo sẵn sàng.")
		_check_stock(so)
		updates["omni_ready_at"] = now_datetime()
		if target == READY_SHIP:
			updates["omni_shipper"] = None
			if so.get("omni_assigned_store"):
				updates["omni_shipper_dispatch_status"] = DISPATCH_WAITING

	elif target == SHIPPING:
		with as_system():
			delivery_note = _make_delivery_note(so)
		updates["omni_delivery_note"] = delivery_note.name
		updates["omni_shipper"] = actor
		updates["omni_shipper_dispatch_status"] = DISPATCH_ASSIGNED
		updates["omni_delivery_attempts"] = cint(so.omni_delivery_attempts) + 1

	elif target == FAILED:
		if not (reason or "").strip():
			frappe.throw("Vui lòng nhập lý do giao thất bại.")
		# Carrier failure/return status is not proof that the parcel has physically
		# reached a warehouse. Keep the submitted Delivery Note open until warehouse
		# staff confirm hand-back; this also lets staff retry delivery using it.
		updates["omni_delivery_failures"] = cint(so.omni_delivery_failures) + 1

	elif target == DONE:
		with as_system():
			delivery_note = _make_delivery_note(so)
			sales_invoice = _make_sales_invoice(so)
			_collect_payment_or_record_cod(so, sales_invoice)
		updates.update(
			{
				"omni_delivery_note": delivery_note.name,
				"omni_sales_invoice": sales_invoice.name,
				"omni_delivered_at": now_datetime(),
				"omni_payment_confirmed": 1,
			}
		)

	elif target == RETURNED:
		_check_return_window(so)
		with as_system():
			# Hàng xuất qua phiếu giao nên nhập kho lại bằng phiếu trả của phiếu giao;
			# hóa đơn trả chỉ ghi giảm doanh thu/công nợ.
			return_items = getattr(frappe.flags, "omni_return_items", None)
			if _open_delivery_note_names(so.name) or return_items:
				_return_delivery(so, return_items_map=return_items)
			return_invoice = _make_sales_invoice_return(so, return_items_map=return_items)
			_cancel_open_cod_remittance(so)
			_close_sales_order(so)
		updates["omni_refund_required"] = 1
		updates["omni_return_sales_invoice"] = return_invoice.name

	elif target == CANCELLED:
		with as_system():
			_cancel_sales_order(so)
		if cint(so.omni_payment_confirmed) and so.omni_payment_method == PAY_TRANSFER:
			updates["omni_refund_required"] = 1

	return updates


def _check_stock(so):
	for row in so.items:
		if not frappe.get_cached_value("Item", row.item_code, "is_stock_item"):
			continue
		pending = flt(row.stock_qty) - flt(row.delivered_qty) * flt(row.conversion_factor or 1)
		actual = flt(
			frappe.db.get_value(
				"Bin", {"item_code": row.item_code, "warehouse": row.warehouse}, "actual_qty"
			)
		)
		if pending > actual:
			frappe.throw(
				f"Không đủ tồn {row.item_code} tại {row.warehouse}: cần {pending:g}, còn {actual:g}. "
				"Hãy chuyển hàng về kho này trước."
			)


def _make_delivery_note(so):
	existing_name = so.get("omni_delivery_note")
	if existing_name and frappe.db.exists("Delivery Note", existing_name):
		existing = frappe.get_doc("Delivery Note", existing_name)
		if existing.docstatus == 1 and not cint(existing.is_return):
			return existing

	open_notes = _open_delivery_note_names(so.name)
	if open_notes:
		return frappe.get_doc("Delivery Note", open_notes[-1])

	from erpnext.selling.doctype.sales_order.sales_order import make_delivery_note

	delivery_note = make_delivery_note(so.name)
	if not delivery_note.get("items"):
		frappe.throw("Không còn mặt hàng nào cần giao cho đơn này.")
	delivery_note.flags.ignore_permissions = True
	delivery_note.insert()
	delivery_note.submit()
	return delivery_note


def _delivery_note_names(sales_order, is_return=0):
	item_parents = frappe.get_all(
		"Delivery Note Item",
		filters={"against_sales_order": sales_order, "parenttype": "Delivery Note"},
		pluck="parent",
	)
	if not item_parents:
		return []
	return frappe.get_all(
		"Delivery Note",
		filters={
			"name": ["in", item_parents],
			"docstatus": 1,
			"is_return": cint(is_return),
		},
		pluck="name",
		order_by="creation asc",
	)


def _open_delivery_note_names(sales_order):
	delivery_notes = _delivery_note_names(sales_order)
	if not delivery_notes:
		return []
	return_names = frappe.get_all(
		"Delivery Note",
		filters={
			"docstatus": 1,
			"is_return": 1,
			"return_against": ["in", delivery_notes],
		},
		pluck="return_against",
	)
	return [name for name in delivery_notes if name not in set(return_names)]


def _resolve_batch_for_return_row(row, source_doc=None):
	"""Tìm số lô (batch_no) đã xuất từ phiếu giao gốc để nhập lại khi trả hàng một phần."""
	if row.get("batch_no"):
		return row.batch_no
	bundle_name = row.get("serial_and_batch_bundle")
	if not bundle_name and source_doc:
		src_row = next(
			(
				s
				for s in (source_doc.get("items") or [])
				if (row.get("dn_detail") and s.name == row.dn_detail) or s.item_code == row.item_code
			),
			None,
		)
		if src_row:
			if src_row.get("batch_no"):
				return src_row.batch_no
			bundle_name = src_row.get("serial_and_batch_bundle")
	if bundle_name:
		batch = frappe.db.get_value(
			"Serial and Batch Entry",
			{"parent": bundle_name},
			"batch_no",
			order_by="idx asc",
		)
		if batch:
			return batch
	return frappe.db.get_value("Batch", {"item": row.item_code}, "name", order_by="creation desc")


def _apply_partial_items_to_return_doc(return_doc, return_items_map, source_doc=None, target_warehouse=None):
	"""Áp dụng danh sách SKU & số lượng trả một phần lên Delivery Note (is_return=1) hoặc Credit Note."""
	remaining = {k: flt(v) for k, v in (return_items_map or {}).items() if flt(v) > 0}
	is_dn = return_doc.doctype == "Delivery Note"
	kept_rows = []
	for row in return_doc.get("items") or []:
		code = row.item_code
		want = remaining.get(code, 0.0)
		if return_items_map and want <= 0:
			continue

		orig_qty = abs(flt(row.qty))
		take_qty = min(orig_qty, want) if return_items_map else orig_qty
		if take_qty <= 0:
			continue
		if return_items_map:
			remaining[code] = max(0.0, want - take_qty)

		cf = flt(row.conversion_factor or 1)
		qty_changed = abs(take_qty - orig_qty) > 1e-6
		row.qty = -abs(take_qty)
		row.stock_qty = -abs(take_qty) * cf

		if target_warehouse:
			row.warehouse = target_warehouse

		if is_dn and (qty_changed or target_warehouse):
			batch_no = None
			if cint(frappe.get_cached_value("Item", code, "has_batch_no")):
				batch_no = _resolve_batch_for_return_row(row, source_doc=source_doc)
			row.serial_and_batch_bundle = None
			if batch_no:
				row.use_serial_batch_fields = 1
				row.batch_no = batch_no
		elif not is_dn:
			row.serial_and_batch_bundle = None

		kept_rows.append(row)

	if not kept_rows:
		frappe.throw("Không còn số lượng hợp lệ để tạo chứng từ hoàn trả.")

	return_doc.set("items", kept_rows)
	if target_warehouse and return_doc.meta.has_field("set_warehouse"):
		return_doc.set_warehouse = target_warehouse
	return_doc.run_method("calculate_taxes_and_totals")


def _return_delivery(so, return_items_map=None, note=None, source_dn_name=None):
	if return_items_map is None:
		return_items_map = getattr(frappe.flags, "omni_return_items", None)

	if source_dn_name:
		if source_dn_name not in _delivery_note_names(so.name, is_return=0):
			frappe.throw("Phiếu giao hàng không thuộc đơn này hoặc không hợp lệ.")
	elif return_items_map:
		all_dns = _delivery_note_names(so.name, is_return=0)
		if not all_dns:
			frappe.throw("Không tìm thấy phiếu giao hàng gốc để nhập lại kho.")
		source_dn_name = all_dns[-1]
	else:
		open_notes = _open_delivery_note_names(so.name)
		if not open_notes:
			frappe.throw("Không tìm thấy phiếu giao hàng chưa được trả để nhập lại kho.")
		source_dn_name = open_notes[-1]

	from erpnext.stock.doctype.delivery_note.delivery_note import make_sales_return

	source_dn_doc = frappe.get_doc("Delivery Note", source_dn_name)
	return_note = make_sales_return(source_dn_name)
	# Hỗ trợ BORIS: nếu khách trả hàng tại chi nhánh, nhập lại tồn kho vào đúng kho chi nhánh đó
	target_warehouse = getattr(frappe.flags, "omni_return_warehouse", None)
	if return_items_map or target_warehouse:
		_apply_partial_items_to_return_doc(
			return_note, return_items_map, source_doc=source_dn_doc, target_warehouse=target_warehouse
		)
	return_note.flags.ignore_permissions = True
	if note:
		return_note.remarks = note
	return_note.insert()
	return_note.submit()
	return return_note


def _make_sales_invoice(so):
	existing_name = so.get("omni_sales_invoice")
	if existing_name and frappe.db.exists("Sales Invoice", existing_name):
		existing = frappe.get_doc("Sales Invoice", existing_name)
		if existing.docstatus == 1 and not cint(existing.is_return):
			return existing

	invoice_items = frappe.get_all(
		"Sales Invoice Item",
		filters={"sales_order": so.name, "parenttype": "Sales Invoice"},
		pluck="parent",
	)
	if invoice_items:
		existing_names = frappe.get_all(
			"Sales Invoice",
			filters={"name": ["in", invoice_items], "docstatus": 1, "is_return": 0},
			pluck="name",
			order_by="creation asc",
		)
		if existing_names:
			return frappe.get_doc("Sales Invoice", existing_names[-1])

	from erpnext.selling.doctype.sales_order.sales_order import make_sales_invoice

	sales_invoice = make_sales_invoice(so.name, ignore_permissions=True)
	sales_invoice.allocate_advances_automatically = 1
	sales_invoice.flags.ignore_permissions = True
	sales_invoice.insert()
	sales_invoice.submit()
	return sales_invoice


def _collect_payment_or_record_cod(so, sales_invoice):
	outstanding = flt(
		frappe.db.get_value("Sales Invoice", sales_invoice.name, "outstanding_amount")
	)
	if so.omni_payment_method == PAY_TRANSFER:
		if not cint(so.omni_payment_confirmed):
			frappe.throw("Chưa xác nhận đã nhận chuyển khoản cho đơn này.")
		if outstanding > 0:
			_create_payment_entry(
				"Sales Invoice",
				sales_invoice.name,
				so.company,
				_settings().transfer_mode_of_payment,
				so.get("omni_payment_reference") or so.name,
			)
		return None

	if so.omni_payment_method != PAY_COD:
		frappe.throw(f"Hình thức thanh toán «{so.omni_payment_method}» chưa được hỗ trợ.")

	if so.omni_delivery_method == DELIVERY_HOME:
		if not so.get("omni_shipper"):
			frappe.throw("Không thể ghi nhận COD: đơn giao tại nhà chưa được phân công shipper.")
		return None
	elif so.omni_delivery_method == DELIVERY_PICKUP:
		if outstanding > 0:
			_create_payment_entry(
				"Sales Invoice",
				sales_invoice.name,
				so.company,
				_settings().cod_mode_of_payment,
				so.name,
			)
		return None
	else:
		frappe.throw("Không xác định được hình thức giao hàng cho khoản COD.")


def _create_payment_entry(reference_doctype, reference_name, company, mode_of_payment, reference):
	from erpnext.accounts.doctype.payment_entry.payment_entry import get_payment_entry
	from erpnext.accounts.doctype.sales_invoice.sales_invoice import get_bank_cash_account

	payment_entry = get_payment_entry(reference_doctype, reference_name)
	if mode_of_payment:
		payment_entry.mode_of_payment = mode_of_payment
		account = (get_bank_cash_account(mode_of_payment, company) or {}).get("account")
		if account:
			payment_entry.paid_to = account
	payment_entry.reference_no = reference
	payment_entry.reference_date = nowdate()
	payment_entry.flags.ignore_permissions = True
	payment_entry.insert()
	payment_entry.submit()
	return payment_entry


def _check_return_window(so):
	delivered_at = so.get("omni_delivered_at")
	if not delivered_at:
		frappe.throw("Đơn chưa có thời điểm giao hàng để kiểm tra hạn trả.")

	days = cint(_settings().return_window_days) or 7
	if date_diff(nowdate(), delivered_at) > days:
		frappe.throw(f"Đã quá thời hạn trả hàng ({days} ngày).")
	if not so.get("omni_sales_invoice"):
		frappe.throw("Đơn chưa liên kết hóa đơn bán hàng để tạo hóa đơn trả.")


def _make_sales_invoice_return(so, return_items_map=None):
	if return_items_map is None:
		return_items_map = getattr(frappe.flags, "omni_return_items", None)
	invoice_name = so.omni_sales_invoice
	if not return_items_map:
		existing_returns = frappe.get_all(
			"Sales Invoice",
			filters={"return_against": invoice_name, "docstatus": 1},
			pluck="name",
			limit=1,
		)
		if existing_returns:
			frappe.throw(f"Hóa đơn {invoice_name} đã có chứng từ trả hàng {existing_returns[0]}.")

	from erpnext.accounts.doctype.sales_invoice.sales_invoice import make_sales_return

	return_invoice = make_sales_return(invoice_name)
	return_invoice.is_return = 1
	return_invoice.update_stock = 0
	for row in return_invoice.items:
		row.qty = -abs(flt(row.qty))
	if return_items_map:
		_apply_partial_items_to_return_doc(return_invoice, return_items_map)
	return_invoice.flags.ignore_permissions = True
	return_invoice.insert()
	return_invoice.submit()
	return return_invoice


def create_partial_return_documents(so, return_items_map, target_warehouse=None):
	"""Tạo cặp chứng từ trả hàng một phần: Delivery Note (is_return=1) + Credit Note (Sales Invoice is_return=1)."""
	_check_return_window(so)
	prev_wh = getattr(frappe.flags, "omni_return_warehouse", None)
	prev_items = getattr(frappe.flags, "omni_return_items", None)
	frappe.flags.omni_return_warehouse = target_warehouse
	frappe.flags.omni_return_items = return_items_map
	try:
		with as_system():
			return_dn = _return_delivery(so, return_items_map=return_items_map)
			return_invoice = _make_sales_invoice_return(so, return_items_map=return_items_map)
		frappe.db.set_value(
			"Sales Order",
			so.name,
			{
				"omni_return_sales_invoice": return_invoice.name,
				"omni_refund_required": 1,
			},
			update_modified=False,
		)
		return return_dn, return_invoice
	finally:
		frappe.flags.omni_return_warehouse = prev_wh
		frappe.flags.omni_return_items = prev_items


def _close_sales_order(so):
	if so.docstatus == 1:
		frappe.get_doc("Sales Order", so.name).update_status("Closed")


def _cancel_open_cod_remittance(so):
	remittance_name = so.get("omni_cod_remittance")
	if not remittance_name or not frappe.db.exists("COD Remittance", remittance_name):
		return

	remittance = frappe.get_doc("COD Remittance", remittance_name)
	if remittance.docstatus != 0:
		return

	for row in list(remittance.items):
		if row.sales_order == so.name:
			remittance.remove(row)
	so.omni_cod_remittance = None
	if not remittance.items:
		remittance.delete(ignore_permissions=True)
	else:
		remittance.expected_amount = sum(flt(row.cod_amount) for row in remittance.items)
		remittance.actual_amount = remittance.expected_amount
		remittance.difference_amount = 0
		remittance.notes = None
		remittance.save(ignore_permissions=True)
	frappe.db.set_value("Sales Order", so.name, "omni_cod_remittance", None, update_modified=False)


def _cancel_sales_order(so):
	if _delivery_note_names(so.name) or _delivery_note_names(so.name, is_return=1):
		_close_sales_order(so)
		return

	sales_order = frappe.get_doc("Sales Order", so.name)
	sales_order.flags.ignore_permissions = True
	sales_order.cancel()


def _settings():
	return frappe.get_cached_doc("Omni Retail Settings")
