import hmac
import re
from urllib.parse import quote, urlencode

import frappe
from frappe.utils import cint, flt

from omni_retail.constants import PAY_TRANSFER
from omni_retail.omni_retail.doctype.omni_retail_settings.omni_retail_settings import safe_get_password
from omni_retail.orders import service

_ORDER_CODE = re.compile(r"(?<![A-Z0-9])SAL-ORD-\d{4}-\d+(?!\d)", re.IGNORECASE)


def get_vietqr_url(so_name, amount):
	settings = frappe.get_cached_doc("Omni Retail Settings")
	bank_id = (settings.get("vietqr_bank_id") or "").strip()
	account_no = (settings.get("vietqr_account_no") or "").strip()
	account_name = (settings.get("vietqr_account_name") or "").strip()
	if not all((bank_id, account_no, account_name)):
		frappe.throw("Vui lòng cấu hình đầy đủ thông tin ngân hàng VietQR trong Omni Retail Settings.")

	amount = int(flt(amount))
	if amount <= 0:
		frappe.throw("Số tiền tạo mã VietQR phải lớn hơn 0.")

	path = f"{quote(bank_id, safe='')}-{quote(account_no, safe='')}-compact2.png"
	query = urlencode(
		{
			"amount": amount,
			"addInfo": so_name,
			"accountName": account_name,
		}
	)
	return f"https://img.vietqr.io/image/{path}?{query}"


@frappe.whitelist(allow_guest=True, methods=["POST"])
def payment_webhook():
	settings = frappe.get_cached_doc("Omni Retail Settings")
	expected_key = safe_get_password(settings, "webhook_api_key")
	if not expected_key:
		return _respond(503, {"status": "webhook_not_configured"})

	authorization = (frappe.request.headers.get("Authorization") or "").strip()
	parts = authorization.split(None, 1)
	if len(parts) != 2 or parts[0].lower() not in ("apikey", "bearer"):
		return _respond(401, {"status": "unauthorized"})
	if not hmac.compare_digest(parts[1].strip(), expected_key):
		return _respond(401, {"status": "unauthorized"})

	payload = frappe.request.get_json(silent=True)
	if not isinstance(payload, dict):
		payload = frappe.local.form_dict
	if not isinstance(payload, dict) or not payload:
		return _respond(400, {"status": "invalid_payload"})

	data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
	content = data.get("content") or data.get("description") or payload.get("content") or payload.get("description")
	amount_value = data.get("transferAmount")
	if amount_value is None:
		amount_value = data.get("amount")
	if amount_value is None:
		amount_value = payload.get("transferAmount", payload.get("amount"))
	amount = flt(amount_value)
	if not content or amount <= 0:
		return _respond(400, {"status": "invalid_transaction"})

	direction = data.get("transferType") or data.get("transactionType") or payload.get("transferType")
	if direction and str(direction).strip().lower() in ("out", "debit", "outgoing", "withdrawal"):
		return _respond(422, {"status": "not_incoming_transfer"})

	match = _ORDER_CODE.search(str(content))
	if not match:
		return _respond(422, {"status": "order_code_not_found"})

	reference = (
		data.get("referenceCode")
		or data.get("reference")
		or data.get("transactionId")
		or data.get("tid")
		or data.get("id")
		or payload.get("referenceCode")
		or payload.get("id")
	)
	status_code, result = _confirm_transfer(
		match.group(0),
		amount,
		reference,
		actor_name="Hệ thống (VietQR)",
	)
	return _respond(status_code, result)


@frappe.whitelist()
def simulate_payment_webhook(so_name):
	if frappe.session.user != "Administrator":
		frappe.throw("Chỉ Administrator được phép giả lập webhook.", frappe.PermissionError)

	status_code, result = _confirm_transfer(
		so_name,
		None,
		f"DEMO-{so_name}",
		actor_name="Administrator (Demo VietQR)",
	)
	if status_code >= 400:
		frappe.throw(result.get("message") or result["status"])
	return result


def _confirm_transfer(so_name, amount, reference, actor_name):
	if not frappe.db.exists("Sales Order", so_name):
		return 404, {"status": "order_not_found"}

	so = frappe.get_doc("Sales Order", so_name, for_update=True)
	if so.docstatus != 1 or not cint(so.get("omni_is_online")) or so.omni_payment_method != PAY_TRANSFER:
		return 422, {"status": "order_not_eligible"}
	if cint(so.omni_payment_confirmed):
		return 200, {"status": "already_confirmed"}

	required_amount = flt(so.grand_total)
	received_amount = required_amount if amount is None else flt(amount)
	if received_amount < required_amount:
		return 422, {
			"status": "insufficient_amount",
			"sales_order": so.name,
			"required_amount": required_amount,
		}

	service.confirm_payment(
		so.name,
		str(reference or so.name)[:140],
		system=True,
		source=actor_name,
	)
	return 200, {
		"status": "confirmed",
		"sales_order": so.name,
		"received_amount": received_amount,
	}


def _respond(status_code, body):
	frappe.local.response["http_status_code"] = status_code
	return body
