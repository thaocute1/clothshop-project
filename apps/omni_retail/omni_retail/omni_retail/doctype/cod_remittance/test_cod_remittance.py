from unittest.mock import MagicMock, patch

import frappe
from frappe.tests.utils import FrappeTestCase

from omni_retail.omni_retail.doctype.cod_remittance.cod_remittance import (
	CODRemittance,
	_create_cash_payment_entry,
	create_daily_remittance,
)
from omni_retail.omni_retail.report.cod_remittance_by_shipper.cod_remittance_by_shipper import (
	execute as execute_cod_report,
)


class TestCODRemittance(FrappeTestCase):
	def test_validate_calculates_expected_and_difference(self):
		doc = self._new_remittance(actual_amount=90, notes="Thiếu 10.000 đ")
		self._mock_order_lookups()

		with patch("frappe.get_all", return_value=[]):
			doc.validate()

		self.assertEqual(doc.expected_amount, 100)
		self.assertEqual(doc.difference_amount, -10)
		self.assertEqual(doc.items[0].sales_invoice, "ACC-SINV-TEST")
		self.assertEqual(doc.items[0].customer, "ACC-CUST-TEST")

	def test_validate_requires_notes_for_difference(self):
		doc = self._new_remittance(actual_amount=90)
		self._mock_order_lookups()

		with patch("frappe.get_all", return_value=[]):
			with self.assertRaises(frappe.ValidationError):
				doc.validate()

	def test_validate_rejects_duplicate_order_rows(self):
		doc = self._new_remittance(actual_amount=200)
		doc.append("items", {"sales_order": "ACC-SO-TEST"})

		with self.assertRaises(frappe.ValidationError):
			doc.validate()

	def test_create_daily_remittance_builds_draft_for_logged_in_shipper(self):
		order = frappe._dict(name="ACC-SO-TEST", grand_total=100)
		remittance = MagicMock()
		remittance.name = "COD-2026-00001"
		remittance.items = []

		def append_item(_fieldname, values):
			remittance.items.append(frappe._dict(values))

		def make_remittance(values):
			remittance.items = [frappe._dict(item) for item in values.get("items", [])]
			return remittance

		remittance.append.side_effect = append_item
		with (
			patch.object(frappe, "session", frappe._dict(user="shipper@example.test")),
			patch("frappe.get_roles", return_value=["Shipper"]),
			patch("frappe.get_all", side_effect=[[order], []]) as get_all,
			patch("frappe.get_doc", side_effect=make_remittance),
			patch(
				"omni_retail.omni_retail.doctype.cod_remittance.cod_remittance.nowdate",
				return_value="2026-12-03",
			),
			patch("frappe.db.set_value") as set_value,
		):
			result = create_daily_remittance()

		self.assertEqual(result, remittance.name)
		remittance.insert.assert_called_once_with(ignore_permissions=True)
		self.assertEqual(remittance.items[0].sales_order, order.name)
		get_all.assert_any_call(
			"Sales Order",
			filters={
				"docstatus": 1,
				"omni_is_online": 1,
				"omni_status": "Thành công",
				"omni_payment_method": "Thanh toán khi nhận hàng (COD)",
				"omni_cod_remitted": 0,
				"omni_shipper": "shipper@example.test",
			},
			fields=["name", "grand_total"],
			order_by="modified asc",
		)
		set_value.assert_called_once_with(
			"Sales Order",
			order.name,
			"omni_cod_remittance",
			remittance.name,
			update_modified=False,
		)

	def test_submit_creates_payment_entry_and_marks_order_remitted(self):
		doc = self._new_remittance(actual_amount=100)
		doc.name = "COD-2026-00001"
		doc.company = "ACC-COMPANY-TEST"
		doc.posting_date = "2026-12-03"
		doc.items[0].sales_invoice = "ACC-SINV-TEST"
		doc.items[0].cod_amount = 100
		doc.items[0].name = "COD-ITEM-TEST"
		payment_entry = frappe._dict(name="ACC-PAY-TEST")

		with (
			patch(
				"omni_retail.omni_retail.doctype.cod_remittance.cod_remittance._create_cash_payment_entry",
				return_value=payment_entry,
			) as create_payment,
			patch("frappe.db.set_value") as set_value,
		):
			doc.on_submit()

		create_payment.assert_called_once_with(
			"ACC-SINV-TEST",
			100,
			doc.company,
			doc.name,
			doc.posting_date,
		)
		self.assertEqual(set_value.call_count, 2)
		self.assertEqual(doc.items[0].payment_entry, payment_entry.name)

	def test_cash_payment_entry_is_inserted_and_submitted(self):
		payment_entry = MagicMock()
		payment_entry.references = [
			frappe._dict(
				reference_doctype="Sales Invoice",
				reference_name="ACC-SINV-TEST",
				allocated_amount=0,
			)
		]
		payment_entry.flags = frappe._dict()
		payment_entry.name = "ACC-PAY-TEST"

		with (
			patch(
				"erpnext.accounts.doctype.payment_entry.payment_entry.get_payment_entry",
				return_value=payment_entry,
			) as get_payment_entry,
			patch(
				"erpnext.accounts.doctype.sales_invoice.sales_invoice.get_bank_cash_account",
				return_value={"account": "Cash - AC"},
			),
		):
			result = _create_cash_payment_entry(
				"ACC-SINV-TEST",
				100,
				"ACC-COMPANY-TEST",
				"COD-2026-00001",
				"2026-12-03",
			)

		get_payment_entry.assert_called_once_with(
			"Sales Invoice", "ACC-SINV-TEST", bank_amount=100
		)
		self.assertEqual(payment_entry.payment_type, "Receive")
		self.assertEqual(payment_entry.mode_of_payment, "Cash")
		self.assertEqual(payment_entry.paid_to, "Cash - AC")
		self.assertEqual(payment_entry.references[0].allocated_amount, 100)
		payment_entry.insert.assert_called_once()
		payment_entry.submit.assert_called_once()
		self.assertIs(result, payment_entry)

	def test_doctype_metadata_and_remitted_flag_exist(self):
		remittance_meta = frappe.get_meta("COD Remittance")
		item_meta = frappe.get_meta("COD Remittance Item")
		sales_order_meta = frappe.get_meta("Sales Order")

		self.assertTrue(remittance_meta.is_submittable)
		self.assertEqual(remittance_meta.autoname, "format:COD-{YYYY}-{#####}")
		self.assertTrue(item_meta.istable)
		self.assertTrue(sales_order_meta.has_field("omni_cod_remitted"))

	def test_cod_report_combines_collected_held_remitted_and_difference(self):
		collected = [
			frappe._dict(
				shipper="shipper@example.test",
				currency="VND",
				total_collected=300,
				held_amount=100,
			)
		]
		remitted = [
			frappe._dict(
				shipper="shipper@example.test",
				currency="VND",
				total_remitted=190,
				total_difference=-10,
			)
		]
		with patch.object(frappe.db, "sql", side_effect=[collected, remitted]):
			columns, rows = execute_cod_report({"shipper": "shipper@example.test"})

		self.assertEqual(len(columns), 6)
		self.assertEqual(rows[0]["total_collected"], 300)
		self.assertEqual(rows[0]["held_amount"], 100)
		self.assertEqual(rows[0]["total_remitted"], 190)
		self.assertEqual(rows[0]["total_difference"], -10)

	def _new_remittance(self, actual_amount, notes=None):
		doc = frappe.new_doc("COD Remittance")
		doc.shipper = "shipper@example.test"
		doc.actual_amount = actual_amount
		doc.notes = notes
		doc.append("items", {"sales_order": "ACC-SO-TEST"})
		return doc

	def _mock_order_lookups(self):
		order = frappe._dict(
			docstatus=1,
			omni_is_online=1,
			omni_status="Thành công",
			omni_payment_method="Thanh toán khi nhận hàng (COD)",
			omni_shipper="shipper@example.test",
			omni_sales_invoice="ACC-SINV-TEST",
			omni_cod_remitted=0,
			customer="ACC-CUST-TEST",
			company="ACC-COMPANY-TEST",
			currency="VND",
			grand_total=100,
		)
		invoice = frappe._dict(docstatus=1, customer="ACC-CUST-TEST")

		def get_value(doctype, *_args, **_kwargs):
			if doctype == "Sales Order":
				return order
			if doctype == "Sales Invoice":
				return invoice
			self.fail(f"Unexpected lookup: {doctype}")

		order_lookup = patch("frappe.db.get_value", side_effect=get_value)
		order_lookup.start()
		self.addCleanup(order_lookup.stop)
