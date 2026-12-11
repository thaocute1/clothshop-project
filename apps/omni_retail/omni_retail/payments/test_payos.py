"""Unit test cho PayOS: chữ ký tạo đơn, xác thực webhook, idempotent khi gọi trùng và giả lập webhook."""

import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import frappe

from omni_retail.constants import PAY_TRANSFER
from omni_retail.payments.payos import (
	build_refund_vietqr_url,
	payment_webhook,
	render_qr_svg_data_uri,
	resolve_bank_code,
	sign_payment_request,
	sign_webhook_data,
	simulate_payment_webhook,
	verify_webhook_signature,
)


class TestPayOSHelpers(unittest.TestCase):
	def test_sign_payment_request_is_deterministic_hex_sha256(self):
		sig1 = sign_payment_request(
			amount=50000,
			cancel_url="https://example.com/cancel",
			description="CS SAL-ORD-2026-00001",
			order_code=123456,
			return_url="https://example.com/return",
			checksum_key="secret_key_123",
		)
		sig2 = sign_payment_request(
			amount=50000,
			cancel_url="https://example.com/cancel",
			description="CS SAL-ORD-2026-00001",
			order_code=123456,
			return_url="https://example.com/return",
			checksum_key="secret_key_123",
		)
		self.assertEqual(sig1, sig2)
		self.assertEqual(len(sig1), 64)

	def test_verify_webhook_signature(self):
		data = {
			"orderCode": 123456,
			"amount": 500000,
			"description": "CS SAL-ORD-2026-00001",
			"reference": "FT261211001",
			"virtualAccountName": None,
		}
		sig = sign_webhook_data(data, "my_checksum_key")
		self.assertTrue(verify_webhook_signature(data, sig, "my_checksum_key"))
		self.assertFalse(verify_webhook_signature(data, "bad_sig", "my_checksum_key"))
		self.assertFalse(verify_webhook_signature({**data, "amount": 1000}, sig, "my_checksum_key"))

	def test_render_qr_svg_data_uri(self):
		uri = render_qr_svg_data_uri("00020101021238570010A0000007270127000697042201130934853814")
		self.assertIsNotNone(uri)
		self.assertTrue(uri.startswith("data:image/svg+xml;base64,"))

	def test_resolve_bank_code_and_refund_qr(self):
		self.assertEqual(resolve_bank_code("MB BANK"), "MB")
		self.assertEqual(resolve_bank_code("Vietcombank"), "VCB")
		self.assertEqual(resolve_bank_code("Techcombank"), "TCB")
		url = build_refund_vietqr_url("MB BANK", "0987654321", "NGUYEN VAN A", 500000, "Hoan tien SAL-ORD-2026-00001")
		self.assertIn("https://img.vietqr.io/image/MB-0987654321-compact2.png?", url)
		self.assertIn("amount=500000", url)


class TestPayOSWebhookFlow(unittest.TestCase):
	def setUp(self):
		self._had_flags = hasattr(frappe.local, "flags")
		if not self._had_flags:
			frappe.local.flags = frappe._dict(in_test=True)
		frappe.local.response = frappe._dict()
		frappe.local.session = frappe._dict(user="Administrator")

	def _fake_cfg(self):
		return frappe._dict(
			enabled=True,
			client_id="cid",
			api_key="akey",
			checksum_key="ckey_test_123",
			public_base_url="https://example.com",
		)

	def _fake_request(self, payload):
		raw = json.dumps(payload)
		return SimpleNamespace(get_data=lambda as_text=True: raw, get_json=lambda silent=True: payload)

	def test_webhook_rejects_invalid_signature(self):
		payload = {"code": "00", "success": True, "data": {"orderCode": 999888, "amount": 3000}, "signature": "wrong"}
		frappe.local.request = self._fake_request(payload)
		with patch("omni_retail.payments.payos.get_config", return_value=self._fake_cfg()):
			res = payment_webhook()
			self.assertEqual(frappe.local.response.get("http_status_code"), 401)
			self.assertEqual(res["message"], "invalid_signature")

	def test_webhook_valid_and_idempotent_on_duplicate_call(self):
		data = {
			"code": "00",
			"orderCode": 999888777,
			"amount": 3000,
			"description": "CS SAL-ORD-2026-00009",
			"reference": "FT2612118888",
		}
		sig = sign_webhook_data(data, "ckey_test_123")
		payload = {"code": "00", "success": True, "data": data, "signature": sig}
		frappe.local.request = self._fake_request(payload)

		order = frappe._dict(
			name="SAL-ORD-2026-00009",
			docstatus=1,
			omni_is_online=1,
			omni_payment_method=PAY_TRANSFER,
			omni_payment_confirmed=0,
			grand_total=3000,
			rounded_total=3000,
		)

		def mark_confirmed(so_name, reference, system=True, source=None):
			order.omni_payment_confirmed = 1

		with (
			patch("omni_retail.payments.payos.get_config", return_value=self._fake_cfg()),
			patch("omni_retail.payments.payos.frappe.get_doc", return_value=order),
			patch("omni_retail.payments.payos.service.confirm_payment", side_effect=mark_confirmed) as confirm_mock,
			patch(
				"frappe.local.db",
				SimpleNamespace(get_value=lambda *a, **kw: order.name, exists=lambda *a, **kw: True),
			),
		):
			# Lần 1: xác nhận thanh toán
			res1 = payment_webhook()
			self.assertEqual(res1["error"], 0)
			self.assertEqual(res1["status"], "confirmed")
			self.assertEqual(confirm_mock.call_count, 1)

			# Lần 2 (PayOS gửi trùng webhook): trả Ok ngay, KHÔNG gọi confirm_payment lần 2
			res2 = payment_webhook()
			self.assertEqual(res2["error"], 0)
			self.assertEqual(res2["status"], "already_confirmed")
			self.assertEqual(confirm_mock.call_count, 1)

	def test_simulate_webhook_blocks_non_admin(self):
		frappe.local.session = frappe._dict(user="banhang@clothshop.local")

		def fake_throw(msg, exc=Exception):
			raise exc(msg)

		with (
			patch("omni_retail.payments.payos.frappe.get_roles", return_value=["Nhân viên bán hàng"]),
			patch("omni_retail.payments.payos.frappe.throw", side_effect=fake_throw),
		):
			with self.assertRaises(frappe.PermissionError):
				simulate_payment_webhook("SAL-ORD-2026-00009")


if __name__ == "__main__":
	unittest.main()
