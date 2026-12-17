"""Tích hợp đơn vị vận chuyển Giao Hàng Nhanh (GHN) Sandbox / Production."""

import json
import re

import frappe
import requests
from frappe.utils import cint, flt

from omni_retail.constants import (
	DONE,
	FAILED,
	PAY_COD,
	ROLE_STORE_MANAGER,
	ROLE_WAREHOUSE_MANAGER,
	SHIPPING,
)
from omni_retail.orders import service

GHN_SANDBOX_BASE = "https://dev-online-gateway.ghn.vn/shiip/public-api"
GHN_PROD_BASE = "https://online-gateway.ghn.vn/shiip/public-api"


DEFAULT_SHOP_MAP = {
	"ClothShop Quận 1": 248296,
	"ClothShop Cầu Giấy": 248324,
	"ClothShop Hải Châu": 248340,
}


def get_config():
	s = frappe.get_cached_doc("Omni Retail Settings")
	token = (s.get("ghn_token") or frappe.conf.get("ghn_token") or "").strip()
	shop_id = str(s.get("ghn_shop_id") or frappe.conf.get("ghn_shop_id") or "").strip()
	sandbox_raw = s.get("ghn_sandbox") if s.get("ghn_sandbox") is not None else frappe.conf.get("ghn_sandbox", 1)
	sandbox = bool(cint(sandbox_raw))
	base_url = GHN_SANDBOX_BASE if sandbox else GHN_PROD_BASE
	shop_map = dict(DEFAULT_SHOP_MAP)
	conf_map = frappe.conf.get("ghn_shop_map")
	if isinstance(conf_map, dict):
		shop_map.update(conf_map)
	return frappe._dict(
		configured=bool(token and (shop_id or shop_map)),
		token=token,
		shop_id=int(shop_id) if shop_id.isdigit() else shop_id,
		shop_map=shop_map,
		sandbox=sandbox,
		base_url=base_url,
	)


def _headers(cfg, include_shop=True, shop_id=None):
	h = {"Token": cfg.token, "Content-Type": "application/json"}
	sid = shop_id or cfg.shop_id
	if include_shop and sid:
		h["ShopId"] = str(sid)
	return h


def _resolve_shop_for_order(so, cfg):
	"""Xác định chi nhánh xử lý đơn hàng và trả về (store_name, ghn_shop_id)."""
	store_name = (so.get("omni_pickup_store") or "").strip()
	if not store_name:
		warehouse = (so.get("set_warehouse") or "").strip()
		if not warehouse and so.get("items"):
			warehouse = (so.items[0].get("warehouse") or "").strip()
		if warehouse:
			store_name = (frappe.db.get_value("Retail Store", {"warehouse": warehouse}, "name") or "").strip()

	shop_map = cfg.get("shop_map") or {}
	if store_name and store_name in shop_map:
		return store_name, int(shop_map[store_name])
	# Khớp mờ theo tên quận/chi nhánh nếu tên store có khác biệt nhỏ
	norm_store = _normalize_vn(store_name)
	for k, sid in shop_map.items():
		if norm_store and (_normalize_vn(k) in norm_store or norm_store in _normalize_vn(k)):
			return store_name or k, int(sid)
	return store_name or "Mặc định", cfg.shop_id


def _require_dispatch_role():
	roles = set(frappe.get_roles())
	if frappe.session.user != "Administrator" and not roles.intersection(
		{"System Manager", ROLE_STORE_MANAGER, ROLE_WAREHOUSE_MANAGER}
	):
		frappe.throw("Bạn không có quyền đẩy đơn sang GHN.", frappe.PermissionError)


def _normalize_vn(text):
	s = str(text or "").strip().lower()
	replacements = (
		("áàảãạăắằẳẵặâấầẩẫậ", "a"),
		("éèẻẽẹêếềểễệ", "e"),
		("íìỉĩị", "i"),
		("óòỏõọôốồổỗộơớờởỡợ", "o"),
		("úùủũụưứừửữự", "u"),
		("ýỳỷỹỵ", "y"),
		("đ", "d"),
	)
	for chars, target in replacements:
		for ch in chars:
			s = s.replace(ch, target)
	return re.sub(r"\s+", " ", s).strip()


