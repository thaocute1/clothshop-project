from types import SimpleNamespace

import frappe
from frappe.tests.utils import FrappeTestCase

from omni_retail.forecasting.baseline import suggest_order_qty
from omni_retail.omni_retail.doctype.purchase_plan.purchase_plan import PurchasePlan


class TestOrderQuantity(FrappeTestCase):
	def test_excess_stock_never_triggers_minimum_order(self):
		qty = suggest_order_qty(
			daily_forecast=1,
			lead_time_days=7,
			cover_days=30,
			safety_days=7,
			stock=1000,
			on_order=100,
			min_order_qty=50,
			multiple=5,
		)
		self.assertEqual(qty, 0)

	def test_positive_need_rounds_up_to_pack_multiple(self):
		qty = suggest_order_qty(
			daily_forecast=1,
			lead_time_days=7,
			cover_days=30,
			safety_days=7,
			stock=30,
			on_order=0,
			multiple=5,
		)
		self.assertEqual(qty, 15)

	def test_plan_validation_zeros_suggestion_and_approval_when_in_surplus(self):
		plan = SimpleNamespace(
			items=[
				frappe._dict(
					net_requirement=-12,
					suggested_qty=50,
					approved_qty=50,
					moq_step=5,
					rate=100,
				)
			],
		total_amount=0,
		)
		PurchasePlan.validate(plan)
		self.assertEqual(plan.items[0]["suggested_qty"], 0)
		self.assertEqual(plan.items[0]["approved_qty"], 0)
