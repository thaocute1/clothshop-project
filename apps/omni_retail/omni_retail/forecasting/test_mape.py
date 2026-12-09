from unittest.mock import MagicMock

import frappe
from frappe.tests.utils import FrappeTestCase

from omni_retail.forecasting.mape import _evaluate_plan, calculate_mape


class TestForecastMAPE(FrappeTestCase):
	def test_mape_compares_ai_and_baseline_and_skips_zero_actual(self):
		items = [
			frappe._dict(item_code="ITEM-A", baseline_forecast=8, ai_forecast=9),
			frappe._dict(item_code="ITEM-B", baseline_forecast=100, ai_forecast=0),
		]

		baseline_mape, ai_mape = calculate_mape(
			items, {"ITEM-A": 10, "ITEM-B": 0}
		)

		self.assertEqual(baseline_mape, 20)
		self.assertEqual(ai_mape, 10)

	def test_evaluation_persists_actuals_and_improvement_text(self):
		plan = MagicMock()
		plan.items = [
			frappe._dict(item_code="ITEM-A", baseline_forecast=8, ai_forecast=9),
			frappe._dict(item_code="ITEM-B", baseline_forecast=100, ai_forecast=0),
		]

		result = _evaluate_plan(plan, {"ITEM-A": 10, "ITEM-B": 0})

		self.assertEqual([row.actual_sold_qty for row in plan.items], [10, 0])
		self.assertEqual(result["baseline_mape"], 20)
		self.assertEqual(result["ai_mape"], 10)
		self.assertEqual(result["mape_improvement_text"], "AI giảm sai số từ 20.00% xuống 10.00%")
		plan.save.assert_called_once_with(ignore_permissions=True)

	def test_mape_is_empty_when_no_item_has_positive_actual_sales(self):
		items = [frappe._dict(item_code="ITEM-A", baseline_forecast=8, ai_forecast=9)]

		self.assertEqual(calculate_mape(items, {"ITEM-A": 0}), (None, None))
