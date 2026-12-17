"""Checkout mở rộng cho Webshop: chọn hình thức nhận hàng + thanh toán."""

import frappe
from frappe.utils import cint, flt

from omni_retail.constants import DELIVERY_HOME, DELIVERY_PICKUP, PAY_COD, PAY_TRANSFER
from omni_retail.orders.service import settings


def _cart():
	from webshop.webshop.shopping_cart.cart import _get_cart_quotation

	return _get_cart_quotation()


@frappe.whitelist(methods=["POST"])
def update_cart(item_code, qty, additional_notes=None, with_items=False):
	from webshop.webshop.shopping_cart import cart

	# Webshop reads quotation.name after deleting the last line's quotation.
	if flt(qty) == 0 and not cint(with_items):
		quotation = _cart()
		items = quotation.get("items") or []
		if not any(row.item_code == item_code for row in items):
			return {"name": quotation.name}
		if all(row.item_code == item_code for row in items):
			quotation.flags.ignore_permissions = True
			with cart.system_permissions():
				quotation.delete()
			cart.set_cart_count()
			return {"name": None}

	return cart.update_cart(item_code, qty, additional_notes, with_items)


def _shortages(quotation, warehouse):
	"""Danh sách mặt hàng trong giỏ không đủ tồn khả dụng tại `warehouse`."""
	out = []
	for row in quotation.get("items") or []:
		if not frappe.get_cached_value("Item", row.item_code, "is_stock_item"):
			continue
		have = (
			flt(frappe.db.get_value("Bin", {"item_code": row.item_code, "warehouse": warehouse}, "actual_qty"))
			if warehouse
			else 0
		)
		if flt(row.qty) > have:
			out.append({"item_code": row.item_code, "item_name": row.item_name, "need": row.qty, "have": max(have, 0)})
	return out


def _unpriced_item_names(items):
	return [row.item_name for row in items if flt(row.rate) <= 0]


def _vietqr_configured(settings):
	"""Kiểm tra cổng thanh toán chuyển khoản (PayOS ưu tiên, giữ tên hàm tương thích test)."""
	if cint(settings.get("payos_enabled")) and (settings.get("payos_client_id") or frappe.conf.get("payos_client_id")):
		return True
	return all(
		(settings.get(fieldname) or "").strip()
		for fieldname in ("vietqr_bank_id", "vietqr_account_no", "vietqr_account_name")
	)


@frappe.whitelist(allow_guest=True)
def get_checkout_options():
	quotation = _cart()
	s = settings()
	vietqr_configured = _vietqr_configured(s)
	stores = []
	for st in frappe.get_all(
		"Retail Store",
		filters={"is_active": 1, "allow_pickup": 1},
		fields=["name", "store_name", "address", "phone", "warehouse"],
		order_by="store_name",
	):
		short = _shortages(quotation, st.warehouse)
		stores.append(
			{
				"name": st.name,
				"store_name": st.store_name,
				"address": st.address,
				"phone": st.phone,
				"in_stock": not short,
				"shortages": short,
			}
		)
	preferred_payment = None
	if frappe.session.user not in ("Guest", "Administrator"):
		pref = frappe.defaults.get_user_default("modaura_preferred_payment", frappe.session.user)
		if pref == PAY_COD or (pref == PAY_TRANSFER and vietqr_configured):
			preferred_payment = pref
	return {
		"delivery_methods": [DELIVERY_HOME, DELIVERY_PICKUP],
		"payment_methods": [PAY_COD, PAY_TRANSFER],
		"stores": stores,
		"home_shortages": _shortages(quotation, s.central_warehouse),
		"bank_transfer_info": (
			"Thanh toán chuyển khoản tự động qua cổng PayOS"
			if cint(s.get("payos_enabled"))
			else (
				f"Ngân hàng: {s.vietqr_bank_id} · STK: {s.vietqr_account_no} · Chủ tài khoản: {s.vietqr_account_name}"
				if vietqr_configured
				else None
			)
		),
		"vietqr_configured": vietqr_configured,
		"payos_configured": bool(cint(s.get("payos_enabled"))),
		"pickup_expiry_days": cint(s.pickup_expiry_days) or 5,
		"selected": {
			"delivery_method": quotation.get("omni_delivery_method") or DELIVERY_HOME,
			"pickup_store": quotation.get("omni_pickup_store"),
			"payment_method": quotation.get("omni_payment_method") or preferred_payment or PAY_COD,
		},
	}


