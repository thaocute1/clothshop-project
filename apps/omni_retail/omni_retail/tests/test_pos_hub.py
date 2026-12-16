"""Unit test cho POS All-in-One (/pos-hub) & Shipper COD remittance summary."""

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, nowdate

from omni_retail.constants import DELIVERY_HOME, DELIVERY_PICKUP, DONE, PAY_COD, PENDING, PROCESSING, READY_PICKUP
from omni_retail.orders import service
from omni_retail.orders.api import shipper_board
from omni_retail.pos_hub import (
	close_pos_shift,
	create_and_submit_pos_invoice,
	get_pos_catalog,
	get_shift_closing_summary,
	handover_bopis_order,
	open_pos_shift,
	search_bopis_orders,
)


class TestPosHub(FrappeTestCase):
	def setUp(self):
		self.prev_user = frappe.session.user

	def tearDown(self):
		frappe.set_user(self.prev_user)

	def test_pos_hub_quick_sale_fifo_and_closing_entry(self):
		# Chọn POS Profile chưa có ca đang mở (hoặc dùng Cầu Giấy) để kiểm thử trọn luồng mở -> bán FIFO -> chốt ca
		profile = frappe.db.get_value(
			"POS Profile",
			{"name": "POS ClothShop Cầu Giấy", "disabled": 0},
			["name", "warehouse", "company"],
			as_dict=True,
		) or frappe.get_all("POS Profile", filters={"disabled": 0}, fields=["name", "warehouse", "company"], limit=1)[0]

		stock_row = frappe.db.sql(
			"""
			SELECT b.item_code, (b.actual_qty - b.reserved_qty) AS avail
			FROM `tabBin` b
			INNER JOIN `tabItem` i ON i.name = b.item_code
			WHERE b.warehouse = %s AND i.disabled = 0 AND i.has_variants = 0
				AND i.is_stock_item = 1 AND i.has_batch_no = 1
				AND (b.actual_qty - b.reserved_qty) >= 2
			LIMIT 1
			""",
			(profile.warehouse,),
			as_dict=True,
		)
		self.assertTrue(stock_row, f"Cần ít nhất 1 SKU có lô và tồn >= 2 tại {profile.warehouse}")
		item_code = stock_row[0].item_code

		frappe.set_user("quanly@clothshop.local")
		# Đóng hoặc bỏ qua ca cũ nếu có để mở ca mới của quanly@clothshop.local
		opening = open_pos_shift(profile.name, opening_cash=500000)
		self.assertTrue(opening["name"])

		catalog = get_pos_catalog(profile.name, search=item_code)
		matched = next((c for c in catalog if c["item_code"] == item_code), None)
		self.assertIsNotNone(matched)
		self.assertGreaterEqual(matched["available_qty"], 2)

		sale = create_and_submit_pos_invoice(
			pos_profile=profile.name,
			items=[{"item_code": item_code, "qty": 1}],
			payment_mode="Tiền mặt",
			cash_received=1000000,
		)
		self.assertTrue(sale["name"])
		self.assertGreater(sale["grand_total"], 0)
		self.assertTrue(sale["batches_used"], "POS Invoice phải tự xuất lô FIFO qua Serial and Batch Bundle")

		summary = get_shift_closing_summary(profile.name)
		self.assertTrue(summary["has_open_shift"])
		self.assertEqual(summary["opening_cash"], 500000)
		self.assertGreaterEqual(summary["pos_cash_sales"], sale["grand_total"])
		self.assertAlmostEqual(
			summary["expected_cash_in_drawer"],
			summary["opening_cash"] + summary["pos_cash_sales"] - summary["boris_cash_refunds"],
		)

		closing = close_pos_shift(summary["pos_opening_entry"], actual_cash=summary["expected_cash_in_drawer"])
		self.assertTrue(closing["name"])
		self.assertEqual(frappe.db.get_value("POS Closing Entry", closing["name"], "docstatus"), 1)
		self.assertAlmostEqual(closing["drawer_difference"], 0.0)

	def test_pos_hub_bopis_search_and_handover(self):
		store = frappe.db.get_value(
			"Retail Store",
			{"is_active": 1, "allow_pickup": 1},
			["name", "warehouse"],
			as_dict=True,
		)
		stock_row = frappe.db.sql(
			"""
			SELECT b.item_code
			FROM `tabBin` b
			INNER JOIN `tabItem` i ON i.name = b.item_code
			WHERE b.warehouse = %s AND i.disabled = 0 AND i.has_variants = 0
				AND i.is_stock_item = 1 AND (b.actual_qty - b.reserved_qty) >= 2
			LIMIT 1
			""",
			(store.warehouse,),
			as_dict=True,
		)
		self.assertTrue(stock_row)
		item_code = stock_row[0].item_code
		company = frappe.db.get_value("Warehouse", store.warehouse, "company")
		customer = frappe.db.get_value("Customer", {"disabled": 0}, "name")

		frappe.set_user("Administrator")
		so = frappe.get_doc(
			{
				"doctype": "Sales Order",
				"customer": customer,
				"company": company,
				"transaction_date": nowdate(),
				"delivery_date": add_days(nowdate(), 2),
				"contact_mobile": "0912349876",
				"omni_is_online": 1,
				"omni_status": PENDING,
				"omni_delivery_method": DELIVERY_PICKUP,
				"omni_pickup_store": store.name,
				"omni_payment_method": PAY_COD,
				"set_warehouse": store.warehouse,
				"reserve_stock": 1,
				"items": [
					{
						"item_code": item_code,
						"qty": 1,
						"warehouse": store.warehouse,
						"delivery_date": add_days(nowdate(), 2),
					}
				],
			}
		)
		so.flags.ignore_permissions = True
		so.insert()
		so.submit()

		service.transition(so.name, PROCESSING, "Chuẩn bị BOPIS")
		service.transition(so.name, READY_PICKUP, "Sẵn sàng nhận tại quầy")

		frappe.set_user("banhang@clothshop.local")
		found = search_bopis_orders(query="9876", include_all_stores=1)
		self.assertTrue(any(row["name"] == so.name for row in found))

		res = handover_bopis_order(so.name)
		self.assertEqual(res["omni_status"], DONE)
		self.assertTrue(res["delivery_note"])
		self.assertTrue(res["sales_invoice"])
		self.assertEqual(res["payment_confirmed"], 1)

	def test_shipper_board_hides_details_and_returns_remittances(self):
		central = frappe.db.get_single_value("Omni Retail Settings", "central_warehouse")
		stock_row = frappe.db.sql(
			"""
			SELECT b.item_code
			FROM `tabBin` b
			INNER JOIN `tabItem` i ON i.name = b.item_code
			WHERE b.warehouse = %s AND i.disabled = 0 AND i.has_variants = 0
				AND i.is_stock_item = 1 AND (b.actual_qty - b.reserved_qty) >= 2
			LIMIT 1
			""",
			(central,),
			as_dict=True,
		)
		self.assertTrue(stock_row)
		company = frappe.db.get_value("Warehouse", central, "company")
		customer = frappe.db.get_value("Customer", {"disabled": 0}, "name")

		frappe.set_user("Administrator")
		from omni_retail.omni_retail.doctype.pos_shipper.pos_shipper import create_pos_shipper

		store_name = frappe.db.get_value("Retail Store", {"is_active": 1}, "name") or "ClothShop Quận 1"
		create_pos_shipper(
			"shipper@clothshop.local",
			"Võ Văn Giao",
			store_name,
			is_active=1,
			can_accept_orders=1,
			max_active_orders=20,
		)

		so = frappe.get_doc(
			{
				"doctype": "Sales Order",
				"customer": customer,
				"company": company,
				"transaction_date": nowdate(),
				"delivery_date": add_days(nowdate(), 2),
				"contact_mobile": "0988776655",
				"omni_is_online": 1,
				"omni_status": PENDING,
				"omni_delivery_method": DELIVERY_HOME,
				"omni_payment_method": PAY_COD,
				"omni_assigned_store": store_name,
				"set_warehouse": central,
				"items": [
					{
						"item_code": stock_row[0].item_code,
						"qty": 1,
						"warehouse": central,
						"delivery_date": add_days(nowdate(), 2),
					}
				],
			}
		)
		so.flags.ignore_permissions = True
		so.insert()
		so.submit()
		service.transition(so.name, PROCESSING, "Chuẩn bị giao")

		frappe.set_user("shipper@clothshop.local")
		board = shipper_board()
		self.assertIn("today_remittances", board["summary"])
		card = next((c for c in board["available"] if c["name"] == so.name), None)
		self.assertIsNotNone(card)
		self.assertTrue(card["details_hidden"])
		self.assertNotIn("phone", card)
		self.assertNotIn("address", card)
