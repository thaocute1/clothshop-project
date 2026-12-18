"""Tích hợp cổng thanh toán PayOS v2 (tạo QR/link thanh toán, webhook HMAC-SHA256, đồng bộ trạng thái & giả lập demo)."""

import base64
import hashlib
import hmac
import io
import json
import random
import re
import time
from urllib.parse import quote, urlencode

import frappe
from frappe.utils import cint, flt

from omni_retail.constants import PAY_TRANSFER
from omni_retail.omni_retail.doctype.omni_retail_settings.omni_retail_settings import safe_get_password
from omni_retail.orders import service

PAYOS_API_BASE = "https://api-merchant.payos.vn"

# Ánh xạ tên ngân hàng khách nhập sang mã VietQR chuẩn Napas (dùng cho mã QR hoàn tiền trên Desk)
BANK_ALIASES = {
	"mb": "MB",
	"mbbank": "MB",
	"mb bank": "MB",
	"quan doi": "MB",
	"vcb": "VCB",
	"vietcombank": "VCB",
	"tcb": "TCB",
	"techcombank": "TCB",
	"acb": "ACB",
	"bidv": "BIDV",
	"vpb": "VPB",
	"vpbank": "VPB",
	"tpb": "TPB",
	"tpbank": "TPB",
	"ctg": "ICB",
	"icb": "ICB",
	"vietinbank": "ICB",
	"vib": "VIB",
	"shb": "SHB",
	"msb": "MSB",
	"ocb": "OCB",
	"stb": "STB",
	"sacombank": "STB",
	"hdb": "HDB",
	"hdbank": "HDB",
	"eib": "EIB",
	"eximbank": "EIB",
	"lpb": "LPB",
	"lienvietpostbank": "LPB",
	"lpbank": "LPB",
	"seab": "SEAB",
	"seabank": "SEAB",
	"agribank": "VBA",
	"vba": "VBA",
	"scb": "SCB",
	"ncb": "NCB",
	"namabank": "NAB",
	"nab": "NAB",
	"abbank": "ABB",
	"abb": "ABB",
	"bacabank": "BAB",
	"bab": "BAB",
	"cake": "CAKE",
	"timo": "TIMO",
}


def resolve_bank_code(bank_name):
	"""Chuẩn hóa tên ngân hàng tự do sang mã VietQR (ví dụ 'MB BANK' -> 'MB')."""
	raw = re.sub(r"[^a-z0-9\s]", "", str(bank_name or "").strip().lower())
	raw = re.sub(r"\s+", " ", raw).strip()
	if not raw:
		return ""
	if raw in BANK_ALIASES:
		return BANK_ALIASES[raw]
	compact = raw.replace(" ", "")
	if compact in BANK_ALIASES:
		return BANK_ALIASES[compact]
	for key, code in BANK_ALIASES.items():
		if key in raw or key in compact:
			return code
	return raw.upper()[:10]


def build_refund_vietqr_url(bank_name, account_no, account_name, amount, memo):
	"""Tạo ảnh mã VietQR chuyển khoản hoàn tiền cho khách từ STK khách đã cung cấp."""
	bank_code = resolve_bank_code(bank_name)
	acc = re.sub(r"\s+", "", str(account_no or "").strip())
	amt = int(round(flt(amount)))
	if not bank_code or not acc or amt <= 0:
		return None
	path = f"{quote(bank_code, safe='')}-{quote(acc, safe='')}-compact2.png"
	query = urlencode(
		{
			"amount": amt,
			"addInfo": str(memo or "Hoan tien ClothShop")[:50],
			"accountName": str(account_name or "").strip(),
		}
	)
	return f"https://img.vietqr.io/image/{path}?{query}"


def render_qr_svg_data_uri(qr_text):
	"""Render chuỗi qrCode động từ PayOS thành ảnh SVG data URI bằng pyqrcode (không phụ thuộc CDN ngoài)."""
	text = str(qr_text or "").strip()
	if not text:
		return None
	try:
		import pyqrcode

		buf = io.BytesIO()
		pyqrcode.create(text).svg(buf, scale=6, quiet_zone=2, xmldecl=False, omithw=False)
		b64 = base64.b64encode(buf.getvalue()).decode("ascii")
		return f"data:image/svg+xml;base64,{b64}"
	except Exception:
		return None


