import frappe
from frappe.model.document import Document
from frappe.utils import cint, flt, nowdate

from omni_retail.constants import DONE, PAY_COD, ROLE_SHIPPER


class CODRemittance(Document):
	def validate(self):
		self._validate_shipper()
		self._validate_items()
		self._calculate_totals()

	def on_submit(self):
		for row in self.items:
			payment_entry = _create_cash_payment_entry(
				row.sales_invoice,
				row.cod_amount,
				self.company,
				self.name,
				self.posting_date,
			)
			row.payment_entry = payment_entry.name
			frappe.db.set_value(
				"COD Remittance Item", row.name, "payment_entry", payment_entry.name, update_modified=False
			)
			frappe.db.set_value(
				"Sales Order",
				row.sales_order,
				{"omni_cod_remitted": 1, "omni_cod_remittance": self.name},
				update_modified=False,
			)

	def on_cancel(self):
		prev_user = getattr(frappe.session, "user", None)
		if prev_user and prev_user != "Administrator":
			frappe.set_user("Administrator")
		try:
			for row in self.items:
				payment_entry_name = row.get("payment_entry")
				if payment_entry_name:
					payment_entry = frappe.get_doc("Payment Entry", payment_entry_name)
					if payment_entry.docstatus == 1:
						payment_entry.flags.ignore_permissions = True
						payment_entry.cancel()
				_clear_sales_order_remittance(row.sales_order, self.name)
		finally:
			if prev_user and prev_user != "Administrator":
				frappe.set_user(prev_user)

	def on_trash(self):
		if self.docstatus == 0:
			for row in self.items:
				_clear_sales_order_remittance(row.sales_order, self.name)

	def _validate_shipper(self):
		if not self.shipper:
			frappe.throw("Vui lòng chọn shipper.")

	def _validate_items(self):
		if not self.items:
			frappe.throw("Phiếu đối soát phải có ít nhất một đơn COD.")

		seen_sales_orders = set()
		company = None
		currency = None

		for row in self.items:
			if row.sales_order in seen_sales_orders:
				frappe.throw(f"Đơn hàng {row.sales_order} bị trùng trong phiếu đối soát.")
			seen_sales_orders.add(row.sales_order)

			order = frappe.db.get_value(
				"Sales Order",
				row.sales_order,
				[
					"docstatus",
					"omni_is_online",
					"omni_status",
					"omni_payment_method",
					"omni_shipper",
					"omni_sales_invoice",
					"omni_cod_remitted",
					"customer",
					"company",
					"currency",
					"grand_total",
				],
				as_dict=True,
			)
			if not order or order.docstatus != 1:
				frappe.throw(f"Đơn hàng {row.sales_order} không tồn tại hoặc chưa được xác nhận.")
			if (
				not cint(order.omni_is_online)
				or order.omni_status != DONE
				or order.omni_payment_method != PAY_COD
			):
				frappe.throw(f"Đơn hàng {row.sales_order} không phải đơn COD online đã giao thành công.")
			if order.omni_shipper != self.shipper:
				frappe.throw(f"Đơn hàng {row.sales_order} không thuộc shipper {self.shipper}.")
			if cint(order.omni_cod_remitted):
				frappe.throw(f"Đơn hàng {row.sales_order} đã được nộp COD.")
			if flt(order.grand_total) <= 0:
				frappe.throw(f"Đơn hàng {row.sales_order} không có số tiền COD hợp lệ.")
			if not order.omni_sales_invoice:
				frappe.throw(f"Đơn hàng {row.sales_order} chưa liên kết hóa đơn bán hàng.")

			invoice = frappe.db.get_value(
				"Sales Invoice",
				order.omni_sales_invoice,
				["docstatus", "customer"],
				as_dict=True,
			)
			if not invoice or invoice.docstatus != 1 or invoice.customer != order.customer:
				frappe.throw(f"Hóa đơn COD của đơn {row.sales_order} không hợp lệ hoặc chưa submit.")

			self._validate_not_in_another_remittance(row.sales_order)
			row.sales_invoice = order.omni_sales_invoice
			row.customer = order.customer
			row.cod_amount = flt(order.grand_total)

			if company and company != order.company:
				frappe.throw("Một phiếu đối soát không thể chứa đơn thuộc nhiều công ty.")
			if currency and currency != order.currency:
				frappe.throw("Một phiếu đối soát không thể chứa nhiều loại tiền tệ.")
			company = order.company
			currency = order.currency

		self.company = company
		self.currency = currency

	def _validate_not_in_another_remittance(self, sales_order):
		rows = frappe.get_all(
			"COD Remittance Item",
			filters={
				"sales_order": sales_order,
				"parenttype": "COD Remittance",
				"parentfield": "items",
			},
			fields=["parent"],
		)
		for row in rows:
			if row.parent == self.name:
				continue
			docstatus = frappe.db.get_value("COD Remittance", row.parent, "docstatus")
			if cint(docstatus) in (0, 1):
				frappe.throw(
					f"Đơn hàng {sales_order} đã nằm trong phiếu COD {row.parent} (Draft/Submitted)."
				)

	def _calculate_totals(self):
		self.expected_amount = sum(flt(row.cod_amount) for row in self.items)
		self.actual_amount = flt(self.actual_amount)
		if self.actual_amount < 0:
			frappe.throw("Số thực nộp không được âm.")
		self.difference_amount = self.actual_amount - self.expected_amount
		if abs(self.difference_amount) > 0.000001 and not (self.notes or "").strip():
			frappe.throw("Vui lòng ghi chú khi số thực nộp chênh lệch với tổng phải nộp.")


