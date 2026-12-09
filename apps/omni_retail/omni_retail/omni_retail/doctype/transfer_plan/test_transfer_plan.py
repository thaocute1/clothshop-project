from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import frappe
from frappe.tests.utils import FrappeTestCase

from omni_retail.omni_retail.doctype.transfer_plan.transfer_plan import (
	TransferPlan,
	build_transfer_rows,
	create_transfer_plan,
)


class TestTransferPlan(FrappeTestCase):
	def test_pos_sales_create_store_transfer_plan_and_submit_material_transfer(self):
		stores = [
			frappe._dict(
				name="TP-RETAIL-STORE",
				store_name="Test Store",
				warehouse="TP-STORE",
			)
		]
		bins = [
			frappe._dict(item_code="TP-ITEM", warehouse="TP-CENTRAL", actual_qty=10),
			frappe._dict(item_code="TP-ITEM", warehouse="TP-STORE", actual_qty=5),
		]
		plan_doc = MagicMock()
		plan_doc.name = "TRF-2026-00001"
		stock_entry = MagicMock()
		stock_entry.name = "MAT-STE-TEST"

		with (
			patch("frappe.get_roles", return_value=["Quản lý kho"]),
			patch(
				"frappe.get_single",
				return_value=frappe._dict(
					central_warehouse="TP-CENTRAL",
					history_weeks=2,
					cover_days=7,
				),
			),
			patch("frappe.get_all", side_effect=[stores, bins]) as get_all,
			patch(
				"omni_retail.omni_retail.doctype.transfer_plan.transfer_plan.data.store_sales_by_warehouse",
				return_value={("TP-ITEM", "TP-STORE"): 28},
			) as store_sales,
			patch("frappe.defaults.get_global_default", return_value="TP-COMPANY"),
			patch("frappe.get_doc", side_effect=[plan_doc, stock_entry]) as get_doc,
		):
			plan_name = create_transfer_plan()

			plan_values = get_doc.call_args_list[0].args[0]
			submitted_plan = SimpleNamespace(**plan_values)
			submitted_plan.items = [frappe._dict(row) for row in plan_values["items"]]
			TransferPlan.on_submit(submitted_plan)

		self.assertEqual(plan_name, plan_doc.name)
		plan_doc.insert.assert_called_once_with(ignore_permissions=True)
		store_sales.assert_called_once_with(
			plan_values["history_from"], plan_values["history_to"]
		)
		self.assertEqual(
			plan_values["items"],
			[
				{
					"item_code": "TP-ITEM",
					"from_warehouse": "TP-CENTRAL",
					"to_warehouse": "TP-STORE",
					"current_qty": 5,
					"target_qty": 14,
					"suggested_qty": 9,
					"transfer_qty": 9,
				}
			],
		)
		self.assertEqual(
			get_doc.call_args_list[1].args[0]["stock_entry_type"],
			"Material Transfer",
		)
		self.assertEqual(
			get_doc.call_args_list[1].args[0]["items"],
			[
				{
					"item_code": "TP-ITEM",
					"qty": 9,
					"s_warehouse": "TP-CENTRAL",
					"t_warehouse": "TP-STORE",
				}
			],
		)
		stock_entry.insert.assert_called_once_with()
		stock_entry.submit.assert_called_once_with()
		self.assertEqual(submitted_plan.stock_entry, stock_entry.name)
		self.assertEqual(get_all.call_count, 2)

	def test_submit_creates_and_submits_material_transfer_stock_entry(self):
		doc = frappe.new_doc("Transfer Plan")
		doc.central_warehouse = "TP-CENTRAL"
		doc.company = "TP-COMPANY"
		doc.posting_date = "2026-12-03"
		doc.append(
			"items",
			{
				"item_code": "TP-ITEM",
				"from_warehouse": "TP-CENTRAL",
				"to_warehouse": "TP-STORE",
				"transfer_qty": 4,
			},
		)
		stock_entry = MagicMock()
		stock_entry.name = "MAT-STE-TEST"

		with patch("frappe.get_doc", return_value=stock_entry) as get_doc:
			doc.on_submit()

		values = get_doc.call_args.args[0]
		self.assertEqual(values["stock_entry_type"], "Material Transfer")
		self.assertEqual(values["company"], "TP-COMPANY")
		self.assertEqual(
			values["items"],
			[
				{
					"item_code": "TP-ITEM",
					"qty": 4,
					"s_warehouse": "TP-CENTRAL",
					"t_warehouse": "TP-STORE",
				}
			],
		)
		stock_entry.insert.assert_called_once_with()
		stock_entry.submit.assert_called_once_with()
		self.assertEqual(doc.stock_entry, stock_entry.name)

	def test_transfer_plan_and_child_metadata(self):
		parent_meta = frappe.get_meta("Transfer Plan")
		child_meta = frappe.get_meta("Transfer Plan Item")

		self.assertTrue(parent_meta.is_submittable)
		self.assertEqual(parent_meta.autoname, "format:TRF-{YYYY}-{#####}")
		self.assertTrue(child_meta.istable)

	def test_target_quantity_uses_average_sales_and_caps_transfer_to_central_stock(self):
		stores = [frappe._dict(warehouse="TP-STORE")]
		sales = {("TP-ITEM", "TP-STORE"): 28}
		store_stock = {("TP-ITEM", "TP-STORE"): 5}
		central_stock = {"TP-ITEM": 6}

		rows = build_transfer_rows(
			stores,
			sales,
			store_stock,
			central_stock,
			"TP-CENTRAL",
			coverage_days=7,
			history_days=14,
		)

		self.assertEqual(len(rows), 1)
		self.assertEqual(rows[0]["target_qty"], 14)
		self.assertEqual(rows[0]["suggested_qty"], 9)
		self.assertEqual(rows[0]["transfer_qty"], 6)