def sign_payment_request(amount, cancel_url, description, order_code, return_url, checksum_key):
	"""Tính chữ ký HMAC-SHA256 chuẩn PayOS v2 cho POST /v2/payment-requests."""
	data_str = (
		f"amount={int(amount)}"
		f"&cancelUrl={cancel_url}"
		f"&description={description}"
		f"&orderCode={int(order_code)}"
		f"&returnUrl={return_url}"
	)
	return hmac.new(
		checksum_key.encode("utf-8"),
		data_str.encode("utf-8"),
		hashlib.sha256,
	).hexdigest()


def sign_webhook_data(data, checksum_key):
	"""Tính chữ ký HMAC-SHA256 chuẩn PayOS v2 cho object `data` trong webhook."""
	if not isinstance(data, dict):
		return ""
	parts = []
	for key in sorted(data.keys()):
		val = data[key]
		if val is None or val in ("null", "undefined"):
			val_str = ""
		elif isinstance(val, (dict, list)):
			val_str = json.dumps(val, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
		elif isinstance(val, bool):
			val_str = "true" if val else "false"
		else:
			val_str = str(val)
		parts.append(f"{key}={val_str}")
	raw = "&".join(parts)
	return hmac.new(checksum_key.encode("utf-8"), raw.encode("utf-8"), hashlib.sha256).hexdigest()


def verify_webhook_signature(data, signature, checksum_key):
	if not signature or not checksum_key or not isinstance(data, dict):
		return False
	expected = sign_webhook_data(data, checksum_key)
	return hmac.compare_digest(expected, str(signature).strip().lower())


def get_config():
	s = frappe.get_cached_doc("Omni Retail Settings")
	client_id = (s.get("payos_client_id") or frappe.conf.get("payos_client_id") or "").strip()
	api_key = (safe_get_password(s, "payos_api_key") or frappe.conf.get("payos_api_key") or "").strip()
	checksum_key = (
		safe_get_password(s, "payos_checksum_key") or frappe.conf.get("payos_checksum_key") or ""
	).strip()
	base_url = (s.get("payos_public_base_url") or frappe.conf.get("payos_public_base_url") or "").strip().rstrip("/")
	if not base_url:
		base_url = (frappe.utils.get_url() or "http://localhost:8080").rstrip("/")
	# Nếu đã có đủ 3 khóa PayOS và payos_enabled không bị tắt rõ ràng, coi là sẵn sàng
	configured = bool(client_id and api_key and checksum_key)
	return frappe._dict(
		enabled=bool(configured and (cint(s.get("payos_enabled")) or frappe.conf.get("payos_client_id"))),
		configured=configured,
		client_id=client_id,
		api_key=api_key,
		checksum_key=checksum_key,
		public_base_url=base_url,
	)


def _headers(cfg):
	return {
		"x-client-id": cfg.client_id,
		"x-api-key": cfg.api_key,
		"Content-Type": "application/json",
	}


def _generate_order_code(so_name):
	"""Sinh orderCode số nguyên dương duy nhất (< 9007199254740991) cho PayOS."""
	digits = re.sub(r"\D", "", str(so_name or ""))[-5:] or "10000"
	ts = int(time.time()) % 1000000
	rnd = random.randint(10, 99)
	return int(f"{ts}{digits}{rnd}")


def _short_description(so_name):
	# PayOS v2 giới hạn description <= 25 ký tự
	return f"CS {so_name}"[:25]


def create_payos_payment(so):
	"""Tạo (hoặc tái sử dụng) yêu cầu thanh toán PayOS cho Sales Order online.

	Trả về dict chứa qr_code, qr_image_url (SVG data URI render từ qrCode động của PayOS),
	checkout_url, order_code, payment_amount, payment_content...
	"""
	import requests

	cfg = get_config()
	if not cfg.enabled:
		return None

	existing_code = (so.get("omni_payos_order_code") or "").strip()
	existing_url = (so.get("omni_payos_checkout_url") or "").strip()
	existing_qr = (so.get("omni_payos_qr_code") or "").strip()
	if existing_code and existing_url:
		info = _fetch_payment_request_info(existing_code, cfg)
		if info and info.get("status") == "PAID":
			_confirm_transfer(so.name, info.get("amount"), _extract_reference(info, existing_code), "Hệ thống (PayOS)")
			return {"paid": True, "order_code": existing_code, "checkout_url": existing_url}
		if info and info.get("status") == "PENDING":
			return _format_link_payload(info, existing_url, existing_qr)
		# Nếu không gọi được API check trạng thái nhưng đã lưu sẵn QR + URL, tái sử dụng ngay
		if not info and existing_qr:
			return _format_link_payload(
				{
					"orderCode": existing_code,
					"amount": int(round(flt(so.rounded_total or so.grand_total))),
					"description": _short_description(so.name),
				},
				existing_url,
				existing_qr,
			)

	amount = int(round(flt(so.rounded_total or so.grand_total)))
	if amount <= 0:
		return None

	order_code = _generate_order_code(so.name)
	description = _short_description(so.name)
	return_url = f"{cfg.public_base_url}/track?order={quote(so.name)}&payos_status=PAID"
	cancel_url = f"{cfg.public_base_url}/track?order={quote(so.name)}&payos_status=CANCELLED"
	signature = sign_payment_request(amount, cancel_url, description, order_code, return_url, cfg.checksum_key)

	body = {
		"orderCode": order_code,
		"amount": amount,
		"description": description,
		"buyerName": (so.customer_name or "Khach hang")[:100],
		"buyerEmail": (so.get("contact_email") or "")[:100],
		"buyerPhone": (so.get("contact_mobile") or so.get("contact_phone") or "")[:20],
		"returnUrl": return_url,
		"cancelUrl": cancel_url,
		"signature": signature,
	}

	try:
		resp = requests.post(
			f"{PAYOS_API_BASE}/v2/payment-requests",
			headers=_headers(cfg),
			json=body,
			timeout=20,
		)
		res_json = resp.json() if resp.content else {}
	except Exception as exc:
		frappe.log_error(title="omni_retail: lỗi kết nối PayOS", message=str(exc))
		return None

	if resp.status_code >= 400 or str(res_json.get("code")) != "00":
		frappe.log_error(
			title="omni_retail: lỗi tạo link thanh toán PayOS",
			message=f"SO={so.name} HTTP={resp.status_code} BODY={json.dumps(res_json, ensure_ascii=False)[:600]}",
		)
		return None

	data = res_json.get("data") or {}
	checkout_url = data.get("checkoutUrl") or ""
	qr_code = data.get("qrCode") or ""
	frappe.db.set_value(
		"Sales Order",
		so.name,
		{
			"omni_payos_order_code": str(order_code),
			"omni_payos_checkout_url": checkout_url,
			"omni_payos_qr_code": qr_code,
		},
		update_modified=False,
	)
	frappe.db.commit()
	return _format_link_payload(data, checkout_url, qr_code)


# Alias tương thích ngược
get_or_create_payment_link = create_payos_payment


def _format_link_payload(data, checkout_url="", qr_code=""):
	final_qr = data.get("qrCode") or qr_code or ""
	qr_svg_uri = render_qr_svg_data_uri(final_qr) if final_qr else None
	bin_code = data.get("bin") or ""
	acc_no = data.get("accountNumber") or ""
	acc_name = data.get("accountName") or ""
	amount = int(round(flt(data.get("amount") or 0)))
	desc = data.get("description") or ""
	fallback_img = None
	if not qr_svg_uri and bin_code and acc_no and amount > 0:
		fallback_img = (
			f"https://img.vietqr.io/image/{quote(str(bin_code), safe='')}-{quote(str(acc_no), safe='')}-compact2.png?"
			+ urlencode({"amount": amount, "addInfo": desc, "accountName": acc_name})
		)
	return {
		"paid": False,
		"order_code": str(data.get("orderCode") or ""),
		"checkout_url": data.get("checkoutUrl") or checkout_url,
		"qr_code": final_qr,
		"vietqr_url": qr_svg_uri or fallback_img,
		"account_number": acc_no,
		"account_name": acc_name,
		"bank_bin": bin_code,
		"payment_amount": amount,
		"payment_content": desc,
	}


def _extract_reference(data, order_code):
	txs = data.get("transactions") or []
	if txs and isinstance(txs, list) and isinstance(txs[0], dict):
		ref = txs[0].get("reference")
		if ref:
			return str(ref)
	return str(data.get("reference") or f"PAYOS-{order_code}")


def _fetch_payment_request_info(order_code, cfg):
	import requests

	try:
		resp = requests.get(
			f"{PAYOS_API_BASE}/v2/payment-requests/{quote(str(order_code), safe='')}",
			headers=_headers(cfg),
			timeout=15,
		)
		res_json = resp.json() if resp.content else {}
		if resp.status_code == 200 and str(res_json.get("code")) == "00":
			return res_json.get("data") or {}
	except Exception:
		frappe.log_error(title="omni_retail: lỗi kiểm tra trạng thái PayOS")
	return None


def _confirm_transfer(so_name, amount, reference, actor_name="Hệ thống (PayOS)"):
	"""Lõi xác nhận thanh toán chuyển khoản (idempotent)."""
	if not frappe.db.exists("Sales Order", so_name):
		return 404, {"status": "order_not_found"}

	so = frappe.get_doc("Sales Order", so_name, for_update=True)
	if so.docstatus != 1 or not cint(so.get("omni_is_online")) or so.omni_payment_method != PAY_TRANSFER:
		return 422, {"status": "order_not_eligible"}
	if cint(so.omni_payment_confirmed):
		return 200, {"error": 0, "message": "Ok", "status": "already_confirmed"}

	required_amount = flt(so.rounded_total or so.grand_total)
	received_amount = required_amount if amount is None else flt(amount)
	if received_amount + 1 < required_amount:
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
		"error": 0,
		"message": "Ok",
		"status": "confirmed",
		"sales_order": so.name,
		"received_amount": received_amount,
	}