def _create_cash_payment_entry(sales_invoice, amount, company, remittance_name, posting_date):
	from erpnext.accounts.doctype.payment_entry.payment_entry import get_payment_entry
	from erpnext.accounts.doctype.sales_invoice.sales_invoice import get_bank_cash_account

	prev_user = getattr(frappe.session, "user", None)
	if prev_user and prev_user != "Administrator":
		frappe.set_user("Administrator")
	try:
		payment_entry = get_payment_entry("Sales Invoice", sales_invoice, bank_amount=flt(amount))
		if not payment_entry.references:
			frappe.throw(f"Không thể tạo phiếu thu cho hóa đơn {sales_invoice}: hóa đơn không còn dư nợ.")

		payment_entry.payment_type = "Receive"
		payment_entry.mode_of_payment = "Cash"
		payment_entry.paid_amount = flt(amount)
		payment_entry.received_amount = flt(amount)
		payment_entry.reference_no = remittance_name
		payment_entry.reference_date = posting_date or nowdate()

		matching_reference = next(
			(
				reference
				for reference in payment_entry.references
				if reference.reference_doctype == "Sales Invoice" and reference.reference_name == sales_invoice
			),
			None,
		)
		if not matching_reference:
			frappe.throw(f"Phiếu thu không tham chiếu đúng hóa đơn {sales_invoice}.")
		matching_reference.allocated_amount = flt(amount)

		account = (get_bank_cash_account("Cash", company) or {}).get("account")
		if not account:
			frappe.throw(
				f"Chưa cấu hình tài khoản tiền mặt cho Mode of Payment 'Cash' ở công ty {company}."
			)
		payment_entry.paid_to = account
		payment_entry.flags.ignore_permissions = True
		payment_entry.insert()
		payment_entry.submit()
		return payment_entry
	finally:
		if prev_user and prev_user != "Administrator":
			frappe.set_user(prev_user)


def _clear_sales_order_remittance(sales_order, remittance_name):
	current_remittance = frappe.db.get_value("Sales Order", sales_order, "omni_cod_remittance")
	if current_remittance == remittance_name:
		frappe.db.set_value(
			"Sales Order",
			sales_order,
			{"omni_cod_remittance": None, "omni_cod_remitted": 0},
			update_modified=False,
		)


def _require_shipper():
	if frappe.session.user == "Guest":
		frappe.throw("Vui lòng đăng nhập bằng tài khoản shipper.", frappe.PermissionError)
	roles = frappe.get_roles()
	if ROLE_SHIPPER not in roles and "System Manager" not in roles:
		frappe.throw("Chỉ dành cho shipper.", frappe.PermissionError)


@frappe.whitelist()
def create_daily_remittance():
	_require_shipper()
	user = frappe.session.user
	orders = frappe.get_all(
		"Sales Order",
		filters={
			"docstatus": 1,
			"omni_is_online": 1,
			"omni_status": DONE,
			"omni_payment_method": PAY_COD,
			"omni_cod_remitted": 0,
			"omni_shipper": user,
		},
		fields=["name", "grand_total"],
		order_by="modified asc",
	)

	drafts = frappe.get_all(
		"COD Remittance",
		filters={"shipper": user, "docstatus": 0},
		fields=["name"],
		order_by="modified desc",
		limit=1,
	)
	remittance = frappe.get_doc("COD Remittance", drafts[0].name) if drafts else None
	existing_orders = {row.sales_order for row in remittance.items} if remittance else set()
	new_orders = [order for order in orders if order.name not in existing_orders]

	if not new_orders and not remittance:
		frappe.throw("Không có đơn COD thành công nào đang chờ nộp.")

	if remittance:
		for order in new_orders:
			remittance.append("items", {"sales_order": order.name})
		if new_orders:
			remittance.actual_amount = flt(remittance.actual_amount) + sum(
				flt(order.grand_total) for order in new_orders
			)
			remittance.save(ignore_permissions=True)
	else:
		remittance = frappe.get_doc(
			{
				"doctype": "COD Remittance",
				"shipper": user,
				"posting_date": nowdate(),
				"actual_amount": sum(flt(order.grand_total) for order in new_orders),
				"items": [{"sales_order": order.name} for order in new_orders],
			}
		)
		remittance.insert(ignore_permissions=True)

	for row in remittance.items:
		frappe.db.set_value(
			"Sales Order", row.sales_order, "omni_cod_remittance", remittance.name, update_modified=False
		)
	return remittance.name
