"""Kiểm thử tích hợp toàn luồng POS Shipper:
Tạo tài khoản & phân quyền theo POS -> Chia chi nhánh -> Tự động gán Shipper -> Hàng chờ thủ công
-> Giao hàng -> Xác nhận thành công -> Đối soát COD.
"""

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, cint, flt, nowdate

from omni_retail.constants import (
	DELIVERY_HOME,
	DISPATCH_ASSIGNED,
	DISPATCH_WAITING,
	DONE,
	PAY_COD,
	PENDING,
	PROCESSING,
	SHIPPING,
)
from omni_retail.omni_retail.doctype.cod_remittance.cod_remittance import create_daily_remittance
from omni_retail.omni_retail.doctype.pos_shipper.pos_shipper import create_pos_shipper
from omni_retail.orders import api, dispatch
from omni_retail.permissions import sales_order_has_permission, sales_order_query_conditions


class TestPOSShipperEndToEnd(FrappeTestCase):
	def setUp(self):
		super().setUp()
		self.prev_user = frappe.session.user
		frappe.set_user("Administrator")
		frappe.flags.mute_emails = True
		self.created_orders = []
		self.created_shippers = []
		self.created_addresses = []
		self.paused_existing_shippers = []

		self.store_q1 = "ClothShop Quận 1"
		self.store_hc = "ClothShop Hải Châu"
		if not (frappe.db.exists("Retail Store", self.store_q1) and frappe.db.exists("Retail Store", self.store_hc)):
			self.skipTest("Thiếu dữ liệu chi nhánh mẫu Retail Store để chạy E2E test.")

		# Tạm tắt các POS Shipper hiện có ở Quận 1 để kiểm thử chính xác giới hạn 1 đơn
		for ps in frappe.get_all(
			"POS Shipper",
			filters={"retail_store": self.store_q1, "is_active": 1},
			pluck="name",
		):
			self.paused_existing_shippers.append(ps)
			frappe.db.set_value("POS Shipper", ps, "is_active", 0, update_modified=False)

	def tearDown(self):
		frappe.set_user("Administrator")
		for ps in self.paused_existing_shippers:
			if frappe.db.exists("POS Shipper", ps):
				frappe.db.set_value("POS Shipper", ps, "is_active", 1, update_modified=False)
		frappe.set_user(self.prev_user)
		super().tearDown()

	def _find_in_stock_item_for_store(self, store_name):
		wh = frappe.db.get_value("Retail Store", store_name, "warehouse")
		rows = frappe.db.sql(
			"""
			SELECT b.item_code, (b.actual_qty - b.reserved_qty) AS avail
			FROM `tabBin` b
			INNER JOIN `tabItem` i ON i.name = b.item_code
			WHERE b.warehouse = %s AND i.is_stock_item = 1 AND i.disabled = 0
				AND (b.actual_qty - b.reserved_qty) >= 5
			ORDER BY avail DESC
			LIMIT 1
			""",
			(wh,),
			as_dict=True,
		)
		if not rows:
			self.skipTest(f"Không có sản phẩm đủ tồn kho tại {wh}.")
		return rows[0].item_code, wh

	def _make_online_cod_order(self, item_code, city, district, line1):
		customer = frappe.db.get_value("Customer", {"disabled": 0}, "name")
		company = frappe.defaults.get_global_default("company") or frappe.db.get_value("Company", {}, "name")
		addr = frappe.get_doc(
			{
				"doctype": "Address",
				"address_title": f"Test Addr {frappe.generate_hash(length=6)}",
				"address_type": "Shipping",
				"address_line1": line1,
				"county": district,
				"city": city,
				"country": "Vietnam",
				"phone": "0909123456",
				"is_shipping_address": 1,
				"links": [{"link_doctype": "Customer", "link_name": customer}],
			}
		).insert(ignore_permissions=True)
		self.created_addresses.append(addr.name)

		so = frappe.get_doc(
			{
				"doctype": "Sales Order",
				"customer": customer,
				"company": company,
				"transaction_date": nowdate(),
				"delivery_date": add_days(nowdate(), 3),
				"shipping_address_name": addr.name,
				"customer_address": addr.name,
				"omni_is_online": 1,
				"omni_delivery_method": DELIVERY_HOME,
				"omni_payment_method": PAY_COD,
				"items": [
					{
						"item_code": item_code,
						"qty": 1,
						"rate": 350000,
						"delivery_date": add_days(nowdate(), 3),
					}
				],
			}
		)
		so.insert(ignore_permissions=True)
		so.submit()
		self.created_orders.append(so.name)
		return so

	def test_full_pos_shipper_lifecycle_and_cod_reconciliation(self):
		# 1. Tạo 2 tài khoản Shipper gán cố định vào 2 chi nhánh POS khác nhau
		shipper_q1 = f"shipper.q1.{frappe.generate_hash(length=6).lower()}@clothshop.local"
		shipper_hc = f"shipper.hc.{frappe.generate_hash(length=6).lower()}@clothshop.local"

		ps_q1 = create_pos_shipper(
			email=shipper_q1,
			full_name="Nguyễn Shipper Q1",
			retail_store=self.store_q1,
			password="TestPassword@123",
			mobile_no="0901111222",
			max_active_orders=1,
			priority=5,
		)
		ps_hc = create_pos_shipper(
			email=shipper_hc,
			full_name="Trần Shipper Hải Châu",
			retail_store=self.store_hc,
			password="TestPassword@123",
			mobile_no="0903333444",
			max_active_orders=2,
			priority=5,
		)
		self.assertEqual(ps_q1["retail_store"], self.store_q1)
		self.assertEqual(ps_hc["retail_store"], self.store_hc)
		self.assertTrue(
			frappe.db.exists("User Permission", {"user": shipper_q1, "allow": "Retail Store", "for_value": self.store_q1})
		)
		self.assertTrue(
			frappe.db.exists("User Permission", {"user": shipper_hc, "allow": "Retail Store", "for_value": self.store_hc})
		)

		# 2. Tạo 2 đơn hàng Online COD giao tại Quận 1, TP.HCM
		item_code, _ = self._find_in_stock_item_for_store(self.store_q1)
		so1 = self._make_online_cod_order(item_code, "TP. Hồ Chí Minh", "Quận 1", "10 Đồng Khởi, Quận 1")
		so2 = self._make_online_cod_order(item_code, "TP. Hồ Chí Minh", "Quận 1", "22 Nguyễn Huệ, Quận 1")
		self.assertEqual(so1.omni_status, PENDING)

		# 3. Chia đơn 1 về chi nhánh tối ưu -> tự động điều phối cho shipper_q1
		suggestion = dispatch.suggest_store_for_order(so1.name)
		self.assertEqual(suggestion["stores"][0]["store_name"], self.store_q1)
		res1 = dispatch.assign_order_to_store(
			so1.name,
			self.store_q1,
			auto_reserve=1,
			routing_reason=suggestion["stores"][0]["routing_reason"],
			auto_dispatch_shipper=1,
		)
		self.assertTrue(res1["shipper_dispatch"]["dispatched"])
		self.assertEqual(res1["shipper_dispatch"]["shipper"], shipper_q1)

		so1.reload()
		self.assertEqual(so1.omni_assigned_store, self.store_q1)
		self.assertEqual(so1.omni_shipper, shipper_q1)
		self.assertEqual(so1.omni_status, SHIPPING)
		self.assertEqual(so1.omni_shipper_dispatch_status, DISPATCH_ASSIGNED)
		self.assertTrue(so1.omni_delivery_note)

		logs1 = frappe.get_all("Order Status Log", filters={"sales_order": so1.name}, pluck="note")
		self.assertTrue(any("Tự động điều phối" in (n or "") for n in logs1))

		# 4. Chia đơn 2 về Quận 1 -> shipper_q1 đã đầy (1/1) -> đưa vào hàng chờ điều phối thủ công
		res2 = dispatch.assign_order_to_store(so2.name, self.store_q1, auto_reserve=1, auto_dispatch_shipper=1)
		self.assertFalse(res2["shipper_dispatch"]["dispatched"])
		self.assertEqual(res2["shipper_dispatch"]["status"], DISPATCH_WAITING)

		so2.reload()
		self.assertEqual(so2.omni_assigned_store, self.store_q1)
		self.assertEqual(so2.omni_status, PROCESSING)
		self.assertFalse(so2.omni_shipper)
		self.assertEqual(so2.omni_shipper_dispatch_status, DISPATCH_WAITING)
		self.assertIn("giới hạn đơn", so2.omni_shipper_dispatch_note or "")

		pending_queue = dispatch.get_pending_dispatch_orders()
		queued_so2 = next((o for o in pending_queue if o["name"] == so2.name), None)
		self.assertIsNotNone(queued_so2)
		self.assertTrue(queued_so2["waiting_shipper"])

		# 5. Kiểm tra phân quyền cô lập theo chi nhánh POS
		# 5a. Không cho quản lý gán shipper chi nhánh Hải Châu vào đơn của Quận 1
		with self.assertRaises(frappe.ValidationError):
			dispatch.assign_shipper_to_order(so2.name, shipper_hc)

		# 5b. Đăng nhập shipper Hải Châu -> không thấy & không xử lý được đơn Quận 1
		frappe.set_user(shipper_hc)
		cond_hc = sales_order_query_conditions(shipper_hc)
		self.assertIn(self.store_hc, cond_hc)
		self.assertFalse(sales_order_has_permission(so1, "read", shipper_hc))
		self.assertFalse(sales_order_has_permission(so2, "read", shipper_hc))

		board_hc = api.shipper_board()
		avail_hc_names = [o["name"] for o in board_hc["available"]]
		mine_hc_names = [o["name"] for o in board_hc["mine"]]
		self.assertNotIn(so1.name, avail_hc_names + mine_hc_names)
		self.assertNotIn(so2.name, avail_hc_names + mine_hc_names)

		with self.assertRaises(frappe.PermissionError):
			api.shipper_action(so2.name, "pickup")
		with self.assertRaises(frappe.PermissionError):
			api.shipper_action(so1.name, "delivered")

		# 6. Đăng nhập shipper Quận 1 -> thấy đúng đơn Quận 1, xác nhận giao thành công & nộp đối soát COD
		frappe.set_user(shipper_q1)
		board_q1 = api.shipper_board()
		self.assertEqual(board_q1["summary"]["store_info"]["retail_store"], self.store_q1)
		self.assertTrue(board_q1["summary"]["store_info"]["capacity_reached"])
		self.assertIn(so1.name, [o["name"] for o in board_q1["mine"]])
		self.assertIn(so2.name, [o["name"] for o in board_q1["available"]])

		# Đang đủ giới hạn 1/1 -> không thể tự nhận thêm đơn 2
		with self.assertRaises(frappe.ValidationError):
			api.shipper_action(so2.name, "pickup")

		# Xác nhận giao thành công đơn 1
		api.shipper_action(so1.name, "delivered")
		so1.reload()
		self.assertEqual(so1.omni_status, DONE)
		self.assertTrue(so1.omni_sales_invoice)
		self.assertEqual(cint(so1.omni_cod_remitted), 0)

		cod_before = api.get_shipper_cod_status(shipper_q1)
		self.assertAlmostEqual(flt(cod_before["held_cod"]), flt(so1.rounded_total or so1.grand_total), places=2)

		# Tạo phiếu đối soát COD từ cổng Shipper
		remittance_name = create_daily_remittance()
		self.assertTrue(remittance_name)

		# 7. Quản lý duyệt (submit) phiếu đối soát COD -> tạo Payment Entry tiền mặt & xóa nợ COD
		frappe.set_user("Administrator")
		remit_doc = frappe.get_doc("COD Remittance", remittance_name)
		remit_doc.submit()
		remit_doc.reload()
		self.assertEqual(remit_doc.docstatus, 1)
		self.assertTrue(remit_doc.items[0].payment_entry)
		self.assertEqual(frappe.db.get_value("Payment Entry", remit_doc.items[0].payment_entry, "docstatus"), 1)

		so1.reload()
		self.assertEqual(cint(so1.omni_cod_remitted), 1)
		cod_after = api.get_shipper_cod_status(shipper_q1)
		self.assertAlmostEqual(flt(cod_after["held_cod"]), 0.0, places=2)

		# 8. Giờ shipper_q1 đã rảnh (0/1) -> quản lý điều phối thủ công đơn 2 từ hàng chờ thành công
		manual_res = dispatch.assign_shipper_to_order(so2.name, shipper_q1, dispatch_immediately=1)
		self.assertEqual(manual_res["omni_shipper"], shipper_q1)
		self.assertEqual(manual_res["omni_status"], SHIPPING)
		self.assertEqual(manual_res["omni_shipper_dispatch_status"], DISPATCH_ASSIGNED)