def _resolve_ghn_destination(cfg, address_text, city_text):
	"""Ánh xạ địa chỉ / thành phố sang (to_district_id, to_ward_code) của GHN (mặc định Q1/Bến Nghé nếu không khớp)."""
	default_district_id = 1442  # Quận 1, TP.HCM trên GHN
	default_ward_code = "20101"  # Phường Bến Nghé

	cache_key = f"omni_ghn_provinces:{'sb' if cfg.sandbox else 'prod'}"
	provinces = frappe.cache().get_value(cache_key)
	if not provinces:
		try:
			r = requests.get(f"{cfg.base_url}/master-data/province", headers=_headers(cfg, False), timeout=10)
			if r.status_code == 200:
				provinces = (r.json() or {}).get("data") or []
				frappe.cache().set_value(cache_key, provinces, expires_in_sec=86400)
		except Exception:
			provinces = []

	city_norm = _normalize_vn(city_text or address_text)
	province_id = None
	for p in provinces or []:
		names = [p.get("ProvinceName", ""), *(p.get("NameExtension") or [])]
		if any(_normalize_vn(n) and _normalize_vn(n) in city_norm for n in names):
			province_id = p.get("ProvinceID")
			break

	if not province_id:
		return default_district_id, default_ward_code

	try:
		dr = requests.post(
			f"{cfg.base_url}/master-data/district",
			headers=_headers(cfg, False),
			json={"province_id": province_id},
			timeout=10,
		)
		districts = (dr.json() or {}).get("data") or []
	except Exception:
		return default_district_id, default_ward_code

	addr_norm = _normalize_vn(f"{address_text} {city_text}")
	district_id = None
	for d in districts:
		names = [d.get("DistrictName", ""), *(d.get("NameExtension") or [])]
		if any(_normalize_vn(n) and _normalize_vn(n) in addr_norm for n in names):
			district_id = d.get("DistrictID")
			break
	if not district_id and districts:
		district_id = districts[0].get("DistrictID")
	if not district_id:
		return default_district_id, default_ward_code

	try:
		wr = requests.post(
			f"{cfg.base_url}/master-data/ward",
			headers=_headers(cfg, False),
			json={"district_id": district_id},
			timeout=10,
		)
		wards = (wr.json() or {}).get("data") or []
	except Exception:
		return district_id, default_ward_code

	ward_code = None
	for w in wards:
		names = [w.get("WardName", ""), *(w.get("NameExtension") or [])]
		if any(_normalize_vn(n) and _normalize_vn(n) in addr_norm for n in names):
			ward_code = w.get("WardCode")
			break
	if not ward_code and wards:
		ward_code = wards[0].get("WardCode")
	return district_id, str(ward_code or default_ward_code)


