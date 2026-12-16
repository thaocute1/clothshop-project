"""5 kịch bản kiểm thử End-to-End (E2E) cho toàn bộ quy trình O2C (Order-to-Cash) của omni_retail."""

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, flt, now_datetime, nowdate

from omni_retail.constants import (
	CANCELLED,
	DELIVERY_HOME,
	DELIVERY_PICKUP,
	DONE,
	PAY_COD,
	PAY_TRANSFER,
	PENDING,
	PROCESSING,
	READY_PICKUP,
	SHIPPING,
)
from omni_retail.omni_retail.doctype.cod_remittance.cod_remittance import create_daily_remittance
from omni_retail.orders import service
from omni_retail.orders.api import shipper_action
from omni_retail.orders.dispatch import (
	assign_order_to_store,
	assign_shipper_to_order,
	suggest_store_for_order,
)
from omni_retail.orders.tasks import expire_pickup_orders
from omni_retail.pos_hub import (
	close_pos_shift,
	create_and_submit_pos_invoice,
	get_shift_closing_summary,
	open_pos_shift,
	process_pos_boris_return,
)


class TestO2CEndToEnd(FrappeTestCase):
	def setUp(self):
		self.prev_user = frappe.session.user

	def tearDown(self):
		frappe.set_user(self.prev_user)

	def _find_batch_stock_item(self, warehouse, min_qty=3):
		row = frappe.db.sql(
			"""
			SELECT b.item_code
			FROM `tabBin` b
			INNER JOIN `tabItem` i ON i.name = b.item_code
			WHERE b.warehouse = %s AND i.disabled = 0 AND i.has_variants = 0
				AND i.is_stock_item = 1 AND i.has_batch_no = 1
				AND (b.actual_qty - b.reserved_qty) >= %s
			LIMIT 1
			""",
			(warehouse, min_qty),
			as_dict=True,
		)
		self.assertTrue(row, f"Cần ít nhất 1 SKU có lô & tồn >= {min_qty} tại {warehouse}")
		return row[0].item_code

	def _make_online_order(
		self,
		warehouse,
		item_code,
		qty=1,
		delivery_method=DELIVERY_HOME,
		payment_method=PAY_COD,
		pickup_store=None,
		address_name=None,
		reserve_stock=0,
	):
		company = frappe.db.get_value("Warehouse", warehouse, "company")
		customer = frappe.db.get_value("Customer", {"disabled": 0}, "name")
		so = frappe.get_doc(
			{
				"doctype": "Sales Order",
				"customer": customer,
				"company": company,
				"transaction_date": nowdate(),
				"delivery_date": add_days(nowdate(), 2),
				"shipping_address_name": address_name,
				"customer_address": address_name,
				"omni_is_online": 1,
				"omni_status": PENDING,
				"omni_delivery_method": delivery_method,
				"omni_pickup_store": pickup_store,
				"omni_payment_method": payment_method,
				"set_warehouse": warehouse,
				"reserve_stock": reserve_stock,
				"items": [
					{
						"item_code": item_code,
						"qty": qty,
						"warehouse": warehouse,
						"delivery_date": add_days(nowdate(), 2),
					}
				],
			}
		)
		so.flags.ignore_permissions = True
		so.insert()
		so.submit()
		return so

	def test_e2e_1_webshop_payos_gps_routing_shipper_done(self):
		"""(1) Webshop + PayOS + Chia đơn GPS + Shipper DONE -> sinh DN, SI (outstanding=0), PE Receive."""
		store = frappe.get_doc("Retail Store", "ClothShop Quận 1")
		item_code = self._find_batch_stock_item(store.warehouse, min_qty=2)
		customer = frappe.db.get_value("Customer", {"disabled": 0}, "name")

		frappe.set_user("Administrator")
		addr = frappe.get_doc(
			{
				"doctype": "Address",
				"address_title": "Khách Q1 GPS",
				"address_type": "Shipping",
				"address_line1": "12 Nguyễn Huệ",
				"county": "Quận 1",
				"city": "TP. Hồ Chí Minh",
				"country": "Vietnam",
				"links": [{"link_doctype": "Customer", "link_name": customer}],
			}
		)
		addr.insert(ignore_permissions=True)

		central = frappe.db.get_single_value("Omni Retail Settings", "central_warehouse")
		so = self._make_online_order(
			central,
			item_code,
			qty=1,
			delivery_method=DELIVERY_HOME,
			payment_method=PAY_TRANSFER,
			address_name=addr.name,
		)

		# PayOS xác nhận thanh toán
		service.confirm_payment(so.name, reference=f"PAYOS-E2E-{so.name}")

		# Đảm bảo shipper@clothshop.local thuộc chi nhánh ClothShop Quận 1 trong bộ dữ liệu test
		from omni_retail.omni_retail.doctype.pos_shipper.pos_shipper import create_pos_shipper

		create_pos_shipper(
			"shipper@clothshop.local",
			"Võ Văn Giao",
			"ClothShop Quận 1",
			is_active=1,
			can_accept_orders=1,
			max_active_orders=20,
		)

		# Định tuyến GPS Haversine -> chia về chi nhánh Quận 1 -> gán Shipper
		frappe.set_user("quanly@clothshop.local")
		suggestion = suggest_store_for_order(so.name)
		q1_rank = next(s for s in suggestion["stores"] if s["store_name"] == "ClothShop Quận 1")
		self.assertIsNotNone(q1_rank["distance_km"])
		self.assertEqual(q1_rank["stock_status"], "full")

		assign_order_to_store(so.name, q1_rank["store_name"], routing_reason=q1_rank["routing_reason"])
		assign_shipper_to_order(so.name, "shipper@clothshop.local", dispatch_immediately=1)

		so.reload()
		self.assertEqual(so.omni_status, SHIPPING)
		self.assertEqual(so.omni_assigned_store, "ClothShop Quận 1")
		self.assertEqual(so.omni_shipper, "shipper@clothshop.local")

		# Shipper giao thành công -> DONE
		frappe.set_user("shipper@clothshop.local")
		shipper_action(so.name, "delivered", note="Đã giao khách Q1")

		so.reload()
		self.assertEqual(so.omni_status, DONE)
		self.assertTrue(so.omni_delivery_note)
		self.assertTrue(so.omni_sales_invoice)
		si = frappe.get_doc("Sales Invoice", so.omni_sales_invoice)
		self.assertEqual(si.docstatus, 1)
		self.assertAlmostEqual(flt(si.outstanding_amount), 0.0, places=0)
		pe_refs = frappe.get_all(
			"Payment Entry Reference",
			filters={"reference_doctype": "Sales Invoice", "reference_name": si.name},
			pluck="parent",
		)
		self.assertTrue(pe_refs, "Đơn PayOS DONE phải sinh Payment Entry Receive")

	def test_e2e_2_webshop_cod_done_and_remittance_clears_receivable(self):
		"""(2) Webshop + COD DONE + COD Remittance xóa công nợ phải thu."""
		store = frappe.get_doc("Retail Store", "ClothShop Quận 1")
		item_code = self._find_batch_stock_item(store.warehouse, min_qty=2)
		central = frappe.db.get_single_value("Omni Retail Settings", "central_warehouse")

		frappe.set_user("Administrator")
		from omni_retail.omni_retail.doctype.pos_shipper.pos_shipper import create_pos_shipper

		create_pos_shipper(
			"shipper@clothshop.local",
			"Võ Văn Giao",
			store.name,
			is_active=1,
			can_accept_orders=1,
			max_active_orders=20,
		)
		so = self._make_online_order(
			central, item_code, qty=1, delivery_method=DELIVERY_HOME, payment_method=PAY_COD
		)
		assign_order_to_store(so.name, store.name, routing_reason="Test E2E COD Q1")
		assign_shipper_to_order(so.name, "shipper@clothshop.local", dispatch_immediately=1)

		frappe.set_user("shipper@clothshop.local")
		shipper_action(so.name, "delivered", note="Đã thu tiền COD")
		so.reload()
		self.assertEqual(so.omni_status, DONE)
		self.assertEqual(so.omni_cod_remitted, 0)

		si = frappe.get_doc("Sales Invoice", so.omni_sales_invoice)
		self.assertGreater(flt(si.outstanding_amount), 0)

		remit_name = create_daily_remittance()
		self.assertTrue(remit_name)

		frappe.set_user("quanly@clothshop.local")
		remit = frappe.get_doc("COD Remittance", remit_name)
		remit.flags.ignore_permissions = True
		remit.submit()

		so.reload()
		si.reload()
		self.assertEqual(so.omni_cod_remitted, 1)
		self.assertAlmostEqual(flt(si.outstanding_amount), 0.0, places=0)

	def test_e2e_3_bopis_stock_reservation_and_expiry_release(self):
		"""(3) BOPIS giữ tồn Stock Reservation Entry + Hủy quá hạn giải phóng tồn."""
		store = frappe.get_doc("Retail Store", "ClothShop Quận 1")
		item_code = self._find_batch_stock_item(store.warehouse, min_qty=2)

		frappe.set_user("Administrator")
		so = self._make_online_order(
			store.warehouse,
			item_code,
			qty=1,
			delivery_method=DELIVERY_PICKUP,
			payment_method=PAY_COD,
			pickup_store=store.name,
			reserve_stock=1,
		)
		if not frappe.db.exists(
			"Stock Reservation Entry",
			{"voucher_type": "Sales Order", "voucher_no": so.name, "docstatus": 1, "status": ["!=", "Cancelled"]},
		):
			so.create_stock_reservation_entries()

		sres_before = frappe.get_all(
			"Stock Reservation Entry",
			filters={"voucher_type": "Sales Order", "voucher_no": so.name, "docstatus": 1, "status": ["!=", "Cancelled"]},
			pluck="name",
		)
		self.assertTrue(sres_before)

		service.transition(so.name, PROCESSING, "Chuẩn bị BOPIS")
		service.transition(so.name, READY_PICKUP, "Sẵn sàng tại cửa hàng")

		expiry_days = frappe.cint(frappe.db.get_single_value("Omni Retail Settings", "pickup_expiry_days")) or 5
		frappe.db.set_value(
			"Sales Order",
			so.name,
			"omni_ready_at",
			add_days(now_datetime(), -(expiry_days + 1)),
			update_modified=False,
		)

		expired = expire_pickup_orders()
		self.assertIn(so.name, expired)

		so.reload()
		self.assertEqual(so.omni_status, CANCELLED)
		self.assertEqual(so.docstatus, 2)
		sres_after = frappe.get_all(
			"Stock Reservation Entry",
			filters={"voucher_type": "Sales Order", "voucher_no": so.name, "docstatus": 1, "status": ["!=", "Cancelled"]},
			pluck="name",
		)
		self.assertEqual(sres_after, [])

	def test_e2e_4_pos_quick_sale_fifo_and_closing_entry(self):
		"""(4) POS bán hàng xuất lô FIFO + Chốt ca POS Closing Entry."""
		profile = frappe.get_doc("POS Profile", "POS ClothShop Cầu Giấy")
		item_code = self._find_batch_stock_item(profile.warehouse, min_qty=2)

		frappe.set_user("quanly@clothshop.local")
		opening = open_pos_shift(profile.name, opening_cash=1000000)
		self.assertTrue(opening["name"])

		sale = create_and_submit_pos_invoice(
			pos_profile=profile.name,
			items=[{"item_code": item_code, "qty": 1}],
			payment_mode="Tiền mặt",
			cash_received=1000000,
		)
		self.assertTrue(sale["batches_used"])

		summary = get_shift_closing_summary(profile.name)
		self.assertAlmostEqual(
			summary["expected_cash_in_drawer"],
			1000000 + sale["grand_total"],
			places=0,
		)
		closing = close_pos_shift(summary["pos_opening_entry"], actual_cash=summary["expected_cash_in_drawer"])
		self.assertEqual(frappe.db.get_value("POS Closing Entry", closing["name"], "docstatus"), 1)
		self.assertAlmostEqual(closing["drawer_difference"], 0.0, places=0)

	def test_e2e_5_boris_partial_return_buy_2_return_1_cash_reconciliation(self):
		"""(5) BORIS trả hàng một phần (mua 2 trả 1) sinh đủ 3 chứng từ đảo và khớp quỹ tiền mặt ca POS."""
		central = frappe.db.get_single_value("Omni Retail Settings", "central_warehouse")
		q1_store = frappe.get_doc("Retail Store", "ClothShop Quận 1")
		profile = frappe.get_doc("POS Profile", "POS ClothShop Cầu Giấy")
		store = frappe.db.get_value("Retail Store", {"warehouse": profile.warehouse}, ["name", "warehouse"], as_dict=True)
		item_code = self._find_batch_stock_item(q1_store.warehouse, min_qty=3)

		# 1. Hoàn tất đơn Online mua SL = 2 (đã thanh toán)
		frappe.set_user("Administrator")
		from omni_retail.omni_retail.doctype.pos_shipper.pos_shipper import create_pos_shipper

		create_pos_shipper(
			"shipper@clothshop.local",
			"Võ Văn Giao",
			q1_store.name,
			is_active=1,
			can_accept_orders=1,
			max_active_orders=20,
		)
		so = self._make_online_order(
			central, item_code, qty=2, delivery_method=DELIVERY_HOME, payment_method=PAY_TRANSFER
		)
		service.confirm_payment(so.name, reference=f"PAYOS-{so.name}")
		assign_order_to_store(so.name, q1_store.name, routing_reason="Test E2E BORIS Q1")
		assign_shipper_to_order(so.name, "shipper@clothshop.local", dispatch_immediately=1)
		frappe.set_user("shipper@clothshop.local")
		shipper_action(so.name, "delivered", note="Giao đủ 2 sản phẩm")
		so.reload()
		unit_rate = flt(so.items[0].net_rate or so.items[0].rate)

		# 2. Mở ca POS và bán 1 đơn tiền mặt tại chi nhánh
		frappe.set_user("quanly@clothshop.local")
		open_pos_shift(profile.name, opening_cash=2000000)
		pos_item = self._find_batch_stock_item(profile.warehouse, min_qty=2)
		pos_sale = create_and_submit_pos_invoice(
			pos_profile=profile.name,
			items=[{"item_code": pos_item, "qty": 1}],
			payment_mode="Tiền mặt",
			cash_received=1000000,
		)

		# 3. Thực hiện BORIS trả 1/2 tại quầy POS (hoàn tiền mặt từ quỹ POS)
		rr = process_pos_boris_return(
			sales_order=so.name,
			items=[{"item_code": item_code, "return_qty": 1}],
			pos_profile=profile.name,
			return_store=store.name,
			reason="Sai kích cỡ / không vừa",
		)
		self.assertEqual(rr["status"], "Đã hoàn tiền")
		self.assertTrue(rr["return_delivery_note"])
		self.assertTrue(rr["return_sales_invoice"])
		self.assertTrue(rr["refund_payment_entry"])

		dn_ret = frappe.get_doc("Delivery Note", rr["return_delivery_note"])
		si_ret = frappe.get_doc("Sales Invoice", rr["return_sales_invoice"])
		pe_ret = frappe.get_doc("Payment Entry", rr["refund_payment_entry"])
		self.assertEqual((dn_ret.is_return, dn_ret.items[0].qty, dn_ret.items[0].warehouse), (1, -1, store.warehouse))
		self.assertEqual((si_ret.is_return, si_ret.items[0].qty), (1, -1))
		self.assertEqual(pe_ret.payment_type, "Pay")
		self.assertAlmostEqual(flt(pe_ret.paid_amount), unit_rate, places=0)

		# 4. Kiểm tra phương trình quỹ két tiền mặt cuối ca: Đầu ca + Thu POS - Chi hoàn BORIS
		summary = get_shift_closing_summary(profile.name)
		self.assertAlmostEqual(summary["opening_cash"], 2000000, places=0)
		self.assertAlmostEqual(summary["pos_cash_sales"], pos_sale["grand_total"], places=0)
		self.assertAlmostEqual(summary["boris_cash_refunds"], unit_rate, places=0)
		self.assertAlmostEqual(
			summary["expected_cash_in_drawer"],
			2000000 + pos_sale["grand_total"] - unit_rate,
			places=0,
		)