@frappe.whitelist(allow_guest=True)
def get_checkout_data():
	quotation = _cart()
	contact = (
		frappe.db.get_value(
			"Contact", quotation.contact_person, ["first_name", "last_name", "mobile_no", "phone"], as_dict=True
		)
		if quotation.get("contact_person")
		else None
	)
	address_name = quotation.get("shipping_address_name") or quotation.get("customer_address")
	address = (
		frappe.db.get_value(
			"Address", address_name, ["address_line1", "address_line2", "city", "state", "phone"], as_dict=True
		)
		if address_name
		else None
	)
	recipient_name = quotation.get("contact_display") or quotation.get("customer_name")
	if not recipient_name and contact:
		recipient_name = " ".join(filter(None, [contact.first_name, contact.last_name]))
	return {
		"items": [
			{
				"item_code": row.item_code,
				"item_name": row.item_name,
				"qty": row.qty,
				"rate": row.rate,
				"amount": row.amount,
			}
			for row in quotation.get("items") or []
		],
		"total": quotation.get("total"),
		"discount_amount": quotation.get("discount_amount"),
		"grand_total": quotation.get("grand_total"),
		"coupon_code": quotation.get("omni_applied_coupon_code")
		or (
			frappe.db.get_value("Coupon Code", quotation.coupon_code, "coupon_code")
			if quotation.get("coupon_code")
			else None
		),
		"recipient_name": recipient_name or "",
		"recipient_phone": quotation.get("contact_mobile") or (contact.mobile_no or contact.phone if contact else ""),
		"recipient_email": quotation.get("contact_email") if quotation.get("contact_email") != "Guest" else "",
		"address": address.address_line1 if address else "",
		"address_line2": address.address_line2 if address else "",
		"city": address.city if address else "",
		"options": get_checkout_options(),
	}


@frappe.whitelist(allow_guest=True, methods=["POST"])
def apply_web_coupon(coupon_code=None):
	"""Kiểm tra và áp dụng mã Coupon/Voucher lên giỏ hàng Webshop theo đúng bộ quy tắc đồng bộ POS/Admin."""
	from webshop.webshop.shopping_cart.cart import system_permissions
	from omni_retail.promotions import validate_and_calculate_coupon

	quotation = _cart()
	if not quotation.get("items"):
		frappe.throw("Giỏ hàng đang trống.")

	code = (coupon_code or "").strip()
	if not code:
		quotation.coupon_code = None
		if hasattr(quotation, "omni_applied_coupon_code"):
			quotation.omni_applied_coupon_code = None
		quotation.discount_amount = 0
		quotation.flags.ignore_permissions = True
		with system_permissions():
			quotation.calculate_taxes_and_totals()
			quotation.save()
		return {"ok": True, "removed": True, "discount_amount": 0, "grand_total": quotation.grand_total}

	line_items = [
		{"item_code": r.item_code, "qty": r.qty, "rate": r.rate, "amount": r.amount}
		for r in (quotation.get("items") or [])
	]
	cust = quotation.party_name if quotation.quotation_to == "Customer" else None
	has_auto = bool(
		flt(quotation.get("discount_amount")) > 0
		and not quotation.get("coupon_code")
		and not quotation.get("omni_applied_coupon_code")
	)
	res = validate_and_calculate_coupon(
		code,
		channel="Online",
		subtotal=flt(quotation.get("total") or quotation.get("net_total")),
		items=line_items,
		customer=cust,
		has_auto_discount=has_auto,
	)
	if not res.get("ok"):
		frappe.throw(res.get("message") or "Mã giảm giá không hợp lệ.")

	quotation.coupon_code = None
	if hasattr(quotation, "omni_applied_coupon_code"):
		quotation.omni_applied_coupon_code = res["coupon_code"]
	quotation.apply_discount_on = "Grand Total"
	quotation.discount_amount = flt(res["discount_amount"])
	quotation.flags.ignore_permissions = True
	with system_permissions():
		quotation.calculate_taxes_and_totals()
		quotation.save()
	return {**res, "grand_total": flt(quotation.grand_total)}


