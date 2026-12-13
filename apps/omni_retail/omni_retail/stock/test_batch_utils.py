from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import frappe
from frappe.tests.utils import FrappeTestCase

from omni_retail.stock.batch_utils import assign_batches_before_purchase_receipt_submit


class TestBatchUtils(FrappeTestCase):
	def test_purchase_receipt_assigns_named_batch_to_each_batch_tracked_sku(self):
		doc = SimpleNamespace(
			name="PRE-TEST-1",
			posting_date="2026-12-11",
			set_warehouse="CENTRAL",
			items=[frappe._dict(item_code="SKU-A", warehouse="CENTRAL", batch_no=None)],
		)
		batch = MagicMock()
		batch.name = "BATCH-SKU-A-20261211-001"
		with (
			patch("frappe.get_cached_value", return_value=1),
			patch("omni_retail.stock.batch_utils._new_batch_id", return_value="BATCH-SKU-A-20261211-001"),
			patch("frappe.get_doc", return_value=batch),
		):
			assign_batches_before_purchase_receipt_submit(doc)
		self.assertEqual(doc.items[0].batch_no, "BATCH-SKU-A-20261211-001")
		batch.insert.assert_called_once_with(ignore_permissions=True)