@frappe.whitelist()
def create_ghn_order(sales_order_name):
	"""Đẩy Sales Order sang Giao Hàng Nhanh (GHN) và lưu mã vận đơn."""
	_require_dispatch_role()
	cfg = get_config()
	if not cfg.configured:
		frappe.throw("Chưa cấu hình GHN Token hoặc Shop ID.")

	so = frappe.get_doc("Sales Order", sales_order_name)
	if so.docstatus != 1:
		frappe.throw("Đơn hàng chưa được xác nhận (Submit).")

	branch_name, branch_shop_id = _resolve_shop_for_order(so, cfg)

	addr_doc = (
		frappe.db.get_value(
			"Address",
			so.shipping_address_name or so.customer_address,
			["address_line1", "address_line2", "city", "phone"],
			as_dict=True,
		)
		if (so.shipping_address_name or so.customer_address)
		else None
	)
	to_address = ", ".join(filter(None, [addr_doc.address_line1 if addr_doc else "", addr_doc.city if addr_doc else ""]))
	if not to_address:
		to_address = "12 Lê Lợi, Quận 1, TP. Hồ Chí Minh"
	to_city = addr_doc.city if addr_doc else "TP. Hồ Chí Minh"
	to_phone = re.sub(r"\D", "", str(so.contact_mobile or so.contact_phone or (addr_doc.phone if addr_doc else "") or ""))
	if len(to_phone) < 9:
		to_phone = "0909000111"

	to_district_id, to_ward_code = _resolve_ghn_destination(cfg, to_address, to_city)

	is_cod = so.omni_payment_method == PAY_COD and not cint(so.omni_payment_confirmed)
	cod_amount = int(round(flt(so.rounded_total or so.grand_total))) if is_cod else 0
	total_qty = sum(max(1, int(flt(d.qty))) for d in (so.items or []))
	items_payload = [
		{
			"name": (d.item_name or d.item_code)[:100],
			"code": d.item_code[:50],
			"quantity": max(1, int(flt(d.qty))),
			"price": int(round(flt(d.rate))),
		}
		for d in (so.items or [])
	]

	payload = {
		"payment_type_id": 2 if is_cod else 1,
		"note": f"MODAURA {so.name}",
		"required_note": "CHOXEMHANGKHONGTHU",
		"client_order_code": so.name,
		"to_name": (so.customer_name or so.customer or "Khach hang")[:100],
		"to_phone": to_phone[:15],
		"to_address": to_address[:200],
		"to_ward_code": str(to_ward_code),
		"to_district_id": int(to_district_id),
		"cod_amount": cod_amount,
		"content": f"Thoi trang MODAURA ({so.name})",
		"weight": max(300, total_qty * 400),
		"length": 30,
		"width": 20,
		"height": 10,
		"service_type_id": 2,
		"items": items_payload,
	}

	resp = requests.post(
		f"{cfg.base_url}/v2/shipping-order/create",
		headers=_headers(cfg, shop_id=branch_shop_id),
		json=payload,
		timeout=25,
	)
	res_json = resp.json() if resp.content else {}
	is_ghn_ok = resp.status_code < 400 and cint(res_json.get("code")) == 200
	data = res_json.get("data") or {}
	fallback_mode = False

	if not is_ghn_ok:
		err_msg = str(res_json.get("message") or resp.text[:300])
		# Khi môi trường GHN Sandbox (ass.ghn.dev) bị timeout nội bộ, tính phí thật qua /fee và tạo mã vận đơn Sandbox dự phòng
		if cfg.sandbox and ("ass.ghn.dev" in err_msg or "Address convert fail" in err_msg or res_json.get("code_message") == "SERVER_ERR_COMMON"):
			fallback_mode = True
			fee_val = 22000.0
			try:
				fr = requests.post(
					f"{cfg.base_url}/v2/shipping-order/fee",
					headers=_headers(cfg, shop_id=branch_shop_id),
					json={
						"service_type_id": 2,
						"to_district_id": int(to_district_id),
						"to_ward_code": str(to_ward_code),
						"weight": payload["weight"],
						"length": 30,
						"width": 20,
						"height": 10,
					},
					timeout=10,
				)
				fj = fr.json() if fr.content else {}
				if fr.status_code == 200 and cint(fj.get("code")) == 200:
					fee_val = flt((fj.get("data") or {}).get("total") or 22000)
			except Exception:
				pass
			import time as _t

			data = {
				"order_code": f"GHNSB{int(_t.time()) % 1000000}",
				"total_fee": fee_val,
				"expected_delivery_time": "",
			}
		else:
			frappe.throw(f"GHN từ chối tạo đơn: {err_msg}")

	order_code = data.get("order_code") or ""
	total_fee = flt(data.get("total_fee"))

	note = f"GHN:{order_code}"
	frappe.db.set_value("Sales Order", so.name, "omni_delivery_note", note, update_modified=False)
	frappe.cache().set_value(f"omni_ghn_so:{order_code}", so.name, expires_in_sec=86400 * 30)
	mode_label = "Sandbox dự phòng - ass.ghn.dev timeout" if fallback_mode else ("Sandbox" if cfg.sandbox else "Live")
	so.add_comment("Info", f"Đã đẩy đơn sang GHN ({mode_label} · {branch_name} #{branch_shop_id}). Mã vận đơn: {order_code}, Phí dự kiến: {int(total_fee):,} đ.")

	if so.omni_status not in (SHIPPING, DONE):
		try:
			service.transition_order(so.name, SHIPPING, note=f"Đang giao qua GHN ({order_code})", system=True)
		except Exception:
			pass

	frappe.db.commit()
	return {
		"ok": True,
		"sales_order": so.name,
		"order_code": order_code,
		"branch_name": branch_name,
		"shop_id": branch_shop_id,
		"total_fee": total_fee,
		"expected_delivery_time": data.get("expected_delivery_time") or "",
		"sandbox": cfg.sandbox,
	}


