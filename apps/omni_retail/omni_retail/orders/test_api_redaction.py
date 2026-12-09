import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from omni_retail.orders.api import _order_card


class TestShipperOrderCard(unittest.TestCase):
	def test_available_order_card_hides_customer_and_payment_details(self):
		order = SimpleNamespace(
			name="SAL-ORD-2026-00001",
			omni_status="Sẵn sàng giao hàng",
			customer_name="Nguyễn Văn A",
			contact_mobile="0900000000",
			grand_total=500000,
			omni_payment_method="Thanh toán khi nhận hàng (COD)",
		)
		frappe_mock = MagicMock()
		frappe_mock.get_doc.return_value = order

		with patch("omni_retail.orders.api.frappe", frappe_mock):
			card = _order_card(order.name, include_details=False)

		self.assertEqual(
			card,
			{
				"name": "SAL-ORD-2026-00001",
				"status": "Sẵn sàng giao hàng",
				"customer_name": "Đơn giao hàng đang chờ nhận",
				"details_hidden": True,
			},
		)
