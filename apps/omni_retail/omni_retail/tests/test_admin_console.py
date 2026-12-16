"""Kiểm thử toàn diện cho Enterprise Admin Dashboard (/boss) & 10 phân hệ quản trị."""

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import flt

from omni_retail import admin_console


class TestAdminConsole(FrappeTestCase):
	def setUp(self):
		self.prev_user = frappe.session.user

	def tearDown(self):
		frappe.set_user(self.prev_user)

	def test_all_10_modules_load_real_data_for_administrator(self):
		frappe.set_user("Administrator")

		dash = admin_console.get_admin_dashboard(preset="last_30")
		self.assertIn("kpis", dash)
		self.assertIn("trend", dash)
		self.assertIn("store_comparison", dash)
		self.assertIn("top_products", dash)
		self.assertGreaterEqual(len(dash["store_comparison"]), 3)

		sales = admin_console.get_sales_module(preset="last_30")
		self.assertIn("orders", sales)
		self.assertIn("customers", sales)
		self.assertIn("pricing_rules", sales)
		self.assertIn("coupons", sales)
		self.assertGreater(len(sales["customers"]), 0)

		products = admin_console.get_products_module()
		self.assertGreater(products["summary"]["total_skus"], 0)
		self.assertGreater(len(products["items"]), 0)

		inv = admin_console.get_inventory_module()
		self.assertGreater(inv["summary"]["total_qty"], 0)
		self.assertGreater(len(inv["rows"]), 0)

		deliv = admin_console.get_delivery_cod_module(preset="last_30")
		self.assertIn("dispatch_orders", deliv)
		self.assertIn("remittances", deliv)
		self.assertIn("tracking_orders", deliv)

		fin = admin_console.get_finance_module(preset="last_30")
		self.assertIn("accrual", fin)
		self.assertIn("cashflow", fin)
		self.assertIn("daily_reconciliation", fin)

		branches = admin_console.get_branches_module(preset="last_30")
		self.assertEqual(len(branches["branches"]), 3)

		users = admin_console.get_users_module()
		self.assertGreaterEqual(len(users["users"]), 5)

		sys_data = admin_console.get_system_module()
		self.assertIn("activity_logs", sys_data)
		self.assertIn("settings", sys_data)

		rep = admin_console.get_report_preview(report_type="summary", preset="last_30")
		self.assertGreater(len(rep["rows"]), 5)

	def test_rbac_blocks_non_admin_from_system_and_users(self):
		frappe.set_user("quanly@clothshop.local")
		# Quản lý được xem 8 phân hệ vận hành & kinh doanh
		self.assertIn("kpis", admin_console.get_admin_dashboard(preset="last_7"))
		self.assertIn("branches", admin_console.get_branches_module(preset="last_7"))

		# Nhưng bị chặn khỏi Người dùng & Hệ thống
		with self.assertRaises(frappe.PermissionError):
			admin_console.get_users_module()
		with self.assertRaises(frappe.PermissionError):
			admin_console.get_system_module()
		with self.assertRaises(frappe.PermissionError):
			admin_console.save_system_settings({"pickup_expiry_days": 5})
		with self.assertRaises(frappe.PermissionError):
			admin_console.update_user_access("banhang@clothshop.local", enabled=1)

		for restricted in ("kho@clothshop.local", "banhang@clothshop.local"):
			frappe.set_user(restricted)
			with self.assertRaises(frappe.PermissionError):
				admin_console.get_admin_dashboard(preset="last_7")
			with self.assertRaises(frappe.PermissionError):
				admin_console.get_products_module()

	def test_write_operations_persist_to_erpnext_db(self):
		frappe.set_user("Administrator")

		# 1. Cập nhật giá bán SKU
		products = admin_console.get_products_module()
		sample_item = products["items"][0]["item_code"]
		res_price = admin_console.update_item_selling_price(sample_item, 495000)
		self.assertEqual(res_price["selling_price"], 495000)
		self.assertEqual(flt(frappe.db.get_value("Item", sample_item, "standard_rate")), 495000.0)

		# 2. Kiểm kê nhanh tăng +1 tồn kho cho 1 SKU có lô tại kho tổng
		central = frappe.db.get_single_value("Omni Retail Settings", "central_warehouse")
		batch_item = frappe.db.sql(
			"""
			SELECT b.item_code, b.actual_qty
			FROM `tabBin` b INNER JOIN `tabItem` i ON i.name = b.item_code
			WHERE b.warehouse = %s AND i.disabled = 0 AND i.has_variants = 0 AND b.actual_qty >= 0
			LIMIT 1
			""",
			(central,),
			as_dict=True,
		)[0]
		res_audit = admin_console.create_quick_stock_audit(
			central, batch_item.item_code, flt(batch_item.actual_qty) + 1, reason="Test kiểm kê Admin"
		)
		self.assertTrue(res_audit["changed"])
		self.assertAlmostEqual(res_audit["actual_qty"], flt(batch_item.actual_qty) + 1, places=3)

		# 3. Bật/tắt quy tắc khuyến mãi
		rule = frappe.get_all("Pricing Rule", fields=["name", "disable"], limit=1)[0]
		toggled = 0 if rule.disable else 1
		admin_console.toggle_pricing_rule(rule.name, toggled)
		self.assertEqual(frappe.db.get_value("Pricing Rule", rule.name, "disable"), toggled)

		# 4. Lưu cấu hình hệ thống
		cur_days = frappe.db.get_single_value("Omni Retail Settings", "pickup_expiry_days") or 5
		admin_console.save_system_settings({"pickup_expiry_days": int(cur_days) + 1})
		self.assertEqual(frappe.db.get_single_value("Omni Retail Settings", "pickup_expiry_days"), int(cur_days) + 1)

	def test_export_xlsx_and_pdf_reports(self):
		frappe.set_user("Administrator")
		for rtype in ("summary", "stores", "products", "inventory", "cod"):
			admin_console.export_admin_report_xlsx(report_type=rtype, preset="last_30")
			self.assertTrue(frappe.response["filename"].endswith(".xlsx"))
			self.assertTrue(bytes(frappe.response["filecontent"]).startswith(b"PK"))

		admin_console.export_admin_report_pdf(report_type="summary", preset="last_30")
		self.assertTrue(frappe.response["filename"].endswith(".pdf"))
		self.assertTrue(bytes(frappe.response["filecontent"]).startswith(b"%PDF-"))