@frappe.whitelist(allow_guest=True, methods=["POST"])
def payment_webhook():
	"""Nhận webhook thật từ PayOS khi khách hoàn tất chuyển khoản (xác thực HMAC-SHA256 & idempotent)."""
	cfg = get_config()
	if not cfg.enabled:
		frappe.local.response["http_status_code"] = 503
		return {"error": -1, "message": "payos_not_configured"}

	raw_body = frappe.request.get_data(as_text=True) if getattr(frappe, "request", None) else ""
	try:
		payload = json.loads(raw_body) if raw_body else (frappe.request.get_json(silent=True) or {})
	except ValueError:
		payload = {}
	if not isinstance(payload, dict) or not payload:
		frappe.local.response["http_status_code"] = 400
		return {"error": -1, "message": "invalid_payload"}

	data = payload.get("data")
	signature = payload.get("signature")

	# Hỗ trợ ping xác thực webhook khi đăng ký URL trên PayOS (orderCode=123)
	if isinstance(data, dict) and str(data.get("orderCode")) == "123":
		return {"error": 0, "message": "Ok", "success": True}

	if not verify_webhook_signature(data, signature, cfg.checksum_key):
		frappe.local.response["http_status_code"] = 401
		return {"error": -1, "message": "invalid_signature"}

	payload_code = str(payload.get("code") or "")
	data_code = str(data.get("code") or "00")
	if payload_code != "00" or data_code != "00" or payload.get("success") is False:
		return {"error": 0, "message": "Ok"}

	order_code = str(data.get("orderCode") or "").strip()
	so_name = None
	if order_code:
		so_name = frappe.db.get_value("Sales Order", {"omni_payos_order_code": order_code, "docstatus": 1}, "name")
	if not so_name:
		desc = str(data.get("description") or "")
		m = re.search(r"SAL-?ORD-?\d{4}-?\d+", desc, re.IGNORECASE)
		if m:
			raw = re.sub(r"[^A-Z0-9]", "", m.group(0).upper())
			candidate = f"SAL-ORD-{raw[6:10]}-{raw[10:]}" if raw.startswith("SALORD") else m.group(0).upper()
			if frappe.db.exists("Sales Order", candidate):
				so_name = candidate

	if not so_name:
		if order_code:
			ref = _extract_reference(data, order_code)
			pos_meta = frappe.cache().get_value(f"omni_pos_payos_code:{order_code}") or {}
			frappe.cache().set_value(
				f"omni_pos_payos_paid:{order_code}",
				{"amount": data.get("amount"), "reference": ref},
				expires_in_sec=3600,
			)
			frappe.publish_realtime(
				"omni_pos_payos_paid",
				{
					"order_code": order_code,
					"amount": data.get("amount"),
					"reference": ref,
					"invoice_name": pos_meta.get("invoice_name"),
				},
			)
		return {"error": 0, "message": "Ok"}

	status_code, result = _confirm_transfer(
		so_name,
		data.get("amount"),
		_extract_reference(data, order_code),
		actor_name="Hệ thống (PayOS)",
	)
	if status_code >= 400 and status_code != 422:
		frappe.local.response["http_status_code"] = status_code
	return result


