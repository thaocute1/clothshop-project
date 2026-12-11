"""Unit test cho điều kiện hủy đơn & trả hàng (BORIS / Online)."""

import unittest
from datetime import date

from omni_retail.constants import CANCELLED, DONE, PENDING, PROCESSING, SHIPPING
from omni_retail.omni_retail.doctype.return_request.return_request import (
	validate_cancel_eligibility,
	validate_return_eligibility,
)


class TestReturnAndCancelEligibility(unittest.TestCase):
	def test_return_allowed_within_window_for_done_order(self):
		ok, msg = validate_return_eligibility(DONE, date(2026, 12, 5), 7, today=date(2026, 12, 11))
		self.assertTrue(ok)
		self.assertEqual(msg, "")

	def test_return_blocked_after_window(self):
		ok, msg = validate_return_eligibility(DONE, date(2026, 12, 1), 7, today=date(2026, 12, 11))
		self.assertFalse(ok)
		self.assertIn("7 ngày", msg)

	def test_return_blocked_when_not_done(self):
		ok, _ = validate_return_eligibility(SHIPPING, date(2026, 12, 10), 7, today=date(2026, 12, 11))
		self.assertFalse(ok)

	def test_cancel_request_allowed_for_pending_and_processing_only(self):
		self.assertTrue(validate_cancel_eligibility(PENDING)[0])
		self.assertTrue(validate_cancel_eligibility(PROCESSING)[0])
		self.assertFalse(validate_cancel_eligibility(SHIPPING)[0])
		self.assertFalse(validate_cancel_eligibility(DONE)[0])
		self.assertFalse(validate_cancel_eligibility(CANCELLED)[0])


if __name__ == "__main__":
	unittest.main()
