import frappe
import unittest
from unittest.mock import MagicMock, patch

from omni_retail.omni_retail.page.omni_dashboard.omni_dashboard import (
	_require_dashboard_access,
	get_dashboard_data,
	get_dashboard_home_data,
)
from omni_retail.omni_retail.page.omni_dashboard.revenue_analytics import (
	_compute_period_metrics,
	_require_dashboard_access as require_rev_access,
	get_revenue_dashboard,
)
from omni_retail.constants import ROLE_SALES_STAFF, ROLE_SHIPPER, ROLE_STORE_MANAGER, ROLE_WAREHOUSE_MANAGER
from omni_retail.permissions import on_session_creation, resolve_home_page_for_roles


class TestOmniDashboard(unittest.TestCase):
	def test_home_data_uses_permission_checked_sales_orders_and_transfer_plans(self):
		frappe_mock = MagicMock()
		frappe_mock.get_roles.return_value = ["System Manager"]
		frappe_mock.has_permission.return_value = True
		order = frappe._dict(name="SO-001", customer_name="Customer", grand_total=125000)
		plan = frappe._dict(name="TRF-001", central_warehouse="Central", posting_date="2026-12-07", modified="2026-12-07 10:00:00", stock_entry=None, docstatus=0)
		frappe_mock.get_list.side_effect = [[order], [plan]]
		frappe_mock.get_all.side_effect = [
			[frappe._dict(parent="TRF-001", from_warehouse="Central", to_warehouse="Store", item_code="ITEM-1")],
			[frappe._dict(name="Central", warehouse_name="Kho tổng"), frappe._dict(name="Store", warehouse_name="Cửa hàng 1")],
		]
		frappe_mock._dict.side_effect = frappe._dict

		with patch("omni_retail.omni_retail.page.omni_dashboard.omni_dashboard.frappe", frappe_mock):
			result = get_dashboard_home_data.__wrapped__()

		self.assertEqual(result["recent_orders"][0].name, "SO-001")
		self.assertEqual(result["transfer_plans"][0].item_count, 1)
		self.assertEqual(result["transfer_plans"][0].route_label, "Kho tổng → Cửa hàng 1")
		self.assertTrue(result["can_view_transfer_plans"])

	def test_home_data_hides_transfer_records_when_user_lacks_permission(self):
		frappe_mock = MagicMock()
		frappe_mock.get_roles.return_value = ["Quản lý điểm bán lẻ"]
		frappe_mock.get_list.return_value = []
		frappe_mock.has_permission.return_value = False
		with patch("omni_retail.omni_retail.page.omni_dashboard.omni_dashboard.frappe", frappe_mock):
			result = get_dashboard_home_data.__wrapped__()
		self.assertFalse(result["can_view_transfer_plans"])
		self.assertEqual(result["transfer_plans"], [])
		frappe_mock.get_all.assert_not_called()

	def test_dashboard_access_is_limited_to_system_and_store_managers(self):
		for role in (ROLE_SALES_STAFF, ROLE_WAREHOUSE_MANAGER):
			with self.subTest(role=role), patch(
				"omni_retail.omni_retail.page.omni_dashboard.omni_dashboard.frappe.get_roles",
				return_value=[role],
			), patch(
				"omni_retail.omni_retail.page.omni_dashboard.omni_dashboard.frappe.throw",
				side_effect=lambda message, exc: (_ for _ in ()).throw(exc(message)),
			):
				with self.assertRaises(frappe.PermissionError):
					_require_dashboard_access()

		for role in ("System Manager", ROLE_STORE_MANAGER):
			with self.subTest(role=role), patch(
				"omni_retail.omni_retail.page.omni_dashboard.omni_dashboard.frappe.get_roles",
				return_value=[role],
			):
				_require_dashboard_access()

	def test_store_summary_combines_channels_and_subtracts_returns(self):
		frappe_mock = MagicMock()
		frappe_mock.get_roles.return_value = ["System Manager"]
		frappe_mock.get_all.return_value = [frappe._dict(name="shop-a", store_name="Shop A")]
		frappe_mock._dict.side_effect = frappe._dict
		def sql_result(query, *args, **kwargs):
			if "GROUP BY rs.name, sales.posting_date, sales.channel" in query:
				self.assertIn("si.return_against", query)
				self.assertIn("EXISTS", query)
				return [frappe._dict(store=store, posting_date="2026-12-07", channel=channel, revenue=value)
					for store, channel, value in [("shop-a", "POS", 100), ("shop-a", "Web", 80),
						("shop-a", "Web", -20), ("__unassigned__", "Web", 30)]]
			return []
		frappe_mock.db.sql.side_effect = sql_result
		with patch("omni_retail.omni_retail.page.omni_dashboard.omni_dashboard.frappe", frappe_mock), patch("omni_retail.omni_retail.page.omni_dashboard.omni_dashboard.nowdate", return_value="2026-12-07"):
			result = get_dashboard_data.__wrapped__()
		summary = result["charts"]["store_revenue_summary"]
		self.assertEqual((summary[0]["pos"], summary[0]["web"], summary[0]["total"]), (100, 60, 160))
		self.assertEqual(summary[1]["total"], 30)
		self.assertEqual(result["charts"]["revenue_by_store"]["datasets"][0]["values"][-1], 160)

	def test_empty_data_returns_zero_metrics_without_dividing_by_zero(self):
		frappe_mock = MagicMock()
		frappe_mock.get_roles.return_value = ["System Manager"]
		frappe_mock.get_all.return_value = []
		frappe_mock.db.sql.return_value = []
		frappe_mock._dict.side_effect = frappe._dict

		with (
			patch("omni_retail.omni_retail.page.omni_dashboard.omni_dashboard.frappe", frappe_mock),
			patch("omni_retail.omni_retail.page.omni_dashboard.omni_dashboard.nowdate", return_value="2026-12-07"),
		):
			result = get_dashboard_data.__wrapped__()

		self.assertEqual(result["kpis"]["revenue_today"], 0)
		self.assertEqual(result["kpis"]["revenue_week"], 0)
		self.assertEqual(result["kpis"]["first_delivery_rate"], 0)
		self.assertIsNone(result["kpis"]["average_processing_minutes"])
		self.assertEqual(result["kpis"]["cod_held"], 0)
		self.assertEqual(len(result["charts"]["revenue_by_channel"]["labels"]), 7)
		self.assertEqual(result["charts"]["orders_by_status"]["values"], [])
		self.assertEqual(result["charts"]["top_items"]["by_quantity"]["values"], [])

	def test_first_delivery_rate_uses_all_dispatched_orders(self):
		delivery_query = {}
		frappe_mock = MagicMock()
		frappe_mock.get_roles.return_value = ["System Manager"]
		frappe_mock.get_all.return_value = []
		frappe_mock._dict.side_effect = frappe._dict

		def sql_result(query, *args, **kwargs):
			if "AS dispatched_orders" in query:
				delivery_query["sql"] = query
				delivery_query["params"] = args[0]
				return [{"dispatched_orders": 10, "first_attempt_orders": 4}]
			return []

		frappe_mock.db.sql.side_effect = sql_result
		with (
			patch("omni_retail.omni_retail.page.omni_dashboard.omni_dashboard.frappe", frappe_mock),
			patch("omni_retail.omni_retail.page.omni_dashboard.omni_dashboard.nowdate", return_value="2026-12-07"),
		):
			result = get_dashboard_data.__wrapped__()

		self.assertEqual(result["kpis"]["first_delivery_rate"], 40.0)
		self.assertIn("so.omni_status IN (%(done)s, %(failed)s)", delivery_query["sql"])
		self.assertIn("so.omni_status = %(done)s AND NOT EXISTS", delivery_query["sql"])
		self.assertEqual(
			delivery_query["params"],
			{"done": "Thành công", "failed": "Giao thất bại"},
		)

	def test_revenue_analytics_blocks_banhang_and_kho(self):
		prev_user = frappe.session.user
		frappe.local.session = frappe._dict(user="banhang@clothshop.local")
		try:
			for role in (ROLE_SALES_STAFF, ROLE_WAREHOUSE_MANAGER):
				with self.subTest(role=role), patch(
					"omni_retail.omni_retail.page.omni_dashboard.revenue_analytics.frappe.get_roles",
					return_value=[role],
				), patch(
					"omni_retail.omni_retail.page.omni_dashboard.revenue_analytics.frappe.throw",
					side_effect=lambda message, exc: (_ for _ in ()).throw(exc(message)),
				):
					with self.assertRaises(frappe.PermissionError):
						require_rev_access()

			for role in ("System Manager", ROLE_STORE_MANAGER):
				with self.subTest(role=role), patch(
					"omni_retail.omni_retail.page.omni_dashboard.revenue_analytics.frappe.get_roles",
					return_value=[role],
				):
					require_rev_access()
		finally:
			frappe.local.session = frappe._dict(user=prev_user)

	def test_accrual_equation_separates_gross_deductions_net_and_profit(self):
		lines = [
			frappe._dict(is_return=0, net_amount=1000000, cogs=600000),
			frappe._dict(is_return=1, net_amount=-250000, cogs=-150000),
		]
		inv_meta = {
			("POS Invoice", "PI-1"): {
				"inv_net_total": 1000000,
				"filtered_net_sum": 1000000,
				"inv_collected": 1000000,
				"inv_outstanding": 0,
				"is_return": 0,
			},
			("Sales Invoice", "SI-RET-1"): {
				"inv_net_total": -250000,
				"filtered_net_sum": -250000,
				"inv_collected": 0,
				"inv_outstanding": 0,
				"is_return": 1,
			},
		}
		with patch("omni_retail.omni_retail.page.omni_dashboard.revenue_analytics.frappe.db.sql", return_value=[]):
			m = _compute_period_metrics(lines, inv_meta, "2026-12-01", "2026-12-16")

		self.assertEqual(m["gross_revenue"], 1000000)
		self.assertEqual(m["sales_deductions"], 250000)
		self.assertEqual(m["net_revenue"], 750000)
		self.assertEqual(m["cogs"], 450000)
		self.assertEqual(m["gross_profit"], 300000)

	def test_revenue_dashboard_returns_cashflow_blocks_and_daily_reconciliation(self):
		prev_user = frappe.session.user
		frappe.local.session = frappe._dict(user="quanly@clothshop.local")
		try:
			with patch(
				"omni_retail.omni_retail.page.omni_dashboard.revenue_analytics.frappe.get_roles",
				return_value=[ROLE_STORE_MANAGER],
			):
				res = get_revenue_dashboard.__wrapped__(preset="last_30")
		finally:
			frappe.local.session = frappe._dict(user=prev_user)

		self.assertIn("accrual_summary", res)
		self.assertEqual(
			res["accrual_summary"]["net_revenue"],
			res["accrual_summary"]["gross_revenue"] - res["accrual_summary"]["sales_deductions"],
		)
		self.assertEqual(
			res["accrual_summary"]["gross_profit"],
			res["accrual_summary"]["net_revenue"] - res["accrual_summary"]["cogs"],
		)

		cf = res["cod_cashflow"]["today"]
		for key in (
			"pos_collected",
			"payos_online_collected",
			"cod_remitted_confirmed",
			"boris_refund_paid",
			"receivable_total",
			"net_cash_flow",
		):
			self.assertIn(key, cf)
		self.assertEqual(
			cf["net_cash_flow"],
			cf["pos_collected"] + cf["payos_online_collected"] + cf["cod_remitted_confirmed"] - cf["boris_refund_paid"],
		)
		self.assertIn("daily_reconciliation", res)
		self.assertEqual(len(res["daily_reconciliation"]["pos_closings"]), 3)

	def test_role_based_login_redirection(self):
		self.assertEqual(
			resolve_home_page_for_roles("quanly@clothshop.local", [ROLE_STORE_MANAGER, "Sales Manager"]),
			"/boss",
		)
		self.assertEqual(
			resolve_home_page_for_roles("banhang@clothshop.local", [ROLE_SALES_STAFF, "Sales User"]),
			"/pos-hub",
		)
		self.assertEqual(
			resolve_home_page_for_roles("shipper@clothshop.local", [ROLE_SHIPPER]),
			"/shipper",
		)
		self.assertEqual(
			resolve_home_page_for_roles("kho@clothshop.local", [ROLE_WAREHOUSE_MANAGER, "Stock Manager"]),
			"/warehouse-hub",
		)
		self.assertEqual(
			resolve_home_page_for_roles("Administrator", ["System Manager"]),
			"/boss",
		)

		# Kiểm tra hook on_session_creation + enforce_login_home_page giữ nguyên home_page sau set_user_info
		from omni_retail.permissions import enforce_login_home_page

		class DummyLoginManager:
			__slots__ = ("user",)

			def __init__(self, user):
				self.user = user

			def set_user_info(self, resume=False):
				frappe.local.response["home_page"] = "/app"

		lm = DummyLoginManager("banhang@clothshop.local")
		with patch("omni_retail.permissions.frappe.get_roles", return_value=[ROLE_SALES_STAFF]):
			on_session_creation(lm)
			lm.set_user_info(resume=False)
			enforce_login_home_page()
		self.assertEqual(frappe.local.response.get("home_page"), "/pos-hub")