@frappe.whitelist()
def simulate_payment_webhook(so_name):
	"""Giả lập webhook PayOS cho Administrator / System Manager khi demo mất mạng."""
	roles = set(frappe.get_roles())
	if frappe.session.user != "Administrator" and "System Manager" not in roles:
		frappe.throw("Chỉ Administrator / System Manager được phép giả lập webhook PayOS.", frappe.PermissionError)

	status_code, result = _confirm_transfer(
		so_name,
		None,
		f"DEMO-PAYOS-{so_name}",
		actor_name="Administrator (Demo PayOS)",
	)
	if status_code >= 400:
		frappe.throw(result.get("message") or result.get("status") or "Không thể giả lập thanh toán.")
	return result


@frappe.whitelist(allow_guest=True, methods=["POST"])
def sync_payment_status(sales_order, contact=None):
	"""Kiểm tra trực tiếp trạng thái thanh toán từ API PayOS và cập nhật đơn nếu đã PAID."""
	if not frappe.db.exists("Sales Order", sales_order):
		frappe.throw("Không tìm thấy đơn hàng.")
	so = frappe.get_doc("Sales Order", sales_order)

	roles = set(frappe.get_roles())
	if not roles.intersection({"System Manager", "Quản lý điểm bán lẻ", "Nhân viên bán hàng", "Administrator"}):
		from omni_retail.storefront import _verify_order_access

		_verify_order_access(so, contact)

	if cint(so.omni_payment_confirmed):
		return {"paid": True, "status": "PAID"}

	cfg = get_config()
	if not cfg.enabled:
		return {"paid": False, "status": "payos_disabled"}

	order_code = (so.get("omni_payos_order_code") or "").strip()
	if not order_code:
		return {"paid": False, "status": "NO_PAYOS_LINK"}

	info = _fetch_payment_request_info(order_code, cfg)
	if not info:
		return {"paid": False, "status": "UNREACHABLE"}

	if info.get("status") == "PAID":
		_confirm_transfer(so.name, info.get("amount"), _extract_reference(info, order_code), "Hệ thống (PayOS)")
		return {"paid": True, "status": "PAID"}
	return {"paid": False, "status": info.get("status") or "PENDING"}


@frappe.whitelist()
def register_webhook(webhook_url=None):
	"""Đăng ký Webhook URL với PayOS (chỉ Administrator / System Manager)."""
	import requests

	if "System Manager" not in frappe.get_roles() and frappe.session.user != "Administrator":
		frappe.throw("Chỉ Quản trị hệ thống được đăng ký webhook PayOS.", frappe.PermissionError)

	cfg = get_config()
	if not cfg.enabled:
		frappe.throw("Vui lòng bật và cấu hình đầy đủ PayOS trong Omni Retail Settings.")

	url = (webhook_url or f"{cfg.public_base_url}/api/method/omni_retail.payments.payos.payment_webhook").strip()
	resp = requests.post(
		f"{PAYOS_API_BASE}/confirm-webhook",
		headers=_headers(cfg),
		json={"webhookUrl": url},
		timeout=20,
	)
	res_json = resp.json() if resp.content else {}
	if resp.status_code >= 400 or str(res_json.get("code")) != "00":
		frappe.throw(f"PayOS từ chối đăng ký webhook: {res_json.get('desc') or resp.text[:200]}")
	return {"webhook_url": url, "response": res_json}
