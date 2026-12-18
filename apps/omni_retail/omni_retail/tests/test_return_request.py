"""Unit test cho điều kiện hủy đơn & trả hàng (BORIS / Online)."""

import unittest
from datetime import date

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, flt, nowdate

from omni_retail.constants import (
	CANCELLED,
	DELIVERY_HOME,
	DONE,
	PAY_TRANSFER,
	PENDING,
	PROCESSING,
	READY_SHIP,
	SHIPPING,
)
from omni_retail.omni_retail.doctype.return_request.return_request import (
	validate_cancel_eligibility,
	validate_partial_return_items,
	validate_return_eligibility,
)
from omni_retail.orders import service
from omni_retail.pos_hub import process_pos_boris_return


class TestReturnAndCancelEligibility(unittest.TestCase):
	def test_return_allowed_within_window_for_done_order(self):
		ok, msg = validate_return_eligibility(DONE, date(2026, 12, 5), 7, today=date(2026, 12, 11))
		self.assertTrue(ok)
		self.assertEqual(msg, "")

	def test_return_blocked_after_window(self):
		ok, msg = validate_return_eligibility(DONE, date(2026, 12, 1), 7, today=date(2026, 12, 11))
		self.assertFalse(ok)
		self.assertIn("7 ngày", msg)

	def test_return_blocked_when_not_done(self):
		ok, _ = validate_return_eligibility(SHIPPING, date(2026, 12, 10), 7, today=date(2026, 12, 11))
		self.assertFalse(ok)

	def test_cancel_request_allowed_for_pending_and_processing_only(self):
		self.assertTrue(validate_cancel_eligibility(PENDING)[0])
		self.assertTrue(validate_cancel_eligibility(PROCESSING)[0])
		self.assertFalse(validate_cancel_eligibility(SHIPPING)[0])
		self.assertFalse(validate_cancel_eligibility(DONE)[0])
		self.assertFalse(validate_cancel_eligibility(CANCELLED)[0])

	def test_validate_partial_return_items(self):
		purchased = {"SKU-A": 2, "SKU-B": 1}
		already = {"SKU-A": 1, "SKU-B": 0}
		self.assertTrue(validate_partial_return_items([{"item_code": "SKU-A", "return_qty": 1}], purchased, already)[0])
		self.assertFalse(validate_partial_return_items([{"item_code": "SKU-A", "return_qty": 0}], purchased, already)[0])
		self.assertFalse(validate_partial_return_items([{"item_code": "SKU-A", "return_qty": 2}], purchased, already)[0])
		self.assertFalse(validate_partial_return_items([{"item_code": "SKU-X", "return_qty": 1}], purchased, already)[0])


class TestPartialBorisReturnIntegration(FrappeTestCase):
	def setUp(self):
		self.prev_user = frappe.session.user

	def tearDown(self):
		frappe.set_user(self.prev_user)

	def test_boris_partial_return_buy_2_return_1_creates_partial_docs_and_blocks_excess(self):
		central = frappe.db.get_single_value("Omni Retail Settings", "central_warehouse")
		store = frappe.db.get_value("Retail Store", {"is_active": 1}, ["name", "warehouse"], as_dict=True)
		company = frappe.db.get_value("Warehouse", central, "company")
		customer = frappe.db.get_value("Customer", {"disabled": 0}, "name")

		frappe.set_user("Administrator")
		item_code = "BORIS-TEST-" + frappe.generate_hash(length=8)
		frappe.get_doc({
			"doctype": "Item", "item_code": item_code, "item_name": item_code, "stock_uom": "Nos",
			"item_group": frappe.db.get_value("Item Group", {"is_group": 0}, "name"),
			"is_stock_item": 1, "is_purchase_item": 1, "is_sales_item": 1,
			"has_batch_no": 1, "create_new_batch": 1, "batch_number_series": "BORIS-TEST-.#####",
		}).insert()
		from omni_retail.warehouse_hub import confirm_warehouse_receipt

		confirm_warehouse_receipt(
			supplier=frappe.db.get_value("Supplier", {"disabled": 0}, "name"),
			items=[{"item_code": item_code, "qty": 6, "rate": 100000}],
		)
		so = frappe.get_doc(
			{
				"doctype": "Sales Order",
				"customer": customer,
				"company": company,
				"transaction_date": nowdate(),
				"delivery_date": add_days(nowdate(), 2),
				"omni_is_online": 1,
				"omni_status": PENDING,
				"omni_delivery_method": DELIVERY_HOME,
				"omni_payment_method": PAY_TRANSFER,
				"set_warehouse": central,
				"reserve_stock": 0,
				"items": [
					{
						"item_code": item_code,
						"qty": 2,
						"rate": 150000,
						"warehouse": central,
						"delivery_date": add_days(nowdate(), 2),
					}
				],
			}
		)
		so.flags.ignore_permissions = True
		so.insert()
		so.submit()

		service.confirm_payment(so.name, reference=f"PAYOS-{so.name}")
		service.transition(so.name, PROCESSING, "Xử lý")
		service.transition(so.name, READY_SHIP, "Sẵn sàng")
		service.transition(so.name, SHIPPING, "Giao")
		service.transition(so.name, DONE, "Đã giao")
		so.reload()

		unit_rate = flt(so.items[0].net_rate or so.items[0].rate)
		store_qty_before = flt(
			frappe.db.get_value("Bin", {"item_code": item_code, "warehouse": store.warehouse}, "actual_qty")
		)

		frappe.set_user("banhang@clothshop.local")
		rr = process_pos_boris_return(
			sales_order=so.name,
			items=[{"item_code": item_code, "return_qty": 1}],
			return_store=store.name,
			reason="Sai kích cỡ / không vừa",
		)

		self.assertEqual(rr["status"], "Đã hoàn tiền")
		self.assertAlmostEqual(flt(rr["refund_amount"]), unit_rate, places=0)
		self.assertTrue(rr["return_delivery_note"])
		self.assertTrue(rr["return_sales_invoice"])
		self.assertTrue(rr["refund_payment_entry"])

		dn_ret = frappe.get_doc("Delivery Note", rr["return_delivery_note"])
		self.assertEqual(dn_ret.is_return, 1)
		self.assertEqual(len(dn_ret.items), 1)
		self.assertEqual(dn_ret.items[0].qty, -1)
		self.assertEqual(dn_ret.items[0].warehouse, store.warehouse)

		si_ret = frappe.get_doc("Sales Invoice", rr["return_sales_invoice"])
		self.assertEqual(si_ret.is_return, 1)
		self.assertEqual(si_ret.items[0].qty, -1)
		self.assertAlmostEqual(abs(flt(si_ret.rounded_total or si_ret.grand_total)), flt(rr["refund_amount"]), places=0)

		pe = frappe.get_doc("Payment Entry", rr["refund_payment_entry"])
		self.assertEqual(pe.payment_type, "Pay")
		self.assertAlmostEqual(flt(pe.paid_amount), flt(rr["refund_amount"]), places=0)

		store_qty_after = flt(
			frappe.db.get_value("Bin", {"item_code": item_code, "warehouse": store.warehouse}, "actual_qty")
		)
		self.assertEqual(store_qty_after, store_qty_before + 1)

		# Lần trả thứ 2 cố gắng trả 2 cái (trong khi chỉ còn 1 cái) phải bị chặn
		with self.assertRaises(frappe.ValidationError):
			process_pos_boris_return(
				sales_order=so.name,
				items=[{"item_code": item_code, "return_qty": 2}],
				return_store=store.name,
			)


if __name__ == "__main__":
	unittest.main()
