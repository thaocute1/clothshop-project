import frappe
import unittest
from unittest.mock import MagicMock, patch

from omni_retail.omni_retail.page.omni_dashboard.omni_dashboard import (
	_require_dashboard_access,
	get_dashboard_data,
)
from omni_retail.constants import ROLE_SALES_STAFF, ROLE_STORE_MANAGER, ROLE_WAREHOUSE_MANAGER


class TestOmniDashboard(unittest.TestCase):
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
