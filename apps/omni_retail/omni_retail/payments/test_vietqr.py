from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlparse

import frappe
from frappe.tests.utils import FrappeTestCase

from omni_retail.payments.vietqr import (
	get_vietqr_url,
	payment_webhook,
	simulate_payment_webhook,
)
from omni_retail.orders.service import confirm_payment
from omni_retail.orders.api import get_order_tracking
from omni_retail.orders.checkout import get_checkout_options
from omni_retail.setup.install import ensure_vietqr_settings


class TestVietQR(FrappeTestCase):
	def test_install_fills_only_empty_vietqr_settings(self):
		values = {
			"vietqr_bank_id": "VCB",
			"vietqr_account_no": "",
			"vietqr_account_name": " ",
		}
		settings = MagicMock()
		settings.get.side_effect = values.get
		settings.set.side_effect = values.__setitem__

		ensure_vietqr_settings(settings)

		self.assertEqual(
			values,
			{
				"vietqr_bank_id": "VCB",
				"vietqr_account_no": "0901234567",
				"vietqr_account_name": "CLOTHSHOP OMNI RETAIL",
			},
		)
		settings.save.assert_called_once_with(ignore_permissions=True)

	def test_checkout_options_reports_vietqr_configured_for_required_fields(self):
		settings = frappe._dict(
			vietqr_bank_id="MB",
			vietqr_account_no="0901234567",
			vietqr_account_name="CLOTHSHOP OMNI RETAIL",
			central_warehouse="Kho Trung tâm",
			pickup_expiry_days=5,
		)
		with (
			patch("omni_retail.orders.checkout._cart", return_value=frappe._dict()),
			patch("omni_retail.orders.checkout.settings", return_value=settings),
			patch("omni_retail.orders.checkout._shortages", return_value=[]),
			patch("frappe.get_all", return_value=[]),
		):
			result = get_checkout_options()

		self.assertTrue(result["vietqr_configured"])
		self.assertEqual(
			result["bank_transfer_info"],
			"Ngân hàng: MB · STK: 0901234567 · Chủ tài khoản: CLOTHSHOP OMNI RETAIL",
		)

	def test_checkout_options_requires_all_vietqr_fields(self):
		settings = frappe._dict(
			vietqr_bank_id="MB",
			vietqr_account_no="0901234567",
			vietqr_account_name=" ",
			central_warehouse="Kho Trung tâm",
			pickup_expiry_days=5,
		)
		with (
			patch("omni_retail.orders.checkout._cart", return_value=frappe._dict()),
			patch("omni_retail.orders.checkout.settings", return_value=settings),
			patch("omni_retail.orders.checkout._shortages", return_value=[]),
			patch("frappe.get_all", return_value=[]),
		):
			result = get_checkout_options()

		self.assertFalse(result["vietqr_configured"])
		self.assertIsNone(result["bank_transfer_info"])

	def test_get_vietqr_url_encodes_account_and_order_details(self):
		settings = frappe._dict(
			vietqr_bank_id="VCB",
			vietqr_account_no="0123456789",
			vietqr_account_name="CÔNG TY CLOTHSHOP",
		)
		with patch("frappe.get_cached_doc", return_value=settings):
			url = get_vietqr_url("SAL-ORD-2026-00002", 123456)

		parsed = urlparse(url)
		query = parse_qs(parsed.query)
		self.assertEqual(
			parsed.path,
			"/image/VCB-0123456789-compact2.png",
		)
		self.assertEqual(query["amount"], ["123456"])
		self.assertEqual(query["addInfo"], ["SAL-ORD-2026-00002"])
		self.assertEqual(query["accountName"], ["CÔNG TY CLOTHSHOP"])

	def test_webhook_rejects_invalid_api_key_with_401(self):
		settings = self._settings()
		request = frappe._dict(
			headers={"Authorization": "Apikey incorrect"},
			get_json=MagicMock(return_value={}),
		)
		with (
			patch("frappe.get_cached_doc", return_value=settings),
			patch.object(frappe, "request", request),
			patch.object(frappe.local, "response", frappe._dict()),
		):
			result = payment_webhook()
			status_code = frappe.local.response["http_status_code"]

		self.assertEqual(status_code, 401)
		self.assertEqual(result, {"status": "unauthorized"})

	def test_valid_webhook_confirms_matching_order_and_sufficient_amount(self):
		settings = self._settings()
		request = frappe._dict(
			headers={"Authorization": "Bearer test-secret"},
			get_json=MagicMock(
				return_value={
					"content": "Thanh toan don SAL-ORD-2026-00002",
					"transferAmount": 120000,
					"referenceCode": "BANK-TXN-1",
				}
			),
		)
		order = self._order()
		with (
			patch("frappe.get_cached_doc", return_value=settings),
			patch.object(frappe, "request", request),
			patch.object(frappe.db, "exists", return_value=True),
			patch("frappe.get_doc", return_value=order),
			patch("omni_retail.payments.vietqr.service.confirm_payment") as confirm,
		):
			result = payment_webhook()

		self.assertEqual(result["status"], "confirmed")
		self.assertEqual(result["sales_order"], order.name)
		confirm.assert_called_once_with(
			order.name,
			"BANK-TXN-1",
			system=True,
			source="Hệ thống (VietQR)",
		)

	def test_webhook_is_idempotent_for_confirmed_orders(self):
		settings = self._settings()
		request = frappe._dict(
			headers={"Authorization": "Apikey test-secret"},
			get_json=MagicMock(
				return_value={
					"description": "SAL-ORD-2026-00002",
					"amount": 120000,
				}
			),
		)
		order = self._order(omni_payment_confirmed=1)
		with (
			patch("frappe.get_cached_doc", return_value=settings),
			patch.object(frappe, "request", request),
			patch.object(frappe.db, "exists", return_value=True),
			patch("frappe.get_doc", return_value=order),
			patch("omni_retail.payments.vietqr.service.confirm_payment") as confirm,
		):
			result = payment_webhook()

		self.assertEqual(result, {"status": "already_confirmed"})
		confirm.assert_not_called()

	def test_simulation_confirms_only_for_administrator(self):
		order = self._order()
		with (
			patch.object(frappe, "session", frappe._dict(user="Administrator")),
			patch.object(frappe.db, "exists", return_value=True),
			patch("frappe.get_doc", return_value=order),
			patch("omni_retail.payments.vietqr.service.confirm_payment") as confirm,
		):
			result = simulate_payment_webhook(order.name)

		self.assertEqual(result["status"], "confirmed")
		self.assertEqual(result["received_amount"], order.grand_total)
		confirm.assert_called_once_with(
			order.name,
			f"DEMO-{order.name}",
			system=True,
			source="Administrator (Demo VietQR)",
		)

	def test_system_confirmation_keeps_current_status_and_writes_audit_log(self):
		order = self._order()
		with (
			patch("frappe.get_doc", return_value=order),
			patch.object(frappe.db, "set_value") as set_value,
			patch("omni_retail.orders.service.add_log") as add_log,
		):
			result = confirm_payment(
				order.name,
				"BANK-TXN-1",
				system=True,
				source="Hệ thống (VietQR)",
			)

		self.assertTrue(result["confirmed"])
		set_value.assert_called_once_with(
			"Sales Order",
			order.name,
			{"omni_payment_confirmed": 1, "omni_payment_reference": "BANK-TXN-1"},
		)
		add_log.assert_called_once_with(
			order.name,
			order.omni_status,
			order.omni_status,
			"Hệ thống (VietQR): Xác nhận đã nhận chuyển khoản (BANK-TXN-1)",
			actor="Guest",
			actor_name="Hệ thống (VietQR)",
		)

	def test_simulation_rejects_non_administrator(self):
		with patch.object(frappe, "session", frappe._dict(user="staff@example.test")):
			with self.assertRaises(frappe.PermissionError):
				simulate_payment_webhook("SAL-ORD-2026-00002")

	def test_settings_contain_vietqr_and_webhook_fields(self):
		meta = frappe.get_meta("Omni Retail Settings")
		for fieldname, fieldtype in (
			("vietqr_bank_id", "Data"),
			("vietqr_account_no", "Data"),
			("vietqr_account_name", "Data"),
			("webhook_api_key", "Password"),
		):
			self.assertEqual(meta.get_field(fieldname).fieldtype, fieldtype)

	def test_order_tracking_exposes_amount_and_suppresses_unconfigured_bank_details(self):
		order = self._order(
			omni_delivery_method="Giao tại nhà",
			omni_pickup_store=None,
			omni_shipper=None,
			omni_refund_required=0,
		)
		settings = frappe._dict(
			bank_transfer_info="DEMO BANK ACCOUNT",
			vietqr_bank_id=None,
			vietqr_account_no=None,
			vietqr_account_name=None,
		)
		with (
			patch("frappe.get_doc", return_value=order),
			patch("frappe.get_all", return_value=[]),
			patch("omni_retail.orders.api.service.actor_kinds", return_value={"staff"}),
			patch("omni_retail.orders.api.service.settings", return_value=settings),
			patch("omni_retail.payments.payos.get_config", return_value=frappe._dict(enabled=False)),
		):
			result = get_order_tracking(order.name)

		self.assertEqual(result["payment_amount"], order.grand_total)
		self.assertEqual(result["payment_content"], order.name)
		self.assertIsNone(result["vietqr_url"])
		self.assertIsNone(result["bank_transfer_info"])
		self.assertTrue(result["payment_setup_required"])

	def _settings(self):
		return frappe._dict(
			get_password=MagicMock(return_value="test-secret"),
			vietqr_bank_id="VCB",
			vietqr_account_no="0123456789",
			vietqr_account_name="CÔNG TY CLOTHSHOP",
		)

	def _order(self, **overrides):
		values = {
			"name": "SAL-ORD-2026-00002",
			"docstatus": 1,
			"omni_is_online": 1,
			"omni_payment_method": "Chuyển khoản",
			"omni_payment_confirmed": 0,
			"omni_status": "Chờ xác nhận",
			"grand_total": 120000,
		}
		values.update(overrides)
		return frappe._dict(values)