@frappe.whitelist(allow_guest=True, methods=["POST"])
def place_order(
	delivery_method=None,
	pickup_store=None,
	payment_method=None,
	recipient_name=None,
	recipient_phone=None,
	recipient_email=None,
	address=None,
	address_line2=None,
	city=None,
	coupon_code=None,
):
	"""Thay cho webshop.place_order: kiểm tồn theo kho xuất thực tế của đơn."""
	from webshop.webshop.shopping_cart.cart import _make_sales_order, system_permissions

	delivery_method = delivery_method or DELIVERY_HOME
	payment_method = payment_method or PAY_COD
	if delivery_method not in (DELIVERY_HOME, DELIVERY_PICKUP):
		frappe.throw("Hình thức nhận hàng không hợp lệ.")
	if payment_method not in (PAY_COD, PAY_TRANSFER):
		frappe.throw("Hình thức thanh toán không hợp lệ.")
	if payment_method == PAY_TRANSFER:
		bank_settings = settings()
		if not _vietqr_configured(bank_settings):
			frappe.throw("Thanh toán chuyển khoản chưa được cấu hình. Vui lòng chọn thanh toán COD.")

	quotation = _cart()
	if not quotation.get("items"):
		frappe.throw("Giỏ hàng đang trống.")
	if not recipient_name or not recipient_phone:
		frappe.throw("Vui lòng nhập tên và số điện thoại người nhận.")
	if delivery_method == DELIVERY_HOME and (not address or not city):
		frappe.throw("Vui lòng nhập địa chỉ và tỉnh/thành phố giao hàng.")

	effective_coupon = (
		(coupon_code or "").strip()
		or (quotation.get("omni_applied_coupon_code") or "").strip()
		or (
			frappe.db.get_value("Coupon Code", quotation.coupon_code, "coupon_code")
			if quotation.get("coupon_code")
			else ""
		)
	)
	validated_coupon = None
	if effective_coupon:
		from omni_retail.promotions import validate_and_calculate_coupon

		line_items = [
			{"item_code": r.item_code, "qty": r.qty, "rate": r.rate, "amount": r.amount}
			for r in (quotation.get("items") or [])
		]
		cust = quotation.party_name if quotation.quotation_to == "Customer" else None
		validated_coupon = validate_and_calculate_coupon(
			effective_coupon,
			channel="Online",
			subtotal=flt(quotation.get("total") or quotation.get("net_total")),
			items=line_items,
			customer=cust,
			has_auto_discount=False,
		)
		if not validated_coupon.get("ok"):
			frappe.throw(validated_coupon.get("message") or "Mã giảm giá không hợp lệ.")
		quotation.coupon_code = None
		if hasattr(quotation, "omni_applied_coupon_code"):
			quotation.omni_applied_coupon_code = validated_coupon["coupon_code"]
		quotation.apply_discount_on = "Grand Total"
		quotation.discount_amount = flt(validated_coupon["discount_amount"])
		quotation.calculate_taxes_and_totals()

	unpriced_items = _unpriced_item_names(quotation.get("items") or [])
	if unpriced_items:
		frappe.throw(
			"Chưa thể đặt hàng vì sản phẩm chưa có giá bán: "
			+ ", ".join(unpriced_items)
			+ ". Vui lòng liên hệ cửa hàng."
		)

	if delivery_method == DELIVERY_PICKUP:
		store = frappe.db.get_value(
			"Retail Store",
			{"name": pickup_store, "is_active": 1, "allow_pickup": 1},
			["name", "store_name", "warehouse"],
			as_dict=True,
		)
		if not store:
			frappe.throw("Vui lòng chọn điểm bán để nhận hàng.")
		warehouse, where = store.warehouse, store.store_name
	else:
		pickup_store = None
		warehouse, where = settings().central_warehouse, "kho giao hàng"

	short = _shortages(quotation, warehouse)
	if short:
		lines = "<br>".join(f"{d['item_name']}: cần {d['need']:g}, còn {d['have']:g}" for d in short)
		frappe.throw(f"Không đủ hàng tại {where}:<br>{lines}")

	cart_settings = frappe.get_cached_doc("Webshop Settings")
	if delivery_method == DELIVERY_HOME:
		from frappe.contacts.doctype.address.address import get_address_display

		address_doc = frappe.get_doc(
			{
				"doctype": "Address",
				"address_title": recipient_name.strip()[:140],
				"address_type": "Shipping",
				"address_line1": address.strip(),
				"address_line2": (address_line2 or "").strip(),
				"city": city.strip(),
				"country": "Vietnam",
				"phone": recipient_phone.strip(),
				"is_shipping_address": 1,
				"links": [{"link_doctype": quotation.quotation_to, "link_name": quotation.party_name}],
			}
		)
		address_doc.insert(ignore_permissions=True)
		address_display = get_address_display(address_doc.name)
		quotation.customer_address = address_doc.name
		quotation.shipping_address_name = address_doc.name
		quotation.address_display = address_display
		quotation.shipping_address = address_display
	quotation.contact_display = recipient_name.strip()
	quotation.contact_mobile = recipient_phone.strip()
	quotation.contact_email = (recipient_email or "").strip()
	quotation.company = cart_settings.company
	quotation.omni_delivery_method = delivery_method
	quotation.omni_pickup_store = pickup_store
	quotation.omni_payment_method = payment_method
	quotation.flags.ignore_permissions = True
	with system_permissions():
		quotation.save()
		quotation.submit()

	if quotation.quotation_to == "Lead" and quotation.party_name:
		frappe.defaults.set_user_default("company", quotation.company)

	with system_permissions():
		sales_order = frappe.get_doc(_make_sales_order(quotation.name, ignore_permissions=True))
	sales_order.payment_schedule = []
	sales_order.omni_is_online = 1
	sales_order.omni_delivery_method = delivery_method
	sales_order.omni_pickup_store = pickup_store
	sales_order.omni_payment_method = payment_method
	sales_order.contact_mobile = recipient_phone.strip()
	sales_order.contact_email = (recipient_email or "").strip()
	if validated_coupon:
		if not validated_coupon.get("allow_stacking"):
			sales_order.ignore_pricing_rule = 1
			for d in sales_order.items:
				if flt(d.price_list_rate) > 0:
					d.rate = flt(d.price_list_rate)
				d.discount_percentage = 0
				d.discount_amount = 0
				d.pricing_rules = ""
		sales_order.apply_discount_on = "Grand Total"
		sales_order.discount_amount = flt(validated_coupon["discount_amount"])
		if hasattr(sales_order, "omni_applied_coupon_code"):
			sales_order.omni_applied_coupon_code = validated_coupon["coupon_code"]
		if hasattr(sales_order, "omni_promo_discount_amount"):
			sales_order.omni_promo_discount_amount = flt(validated_coupon["discount_amount"])
		sales_order.calculate_taxes_and_totals()
	sales_order.flags.ignore_permissions = True
	with system_permissions():
		sales_order.insert()
		sales_order.submit()
	if validated_coupon:
		from omni_retail.promotions import increment_coupon_used

		increment_coupon_used(validated_coupon["coupon_doc_name"])

	if hasattr(frappe.local, "cookie_manager"):
		frappe.local.cookie_manager.delete_cookie("cart_count")
	return sales_order.name