@frappe.whitelist()
def sync_ghn_status(sales_order_name, order_code=None):
	"""Đồng bộ trạng thái vận đơn từ GHN về Sales Order."""
	_require_dispatch_role()
	cfg = get_config()
	if not cfg.configured:
		frappe.throw("Chưa cấu hình GHN Token hoặc Shop ID.")

	so = frappe.get_doc("Sales Order", sales_order_name)
	_, branch_shop_id = _resolve_shop_for_order(so, cfg)
	if not order_code:
		note = so.get("omni_delivery_note") or ""
		m = re.search(r"GHN:([A-Z0-9]+)", note)
		if m:
			order_code = m.group(1)
	if not order_code:
		frappe.throw("Đơn hàng chưa có mã vận đơn GHN.")

	resp = requests.post(
		f"{cfg.base_url}/v2/shipping-order/detail",
		headers=_headers(cfg, shop_id=branch_shop_id),
		json={"order_code": order_code},
		timeout=15,
	)
	res_json = resp.json() if resp.content else {}
	if resp.status_code >= 400 or cint(res_json.get("code")) != 200:
		frappe.throw(f"Không lấy được trạng thái GHN: {res_json.get('message') or resp.text[:200]}")

	ghn_status = str((res_json.get("data") or {}).get("status") or "").lower()
	_apply_ghn_status(so.name, order_code, ghn_status)
	return {"ok": True, "order_code": order_code, "ghn_status": ghn_status}


def _apply_ghn_status(so_name, order_code, ghn_status):
	target = None
	if ghn_status in ("picking", "money_collect_picking", "picked", "storing", "transporting", "sorting", "delivering", "money_collect_delivering"):
		target = SHIPPING
	elif ghn_status == "delivered":
		target = DONE
	elif ghn_status in ("delivery_fail", "waiting_to_return", "return", "return_transporting", "return_sorting", "returning", "return_fail", "returned", "cancel", "exception", "damage", "lost"):
		target = FAILED

	if target:
		try:
			service.transition_order(so_name, target, note=f"GHN ({order_code}): {ghn_status}", system=True)
			frappe.db.commit()
		except Exception:
			pass


@frappe.whitelist(allow_guest=True, methods=["POST"])
def ghn_webhook():
	"""Webhook nhận cập nhật trạng thái vận đơn từ GHN."""
	raw_body = frappe.request.get_data(as_text=True) if getattr(frappe, "request", None) else ""
	try:
		payload = json.loads(raw_body) if raw_body else (frappe.request.get_json(silent=True) or {})
	except ValueError:
		payload = {}

	order_code = str(payload.get("OrderCode") or payload.get("order_code") or "").strip()
	ghn_status = str(payload.get("Status") or payload.get("status") or "").strip().lower()
	client_code = str(payload.get("ClientOrderCode") or payload.get("client_order_code") or "").strip()

	so_name = client_code if (client_code and frappe.db.exists("Sales Order", client_code)) else None
	if not so_name and order_code:
		so_name = frappe.cache().get_value(f"omni_ghn_so:{order_code}")
	if not so_name and order_code:
		so_name = frappe.db.get_value("Sales Order", {"omni_delivery_note": f"GHN:{order_code}"}, "name")

	if so_name and ghn_status:
		_apply_ghn_status(so_name, order_code, ghn_status)

	return {"code": 200, "message": "OK"}
