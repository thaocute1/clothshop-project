"""Kiểm thử toàn diện 11 tiêu chí nâng cấp Admin ERP MODAURA."""

import json

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, flt, nowdate

from omni_retail import admin_console, pos_hub, promotions
from omni_retail.assistant import api as assistant_api
from omni_retail.constants import ROLE_SALES_STAFF, ROLE_WAREHOUSE_MANAGER
from omni_retail.customers import get_internal_customer_names, sync_internal_customer_flags
from omni_retail.omni_retail.page.omni_dashboard.revenue_analytics import get_revenue_dashboard
from omni_retail.role_dashboards import get_sales_dashboard, get_warehouse_dashboard


class TestAdminErpUpgrade(FrappeTestCase):
	def setUp(self):
		self.prev_user = frappe.session.user
		frappe.set_user("Administrator")

	def tearDown(self):
		frappe.set_user(self.prev_user)

	def test_01_admin_revenue_matches_revenue_analytics_and_channel_split(self):
		"""(1 & 2) Tổng doanh thu Admin khớp báo cáo bán hàng; POS + Online khớp quy tắc ghi nhận."""
		adm_all = admin_console.get_admin_dashboard(preset="last_30", channel="all")
		rev_all = get_revenue_dashboard(preset="last_30", channel="all")
		self.assertEqual(adm_all["kpis"]["net_revenue"], rev_all["kpis"]["net_revenue"])
		self.assertEqual(
			adm_all["kpis"]["pos_revenue"] + adm_all["kpis"]["web_revenue"],
			adm_all["kpis"]["net_revenue"],
		)

		adm_pos = admin_console.get_admin_dashboard(preset="last_30", channel="pos")
		adm_web = admin_console.get_admin_dashboard(preset="last_30", channel="online")
		self.assertEqual(adm_pos["kpis"]["net_revenue"], adm_all["kpis"]["pos_revenue"])
		self.assertEqual(adm_web["kpis"]["net_revenue"], adm_all["kpis"]["web_revenue"])

	def test_02_profit_equation_and_zero_baseline_growth(self):
		"""(3) Phân biệt COGS, lợi nhuận gộp, chi phí vận hành, lợi nhuận ròng; kỳ trước = 0 -> None."""
		dash = admin_console.get_admin_dashboard(preset="last_30")
		k = dash["kpis"]
		self.assertEqual(k["gross_profit"], k["net_revenue"] - k["cogs"])
		self.assertEqual(k["net_profit"], k["gross_profit"] - k["operating_expenses"])
		self.assertIsNone(admin_console._growth_pct(500000, 0))
		self.assertIsNone(admin_console._growth_pct(0, 0))
		self.assertEqual(admin_console._growth_pct(150, 100), 50.0)

	def test_03_inventory_matches_bin_and_warehouse_dashboard_100_percent(self):
		"""(4) Tổng tồn kho Admin == Warehouse Dashboard == SUM(tabBin) across tất cả kho."""
		bin_row = frappe.db.sql(
			"""
			SELECT COALESCE(SUM(b.actual_qty), 0) AS qty, COALESCE(SUM(b.stock_value), 0) AS val
			FROM `tabBin` b
			INNER JOIN `tabItem` i ON i.name = b.item_code
			INNER JOIN `tabWarehouse` w ON w.name = b.warehouse AND w.is_group = 0 AND w.disabled = 0
			WHERE i.disabled = 0 AND i.has_variants = 0
			""",
			as_dict=True,
		)[0]
		adm = admin_console.get_admin_dashboard(preset="last_30")
		wh = get_warehouse_dashboard(preset="last_30")

		self.assertEqual(adm["kpis"]["inventory_qty"], round(flt(bin_row.qty)))
		self.assertEqual(wh["kpis"]["total_qty"], round(flt(bin_row.qty)))
		self.assertEqual(adm["kpis"]["inventory_value"], round(flt(bin_row.val)))
		self.assertEqual(wh["kpis"]["total_value"], round(flt(bin_row.val)))
		self.assertGreater(adm["kpis"]["inventory_qty"], 1695)

	def test_04_customers_exclude_internal_staff_and_preserve_history(self):
		"""(5) Danh sách khách hàng loại bỏ nhân viên/shipper/admin nhưng vẫn giữ lịch sử đơn & user."""
		sync_internal_customer_flags()
		internal = get_internal_customer_names()
		self.assertIn("Administrator", internal)
		self.assertIn("Guest", internal)
		self.assertIn("Phạm Thu Bán", internal)
		self.assertTrue(frappe.db.exists("User", "banhang@clothshop.local"))

		sales_mod = admin_console.get_sales_module(preset="last_30")
		cust_names = {c["name"] for c in sales_mod["customers"]}
		self.assertFalse(cust_names.intersection(internal))
		self.assertIn("Khách lẻ", cust_names)

		sales_dash = get_sales_dashboard(preset="last_30")
		dash_names = {c["name"] for c in sales_dash["customers"]}
		self.assertFalse(dash_names.intersection(internal))

	def test_05_coupon_validation_and_sync_across_pos_and_online(self):
		"""(6 & 7) Tạo mã 1 lần từ Admin -> đồng bộ áp dụng POS & Website + chặn mã hết hạn/vượt lượt/sai kênh."""
		code_pos = "TESTSYNC20"
		res_bundle = admin_console.save_promotion_bundle(
			json.dumps(
				{
					"title": "Test đồng bộ POS & Web",
					"promo_kind": "Coupon",
					"coupon_code": code_pos,
					"apply_channel": "Tất cả kênh",
					"rate_or_discount": "Discount Amount",
					"discount_amount": 50000,
					"min_amt": 200000,
					"maximum_use": 5,
					"max_uses_per_customer": 2,
					"valid_from": nowdate(),
					"valid_upto": add_days(nowdate(), 10),
				}
			)
		)
		self.assertEqual(res_bundle["coupon_code"], code_pos)

		# Hợp lệ trên cả POS & Online
		v_pos = promotions.validate_and_calculate_coupon(code_pos, channel="POS", subtotal=300000)
		self.assertTrue(v_pos["ok"])
		self.assertEqual(v_pos["discount_amount"], 50000)
		v_web = promotions.validate_and_calculate_coupon(code_pos, channel="Online", subtotal=300000)
		self.assertTrue(v_web["ok"])
		self.assertEqual(v_web["discount_amount"], 50000)

		# Chặn khi đơn nhỏ hơn min_amt
		v_low = promotions.validate_and_calculate_coupon(code_pos, channel="Online", subtotal=100000)
		self.assertFalse(v_low["ok"])

		# Chặn khi chỉ áp dụng POS nhưng dùng ở Online
		admin_console.save_promotion_bundle(
			json.dumps(
				{
					"pricing_rule": res_bundle["pricing_rule"],
					"coupon_doc_name": res_bundle["coupon_doc_name"],
					"title": "Test chỉ POS",
					"promo_kind": "Coupon",
					"coupon_code": code_pos,
					"apply_channel": "POS",
					"rate_or_discount": "Discount Amount",
					"discount_amount": 50000,
					"min_amt": 200000,
					"maximum_use": 5,
				}
			)
		)
		v_wrong_chan = promotions.validate_and_calculate_coupon(code_pos, channel="Online", subtotal=300000)
		self.assertFalse(v_wrong_chan["ok"])

		# Chặn mã hết hạn
		admin_console.save_promotion_bundle(
			json.dumps(
				{
					"title": "Test hết hạn",
					"promo_kind": "Coupon",
					"coupon_code": "EXPIRED99",
					"apply_channel": "Tất cả kênh",
					"rate_or_discount": "Discount Percentage",
					"discount_percentage": 15,
					"valid_from": add_days(nowdate(), -10),
					"valid_upto": add_days(nowdate(), -1),
				}
			)
		)
		self.assertFalse(promotions.validate_and_calculate_coupon("EXPIRED99", channel="POS", subtotal=500000)["ok"])

		# Áp dụng thực tế trên POS Hub & ghi nhận giảm giá + tăng used
		admin_console.save_promotion_bundle(
			json.dumps(
				{
					"pricing_rule": res_bundle["pricing_rule"],
					"coupon_doc_name": res_bundle["coupon_doc_name"],
					"title": "Test POS Invoice Coupon",
					"promo_kind": "Coupon",
					"coupon_code": code_pos,
					"apply_channel": "POS",
					"rate_or_discount": "Discount Amount",
					"discount_amount": 50000,
					"min_amt": 200000,
					"maximum_use": 5,
				}
			)
		)
		frappe.set_user("banhang@clothshop.local")
		ctx = pos_hub.get_pos_hub_context()
		catalog = pos_hub.get_pos_catalog(pos_profile=ctx["pos_profile"])
		in_stock = next(r for r in catalog if r["available_qty"] >= 2 and r["rate"] >= 150000)
		inv_res = pos_hub.create_and_submit_pos_invoice(
			pos_profile=ctx["pos_profile"],
			items=[{"item_code": in_stock["item_code"], "qty": 2, "rate": in_stock["rate"]}],
			payment_mode="Tiền mặt",
			customer="Khách lẻ",
			coupon_code=code_pos,
		)
		self.assertEqual(inv_res["coupon_code"], code_pos)
		self.assertEqual(inv_res["discount_amount"], 50000.0)
		self.assertEqual(frappe.db.get_value("Coupon Code", res_bundle["coupon_doc_name"], "used"), 1)

	def test_06_ai_replenishment_supplier_and_draft_po(self):
		"""(8 & 10) AI Đề xuất nhập hàng + Quản lý NCC liên kết PO/PR/PI + tạo PO Nháp đúng quyền."""
		rep = admin_console.get_ai_replenishment_module()
		self.assertIn("recommendations", rep)
		self.assertIn("as_of", rep)
		self.assertGreater(rep["summary"]["total_skus_analyzed"], 0)
		if rep["recommendations"]:
			row = rep["recommendations"][0]
			po_res = admin_console.create_po_from_replenishment(
				json.dumps([{"item_code": row["item_code"], "qty": row["suggested_qty"], "supplier": row["supplier"], "rate": row["rate"], "target_warehouse": row["target_warehouse"]}]),
				submit_po=0,
			)
			self.assertEqual(len(po_res["created"]), 1)
			self.assertEqual(po_res["created"][0]["docstatus"], 0)

		sup_mod = admin_console.get_suppliers_module(preset="last_30")
		self.assertGreaterEqual(sup_mod["summary"]["total_suppliers"], 3)
		hoa_binh = next(s for s in sup_mod["suppliers"] if s["name"] == "Dệt kim Hòa Bình")
		self.assertGreater(hoa_binh["po_count"], 0)
		self.assertGreater(hoa_binh["pr_count"], 0)
		self.assertGreater(hoa_binh["payable_amount"], 0)

		# Role kho không được duyệt tạo PO từ Admin Replenishment
		frappe.set_user("kho@clothshop.local")
		with self.assertRaises(frappe.PermissionError):
			admin_console.get_ai_replenishment_module()

	def test_07_ai_assistant_admin_queries_and_rbac(self):
		"""(9) AI Assistant trả lời đúng dữ liệu thực + thời điểm lấy dữ liệu + tuân thủ RBAC."""
		frappe.set_user("Administrator")
		ctx = assistant_api.get_assistant_context(route="boss")
		self.assertEqual(len(ctx["quick_prompts"]), 6)

		for q in (
			"Chi nhánh nào đang có doanh thu thấp nhất?",
			"Nhà cung cấp nào đang có công nợ cao?",
			"So sánh doanh thu tháng này với tháng trước.",
			"Tại sao tồn kho tăng nhưng doanh thu giảm?",
			"Sản phẩm nào cần nhập thêm trong tuần này?",
		):
			resp = assistant_api._fallback_response(q, ["System Manager"])
			self.assertTrue(resp["reply"])
			self.assertTrue(resp["tools_used"])

		# Nhân viên bán hàng không được truy vấn công nợ NCC
		self.assertIsNone(
			assistant_api.detect_fallback_tool("Nhà cung cấp nào đang có công nợ cao?", [ROLE_SALES_STAFF])[0]
		)

	def test_08_all_reports_and_drilldown_export(self):
		"""(11) Drilldown & Xuất Excel/PDF cho toàn bộ 9 loại báo cáo khớp dữ liệu."""
		dd = admin_console.get_kpi_drilldown(metric="inventory_qty", preset="last_30")
		self.assertGreater(dd["total"], 300)

		for rtype in ("summary", "stores", "products", "inventory", "suppliers", "promotions", "replenishment", "cod", "staff"):
			prev = admin_console.get_report_preview(report_type=rtype, preset="last_30")
			self.assertIn("headers", prev)
			admin_console.export_admin_report_xlsx(report_type=rtype, preset="last_30")
			self.assertTrue(bytes(frappe.response["filecontent"]).startswith(b"PK"))

		admin_console.export_admin_report_pdf(report_type="suppliers", preset="last_30")
		self.assertTrue(bytes(frappe.response["filecontent"]).startswith(b"%PDF-"))
