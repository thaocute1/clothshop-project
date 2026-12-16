"""Kiểm thử 3 Dashboard nghiệp vụ theo vai trò: Kho, Điểm bán lẻ, Bán hàng."""

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import flt

from omni_retail.role_dashboards import (
	create_store_replenishment_request,
	get_customer_purchase_history,
	get_sales_dashboard,
	get_store_manager_dashboard,
	get_warehouse_dashboard,
	update_store_target,
)


class TestRoleDashboards(FrappeTestCase):
	def setUp(self):
		self.prev_user = frappe.session.user

	def tearDown(self):
		frappe.set_user(self.prev_user)

	def test_warehouse_dashboard_data_and_rbac(self):
		frappe.set_user("kho@clothshop.local")
		res = get_warehouse_dashboard(preset="last_30", page=1, page_size=10)
		self.assertIn("kpis", res)
		self.assertGreater(res["kpis"]["total_qty"], 0)
		self.assertGreaterEqual(len(res["by_warehouse"]), 4)  # Kho tổng + 3 chi nhánh
		self.assertEqual(len(res["in_out_trend"]["labels"]), 30)
		self.assertLessEqual(len(res["alerts_table"]["items"]), 10)
		self.assertGreater(len(res["purchase_orders"]), 0)
		self.assertGreater(len(res["transfer_requests"]), 0)

		for blocked in ("banhang@clothshop.local", "quanly@clothshop.local"):
			frappe.set_user(blocked)
			with self.assertRaises(frappe.PermissionError):
				get_warehouse_dashboard(preset="last_30")

	def test_store_manager_strict_branch_scope_target_and_replenishment(self):
		frappe.set_user("quanly@clothshop.local")
		res = get_store_manager_dashboard(preset="last_30")
		self.assertEqual(len(res["scope_stores"]), 1)
		self.assertEqual(res["selected_store"]["name"], "ClothShop Quận 1")
		self.assertGreaterEqual(res["kpis"]["total_orders"], 0)

		# Chặn xem chi nhánh ngoài phạm vi
		with self.assertRaises(frappe.PermissionError):
			get_store_manager_dashboard(preset="last_30", store="ClothShop Hải Châu")
		with self.assertRaises(frappe.PermissionError):
			update_store_target("ClothShop Hải Châu", 100000000)

		# Cập nhật mục tiêu chi nhánh được phân quyền
		upd = update_store_target("ClothShop Quận 1", 150000000)
		self.assertEqual(upd["monthly_target"], 150000000)
		res_after = get_store_manager_dashboard(preset="last_30")
		self.assertEqual(res_after["kpis"]["monthly_target"], 150000000)
		if res_after["kpis"]["net_revenue"] > 0:
			self.assertIsNotNone(res_after["kpis"]["target_achievement_pct"])

		# Tạo yêu cầu bổ sung hàng -> tự đồng bộ lên Warehouse Dashboard
		item_code = res_after["quick_items"][0]["name"]
		mr_res = create_store_replenishment_request(
			"ClothShop Quận 1", items=[{"item_code": item_code, "qty": 6}], note="Test bổ sung Q1"
		)
		self.assertTrue(frappe.db.exists("Material Request", mr_res["name"]))

		frappe.set_user("kho@clothshop.local")
		wh_dash = get_warehouse_dashboard(preset="last_30")
		self.assertIn(mr_res["name"], [t["name"] for t in wh_dash["transfer_requests"]])

		# Kho không được xem Dashboard Điểm bán lẻ
		with self.assertRaises(frappe.PermissionError):
			get_store_manager_dashboard(preset="last_30")

	def test_sales_dashboard_scope_filters_and_customer_history(self):
		frappe.set_user("banhang@clothshop.local")
		sd = get_sales_dashboard(preset="last_30", page=1, page_size=10)
		self.assertEqual(len(sd["filter_options"]["stores"]), 1)
		self.assertEqual(sd["filter_options"]["stores"][0]["value"], "ClothShop Quận 1")
		self.assertIn("kpis", sd)
		self.assertIn("promotions", sd)
		self.assertGreater(len(sd["promotions"]["pricing_rules"]), 0)
		self.assertLessEqual(len(sd["orders"]["items"]), 10)

		# Chặn nhân viên bán hàng xem chi nhánh khác
		with self.assertRaises(frappe.PermissionError):
			get_sales_dashboard(preset="last_30", store="ClothShop Cầu Giấy")

		if sd["customers"]:
			hist = get_customer_purchase_history(sd["customers"][0]["name"])
			self.assertIn("history", hist)

		# Admin xem toàn hệ thống và lọc từng chi nhánh
		frappe.set_user("Administrator")
		adm_sd = get_sales_dashboard(preset="last_30")
		self.assertEqual(len(adm_sd["filter_options"]["stores"]), 3)
		self.assertGreaterEqual(adm_sd["kpis"]["total_orders"], sd["kpis"]["total_orders"])

		# Kho không được xem Dashboard Bán hàng
		frappe.set_user("kho@clothshop.local")
		with self.assertRaises(frappe.PermissionError):
			get_sales_dashboard(preset="last_30")
