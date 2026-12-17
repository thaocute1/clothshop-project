"""Seed repeatable ClothShop pricing and sales data for the 9.1 demo.

Đơn online demo đi qua state machine thật (omni_retail.orders.state_machine) dưới
tài khoản nhân viên bán hàng và shipper, nên mỗi đơn có đủ phiếu giao, hóa đơn,
thanh toán và nhật ký giống đơn thật. Chứng từ kế toán mang ngày chạy seed; chỉ
nhật ký trạng thái và các mốc omni_ready_at / omni_delivered_at được lùi về các
ngày trước để timeline trông tự nhiên.

Chạy lại an toàn: đơn đã có (theo po_no) được giữ nguyên. Muốn tạo lại từ đầu:
	bench --site <site> execute omni_retail.demo.seed.run --kwargs "{'reset': 1}"
"""

import random
from datetime import datetime, time, timedelta

import frappe
from frappe.utils import add_days, cint, flt, get_datetime, getdate, now_datetime, nowdate

from omni_retail.constants import (
	CANCELLED,
	DELIVERY_HOME,
	DELIVERY_PICKUP,
	DONE,
	FAILED,
	PAY_COD,
	PAY_TRANSFER,
	PENDING,
	PROCESSING,
	READY_PICKUP,
	READY_SHIP,
	RETURNED,
	ROLE_SHIPPER,
	SHIPPING,
)

PRICE_LIST = "Standard Selling"
PRICE_CURRENCY = "VND"
POS_HISTORY_WEEKS = 12
ORDER_MARKER = "WEB-DEMO"
LEGACY_ORDER_MARKER = "DEMO-9.1-SO"
LEGACY_CUSTOMER_PREFIX = "DEMO 9.1 - Khách hàng"
LEGACY_ADDRESS_PREFIX = "DEMO 9.1 - "
POS_MARKER = "DEMO-9.1-POS"
POS_STOCK_MARKER = "DEMO-SEED-9.1: POS opening stock"
PLAN_TITLE = "Kế hoạch nhập hàng Thu Đông 2026"
LEGACY_PLAN_TITLE = "DEMO 9.1 - Kế hoạch mua hàng kỳ trước"
LEGACY_PLAN_NAME = "KHMH-2026-00002"
PLAN_ITEMS = (
	("AKH01-L-NVY", 50, 250000),
	("AKH03-L-NVY", 30, 250000),
)
STAFF_USER = "banhang@clothshop.local"
SHIPPER_USER = "shipper@clothshop.local"
REMITTANCE_SHORT_NOTE = "Thiếu 10.000 đ, shipper hẹn nộp bù ngày mai."
OFFICIAL_DEMO_USER_EMAILS = frozenset(
	{
		"quanly@clothshop.local",
		"kho@clothshop.local",
		"banhang@clothshop.local",
		SHIPPER_USER,
		"khach@clothshop.local",
	}
)

FALLBACK_PRICES = {
	"Áo thun": 249000,
	"Áo sơ mi": 399000,
	"Quần dài": 499000,
	"Áo khoác": 699000,
	"Phụ kiện": 149000,
	"Áo len": 499000,
	"Quần short": 349000,
	"Váy đầm": 599000,
}

HANOI = "Hà Nội"
DANANG = "Đà Nẵng"
HCMC = "TP. Hồ Chí Minh"
PICKUP_STORE_BY_CITY = {
	HANOI: "ClothShop Cầu Giấy",
	DANANG: "ClothShop Hải Châu",
	HCMC: "ClothShop Quận 1",
}

# (họ tên, số nhà và đường, phường/quận, thành phố)
CUSTOMERS = (
	("Nguyễn Thị Lan", "24 Trần Thái Tông", "Phường Dịch Vọng Hậu, Quận Cầu Giấy", HANOI),
	("Trần Quốc Bảo", "117 Hoàng Quốc Việt", "Phường Nghĩa Đô, Quận Cầu Giấy", HANOI),
	("Lê Minh Châu", "8 ngõ 165 Chùa Bộc", "Phường Trung Liệt, Quận Đống Đa", HANOI),
	("Phạm Gia Huy", "56 Nguyễn Chí Thanh", "Phường Láng Thượng, Quận Đống Đa", HANOI),
	("Hoàng Thu Trang", "32 Lạc Long Quân", "Phường Bưởi, Quận Tây Hồ", HANOI),
	("Đặng Văn Khoa", "205 Kim Mã", "Phường Kim Mã, Quận Ba Đình", HANOI),
	("Vũ Ngọc Ánh", "14 Tô Hiến Thành", "Phường Bùi Thị Xuân, Quận Hai Bà Trưng", HANOI),
	("Bùi Thanh Tùng", "73 Trần Duy Hưng", "Phường Trung Hòa, Quận Cầu Giấy", HANOI),
	("Ngô Thị Mai", "45 Nguyễn Văn Linh", "Phường Nam Dương, Quận Hải Châu", DANANG),
	("Đỗ Hữu Phước", "120 Lê Duẩn", "Phường Thạch Thang, Quận Hải Châu", DANANG),
	("Huỳnh Bảo Ngọc", "9 Bạch Đằng", "Phường Hải Châu 1, Quận Hải Châu", DANANG),
	("Phan Văn Lực", "88 Hùng Vương", "Phường Hải Châu 2, Quận Hải Châu", DANANG),
	("Trương Mỹ Linh", "31 Nguyễn Tất Thành", "Phường Thanh Bình, Quận Hải Châu", DANANG),
	("Lâm Quang Vinh", "162 Ngô Quyền", "Phường An Hải Bắc, Quận Sơn Trà", DANANG),
	("Võ Thị Hồng Nhung", "27 Võ Nguyên Giáp", "Phường Phước Mỹ, Quận Sơn Trà", DANANG),
	("Cao Minh Đức", "54 Tôn Đức Thắng", "Phường Hòa Minh, Quận Liên Chiểu", DANANG),
	("Nguyễn Hoàng Nam", "12 Lê Lợi", "Phường Bến Nghé, Quận 1", HCMC),
	("Trần Thị Thảo", "89 Nguyễn Trãi", "Phường Bến Thành, Quận 1", HCMC),
	("Lý Gia Hân", "245 Nam Kỳ Khởi Nghĩa", "Phường Võ Thị Sáu, Quận 3", HCMC),
	("Đinh Công Hậu", "18 Phan Xích Long", "Phường 2, Quận Phú Nhuận", HCMC),
	("Mai Phương Uyên", "60 Điện Biên Phủ", "Phường Đa Kao, Quận 1", HCMC),
	("Tạ Quang Minh", "132 Cách Mạng Tháng Tám", "Phường 10, Quận 3", HCMC),
	("Hồ Ngọc Diễm", "7 Nguyễn Thị Minh Khai", "Phường Bến Nghé, Quận 1", HCMC),
	("Dương Tấn Phát", "301 Lê Văn Sỹ", "Phường 13, Quận 3", HCMC),
	("Kiều Anh Thư", "48 Hoa Lan", "Phường 2, Quận Phú Nhuận", HCMC),
)
CUSTOMER_COUNT = len(CUSTOMERS)


def _order(status, delivery, payment, customer, days_ago, confirmed=False, cancel_from=None, note=None):
	return {
		"status": status,
		"delivery": delivery,
		"payment": payment,
		"customer": customer,
		"days_ago": days_ago,
		"confirmed": confirmed,
		"cancel_from": cancel_from,
		"note": note,
	}


HOME, PICKUP, COD, TRANSFER = DELIVERY_HOME, DELIVERY_PICKUP, PAY_COD, PAY_TRANSFER

# Mỗi dòng là một đơn web; customer là chỉ số trong CUSTOMERS.
ORDER_SPECS = (
	_order(PENDING, HOME, COD, 0, 0),
	_order(PENDING, HOME, TRANSFER, 9, 0),
	_order(PENDING, PICKUP, COD, 17, 0),
	_order(PROCESSING, HOME, COD, 2, 1),
	_order(PROCESSING, HOME, TRANSFER, 18, 1, confirmed=True),
	_order(PROCESSING, PICKUP, COD, 10, 0),
	_order(READY_SHIP, HOME, COD, 4, 1),
	_order(READY_SHIP, HOME, COD, 11, 1),
	_order(READY_SHIP, HOME, TRANSFER, 19, 2, confirmed=True),
	_order(READY_PICKUP, PICKUP, COD, 1, 1),
	_order(READY_PICKUP, PICKUP, COD, 20, 2),
	_order(READY_PICKUP, PICKUP, TRANSFER, 12, 1, confirmed=True),
	_order(SHIPPING, HOME, COD, 5, 2),
	_order(SHIPPING, HOME, COD, 21, 1),
	_order(DONE, HOME, COD, 3, 5),
	_order(DONE, HOME, COD, 13, 4),
	_order(DONE, HOME, COD, 22, 3),
	_order(DONE, HOME, COD, 6, 2),
	_order(DONE, HOME, TRANSFER, 14, 4, confirmed=True),
	_order(DONE, PICKUP, COD, 23, 3),
	_order(FAILED, HOME, COD, 7, 3, note="Gọi 3 lần không nghe máy, nhà đóng cửa."),
	_order(FAILED, HOME, COD, 15, 2, note="Khách hẹn giao lại sau 18h, đổi địa chỉ nhận."),
	_order(CANCELLED, HOME, COD, 24, 2, note="Khách gọi điện báo đổi ý, không mua nữa."),
	_order(
		CANCELLED,
		HOME,
		TRANSFER,
		8,
		3,
		confirmed=True,
		cancel_from=PROCESSING,
		note="Hết size khách cần, cửa hàng hủy và hoàn tiền chuyển khoản.",
	),
	_order(RETURNED, HOME, TRANSFER, 16, 6, confirmed=True, note="Áo không vừa, khách trả hàng trong hạn."),
	_order(RETURNED, HOME, COD, 2, 5, note="Sản phẩm lỗi đường may, nhận lại hàng."),
)


def transition_path(status, delivery, cancel_from=None):
	"""Các bước state machine từ Chờ xác nhận tới trạng thái đích."""
	if status == PENDING:
		return ()
	if status == CANCELLED:
		return transition_path(cancel_from or PENDING, delivery) + (CANCELLED,)
	if status == PROCESSING:
		return (PROCESSING,)
	if status in (READY_SHIP, READY_PICKUP):
		return (PROCESSING, status)
	if status == SHIPPING:
		return (PROCESSING, READY_SHIP, SHIPPING)
	if status == FAILED:
		return (PROCESSING, READY_SHIP, SHIPPING, FAILED)
	if status == DONE:
		if delivery == DELIVERY_PICKUP:
			return (PROCESSING, READY_PICKUP, DONE)
		return (PROCESSING, READY_SHIP, SHIPPING, DONE)
	if status == RETURNED:
		return transition_path(DONE, delivery) + (RETURNED,)
	raise ValueError(f"Trạng thái không hỗ trợ: {status}")


def step_actor(target, delivery):
	"""Shipper lấy hàng, giao xong hoặc báo thất bại; mọi bước khác do nhân viên."""
	if target in (SHIPPING, FAILED) or (target == DONE and delivery == DELIVERY_HOME):
		return "shipper"
	return "staff"


def retail_price(valuation_rate, item_group):
	"""Apply the approved 1.6x valuation rule or the group retail fallback."""
	valuation_rate = flt(valuation_rate)
	if valuation_rate > 0:
		return int(round(valuation_rate * 1.6, -3))
	return FALLBACK_PRICES.get(item_group, FALLBACK_PRICES["Phụ kiện"])


def _ensure_price_list():
	if not frappe.db.exists("Price List", PRICE_LIST):
		frappe.get_doc(
			{
				"doctype": "Price List",
				"price_list_name": PRICE_LIST,
				"selling": 1,
				"buying": 0,
				"currency": PRICE_CURRENCY,
				"enabled": 1,
			}
		).insert(ignore_permissions=True)
		return

	price_list = frappe.get_doc("Price List", PRICE_LIST)
	if price_list.currency != PRICE_CURRENCY:
		frappe.throw(
			f"Price List {PRICE_LIST} đang dùng {price_list.currency}, cần {PRICE_CURRENCY}."
		)
	if not price_list.selling or not price_list.enabled:
		price_list.selling = 1
		price_list.enabled = 1
		price_list.save(ignore_permissions=True)


def _upsert_item_price(item_code, rate):
	stock_uom = frappe.get_cached_value("Item", item_code, "stock_uom")
	rows = frappe.get_all(
		"Item Price",
		filters={"item_code": item_code, "price_list": PRICE_LIST, "selling": 1},
		fields=["name", "uom", "customer", "supplier", "brand", "batch_no"],
		limit_page_length=100,
	)
	base_price = next(
		(
			row
			for row in rows
			if row.uom in (None, "", stock_uom)
			and not row.customer
			and not row.supplier
			and not row.brand
			and not row.batch_no
		),
		None,
	)
	if base_price:
		doc = frappe.get_doc("Item Price", base_price.name)
	else:
		doc = frappe.get_doc(
			{
				"doctype": "Item Price",
				"item_code": item_code,
				"price_list": PRICE_LIST,
			}
		)

	doc.price_list_rate = rate
	doc.currency = PRICE_CURRENCY
	doc.selling = 1
	doc.buying = 0
	doc.valid_from = None
	doc.valid_upto = None
	if doc.is_new():
		doc.insert(ignore_permissions=True)
	else:
		doc.save(ignore_permissions=True)


def _seed_prices():
	_ensure_price_list()
	templates = frappe.get_all(
		"Item",
		filters={"has_variants": 1, "is_sales_item": 1, "disabled": 0},
		fields=["name", "item_group", "valuation_rate"],
		order_by="name asc",
		limit_page_length=1000,
	)
	if not templates:
		frappe.throw("Không tìm thấy sản phẩm mẫu để tạo bảng giá ClothShop.")

	template_codes = [item.name for item in templates]
	variants = frappe.get_all(
		"Item",
		filters={"variant_of": ["in", template_codes]},
		fields=[
			"name",
			"variant_of",
			"item_group",
			"valuation_rate",
			"disabled",
			"has_batch_no",
			"has_serial_no",
		],
		order_by="name asc",
		limit_page_length=2000,
	)
	if not variants:
		frappe.throw("Không tìm thấy biến thể của các sản phẩm mẫu.")

	variant_codes = {item.name for item in variants}
	prices = {}
	for item in templates + variants:
		rate = retail_price(item.valuation_rate, item.item_group)
		if item.name in variant_codes:
			_upsert_item_price(item.name, rate)
		frappe.db.set_value("Item", item.name, "standard_rate", rate, update_modified=False)
		prices[item.name] = rate

	return templates, variants, prices


def _seed_customers():
	"""Tạo khách hàng tên thật; khách cũ «DEMO 9.1 - Khách hàng NN» được đổi tên tại chỗ."""
	customer_group = frappe.db.get_value("Customer Group", "Individual", "name")
	territory = frappe.db.get_value("Territory", "Vietnam", "name")
	if not customer_group or not territory:
		frappe.throw("Cần có Customer Group 'Individual' và Territory 'Vietnam' trước khi seed.")

	customers = []
	for index, (full_name, *_address) in enumerate(CUSTOMERS, start=1):
		name = frappe.db.get_value("Customer", {"customer_name": full_name}, "name")
		legacy = f"{LEGACY_CUSTOMER_PREFIX} {index:02d}"
		if not name and frappe.db.exists("Customer", legacy):
			name = frappe.rename_doc("Customer", legacy, full_name, force=True, show_alert=False)
			frappe.db.set_value("Customer", name, "customer_name", full_name)
		if not name:
			customer = frappe.get_doc(
				{
					"doctype": "Customer",
					"customer_name": full_name,
					"customer_type": "Individual",
					"customer_group": customer_group,
					"territory": territory,
					"default_currency": PRICE_CURRENCY,
				}
			)
			customer.insert(ignore_permissions=True)
			name = customer.name
		frappe.db.set_value(
			"Customer",
			name,
			{"mobile_no": _customer_phone(index), "email_id": _customer_email(index)},
			update_modified=False,
		)
		customers.append(name)
	return customers


def _customer_phone(index):
	return f"09000001{index:02d}"


def _customer_email(index):
	return f"khach{index:02d}@clothshop.local"


def _ensure_customer_address(customer, index):
	full_name, street, district, city = CUSTOMERS[index - 1]
	existing = frappe.db.get_value(
		"Address", {"address_title": full_name, "address_type": "Shipping"}, "name"
	)
	if existing:
		return frappe.get_doc("Address", existing)

	doc = frappe.get_doc(
		{
			"doctype": "Address",
			"address_title": full_name,
			"address_type": "Shipping",
			"address_line1": street,
			"address_line2": district,
			"city": city,
			"country": "Vietnam",
			"phone": _customer_phone(index),
			"email_id": _customer_email(index),
			"is_primary_address": 1,
			"is_shipping_address": 1,
			"links": [{"link_doctype": "Customer", "link_name": customer}],
		}
	)
	doc.insert(ignore_permissions=True)
	return doc


def _get_stores():
	stores = frappe.get_all(
		"Retail Store",
		filters={"is_active": 1},
		fields=["name", "warehouse", "pos_profile"],
		order_by="name asc",
		limit_page_length=10,
	)
	if len(stores) < 3:
		frappe.throw("Cần ít nhất 3 Retail Store đang hoạt động để tạo dữ liệu POS.")
	stores = stores[:3]
	for store in stores:
		if not store.warehouse or not store.pos_profile:
			frappe.throw(f"Cửa hàng {store.name} cần có warehouse và POS Profile.")
	return stores


def _ensure_pos_opening_entry(store, first_invoice_date, fallback_cashier="Administrator"):
	profile = frappe.get_doc("POS Profile", store.pos_profile)
	existing = frappe.get_all(
		"POS Opening Entry",
		filters={"pos_profile": profile.name, "docstatus": 1, "status": "Open"},
		fields=["name"],
		limit_page_length=1,
	)
	if existing:
		return existing[0].name

	payment_modes = profile.payments or []
	if not payment_modes:
		frappe.throw(f"POS Profile {profile.name} chưa cấu hình phương thức thanh toán.")
	cashiers = frappe.get_all(
		"POS Profile User",
		filters={"parent": profile.name, "parenttype": "POS Profile"},
		fields=["user", "default"],
		order_by="idx asc",
		limit_page_length=20,
	)
	cashier = next((row.user for row in cashiers if row.default), None)
	if not cashier:
		cashier = cashiers[0].user if cashiers else fallback_cashier
	start = get_datetime(f"{first_invoice_date} 08:00:00")
	opening = frappe.get_doc(
		{
			"doctype": "POS Opening Entry",
			"period_start_date": start,
			"posting_date": first_invoice_date,
			"set_posting_date": 1,
			"company": profile.company,
			"pos_profile": profile.name,
			"user": cashier,
			"balance_details": [
				{"mode_of_payment": row.mode_of_payment, "opening_amount": 0}
				for row in payment_modes
			],
		}
	)
	opening.insert(ignore_permissions=True)
	opening.submit()
	return opening.name


def _cash_payment(profile):
	mode = next((row.mode_of_payment for row in profile.payments if row.default), None)
	if not mode:
		mode = profile.payments[0].mode_of_payment
	account = frappe.db.get_value(
		"Mode of Payment Account",
		{"parent": mode, "company": profile.company},
		"default_account",
	)
	if not account:
		frappe.throw(f"Phương thức {mode} chưa có tài khoản mặc định tại {profile.company}.")
	return mode, account


def _pos_invoice_lines(item_codes, quantity_seed):
	return [
		(
			item_codes[(quantity_seed + offset) % len(item_codes)],
			1 + ((quantity_seed + offset) % 2),
		)
		for offset in (0, 17)
	]


def _planned_pos_quantities(stores, item_codes):
	planned = {}
	for store_index, store in enumerate(stores):
		quantities = {}
		for week in range(POS_HISTORY_WEEKS):
			quantity_seed = week * 3 + store_index * 11
			for item_code, quantity in _pos_invoice_lines(item_codes, quantity_seed):
				quantities[item_code] = quantities.get(item_code, 0) + quantity
		planned[store["name"]] = quantities
	return planned


def _seed_pos_stock(stores, item_codes, prices, first_invoice_date):
	planned = _planned_pos_quantities(stores, item_codes)
	created = []
	item_details = {}

	for store in stores:
		marker = f"{POS_STOCK_MARKER} - {store.name}"
		if frappe.db.exists("Stock Entry", {"remarks": marker}):
			continue

		profile = frappe.get_cached_doc("POS Profile", store.pos_profile)
		company = frappe.get_cached_doc("Company", profile.company)
		expense_account = frappe.db.get_value(
			"Account",
			{"company": profile.company, "account_name": "Stock Adjustment", "is_group": 0},
			"name",
		)
		if not expense_account:
			frappe.throw(f"Công ty {profile.company} chưa có tài khoản Stock Adjustment.")

		lines = []
		for item_code, quantity in sorted(planned[store["name"]].items()):
			if item_code not in item_details:
				item_details[item_code] = frappe.get_cached_value(
					"Item",
					item_code,
					["stock_uom", "valuation_rate", "has_batch_no", "has_serial_no"],
					as_dict=True,
				)
			item = item_details[item_code]
			if item.has_serial_no:
				frappe.throw(f"Mặt hàng {item_code} cần serial; không thể seed POS tự động.")
			batch_name = None
			if item.has_batch_no:
				batch_id = f"DEMO91-{item_code}"
				batch_name = frappe.db.get_value(
					"Batch", {"item": item_code, "batch_id": batch_id}, "name"
				)
				if not batch_name:
					batch = frappe.get_doc(
						{
							"doctype": "Batch",
							"item": item_code,
							"batch_id": batch_id,
							"manufacturing_date": first_invoice_date,
						}
					)
					batch.insert(ignore_permissions=True)
					batch_name = batch.name

			rate = flt(item.valuation_rate) or flt(prices[item_code]) / 1.6
			line = {
				"item_code": item_code,
				"qty": quantity,
				"uom": item.stock_uom,
				"stock_uom": item.stock_uom,
				"conversion_factor": 1,
				"basic_rate": rate,
				"t_warehouse": store.warehouse,
				"expense_account": expense_account,
				"cost_center": company.cost_center,
			}
			if batch_name:
				line["batch_no"] = batch_name
			lines.append(line)

		entry = frappe.get_doc(
			{
				"doctype": "Stock Entry",
				"stock_entry_type": "Material Receipt",
				"purpose": "Material Receipt",
				"company": profile.company,
				"posting_date": first_invoice_date,
				"posting_time": "08:00:00",
				"set_posting_time": 1,
				"remarks": marker,
				"items": lines,
			}
		)
		entry.flags.ignore_permissions = True
		entry.insert(ignore_permissions=True)
		entry.submit()
		created.append(entry.name)

	return created


def _make_pos_invoice(
	store, invoice_date, marker, item_codes, prices, quantity_seed, invoice_lines=None, posting_time=None
):
	profile = frappe.get_doc("POS Profile", store.pos_profile)
	company = frappe.get_cached_doc("Company", profile.company)
	mode, account = _cash_payment(profile)
	lines = []
	for code, quantity in invoice_lines or _pos_invoice_lines(item_codes, quantity_seed):
		item = frappe.get_cached_value(
			"Item", code, ["stock_uom", "item_name", "has_batch_no"], as_dict=True
		)
		rate = prices[code]
		lines.append(
			{
				"item_code": code,
				"item_name": item.item_name,
				"qty": quantity,
				"uom": item.stock_uom,
				"stock_uom": item.stock_uom,
				"conversion_factor": 1,
				"rate": rate,
				"price_list_rate": rate,
				"warehouse": store.warehouse,
				"income_account": company.default_income_account,
				"cost_center": company.cost_center,
			}
		)

	invoice = frappe.get_doc(
		{
			"doctype": "POS Invoice",
			"is_pos": 1,
			"pos_profile": profile.name,
			"company": profile.company,
			"customer": profile.customer,
			"set_posting_time": 1,
			"posting_date": invoice_date,
			"posting_time": posting_time or "12:00:00",
			"due_date": invoice_date,
			"selling_price_list": PRICE_LIST,
			"currency": PRICE_CURRENCY,
			"price_list_currency": PRICE_CURRENCY,
			"conversion_rate": 1,
			"plc_conversion_rate": 1,
			"ignore_pricing_rule": 1,
			"po_no": marker,
			"remarks": f"DEMO 9.1 POS · {store.name}",
			"items": lines,
		}
	)
	invoice.set_missing_values()
	for row in invoice.items:
		row.rate = prices[row.item_code]
		row.price_list_rate = prices[row.item_code]
		if frappe.get_cached_value("Item", row.item_code, "has_batch_no"):
			row.batch_no = frappe.db.get_value(
				"Batch",
				{"item": row.item_code, "batch_id": f"DEMO91-{row.item_code}"},
				"name",
			)
			if not row.batch_no:
				stock_ledger_rows = frappe.get_all(
					"Stock Ledger Entry",
					filters={
						"item_code": row.item_code,
						"warehouse": store.warehouse,
						"is_cancelled": 0,
						"actual_qty": [">", 0],
					},
					fields=["serial_and_batch_bundle"],
					order_by="posting_date desc, posting_time desc",
					limit_page_length=20,
				)
				for ledger_row in stock_ledger_rows:
					if not ledger_row.serial_and_batch_bundle:
						continue
					bundle = frappe.get_doc("Serial and Batch Bundle", ledger_row.serial_and_batch_bundle)
					batch_entry = next(
						(
							entry
							for entry in bundle.entries
							if entry.batch_no
							and entry.warehouse == store.warehouse
							and flt(entry.qty) > 0
							and not entry.is_outward
						),
						None,
					)
					if batch_entry:
						row.batch_no = batch_entry.batch_no
						break
			if not row.batch_no:
				frappe.throw(f"Không tìm thấy lô còn hàng cho mặt hàng {row.item_code} tại {store.warehouse}.")
			row.use_serial_batch_fields = 1
	invoice.calculate_taxes_and_totals()
	invoice.set("payments", [])
	invoice.append(
		"payments",
		{
			"mode_of_payment": mode,
			"amount": flt(invoice.rounded_total or invoice.grand_total),
			"account": account,
		},
	)
	invoice.flags.ignore_permissions = True
	invoice.insert(ignore_permissions=True)
	invoice.submit()
	return invoice.name


def _seed_pos_invoices(stores, variants, prices):
	item_codes = [
		row.name for row in variants if not row.disabled and not row.has_serial_no
	]
	if not item_codes:
		frappe.throw("Không có biến thể đang bật để tạo hóa đơn POS.")
	today = getdate(nowdate())
	first_invoice_date = add_days(today, -(POS_HISTORY_WEEKS * 7) + 3)
	stock_entries = _seed_pos_stock(stores, item_codes, prices, first_invoice_date)
	invoice_dates = [
		add_days(today, -(POS_HISTORY_WEEKS * 7) + week * 7 + 3)
		for week in range(POS_HISTORY_WEEKS)
	]
	missing_by_store = {}
	for store_index, store in enumerate(stores):
		missing = []
		for week in range(POS_HISTORY_WEEKS):
			marker = f"{POS_MARKER}-{store_index + 1:02d}-{week + 1:02d}"
			existing = frappe.db.get_value(
				"POS Invoice", {"po_no": marker}, ["name", "docstatus"], as_dict=True
			)
			if existing and existing.docstatus != 1:
				frappe.throw(f"Hóa đơn POS demo {existing.name} đang ở trạng thái nháp.")
			if not existing:
				missing.append((week, marker))
		if missing:
			_ensure_pos_opening_entry(store, first_invoice_date)
		missing_by_store[store.name] = missing

	created = []
	for store_index, store in enumerate(stores):
		for week, marker in missing_by_store[store.name]:
			created.append(
				_make_pos_invoice(
					store,
					invoice_dates[week],
					marker,
					item_codes,
					prices,
					week * 3 + store_index * 11,
				)
			)
	return created, stock_entries



def _require_user(user, role):
	if not frappe.db.get_value("User", user, "enabled"):
		frappe.throw(f"Cần tài khoản {user} đang bật để chạy seed đơn online.")
	if role not in frappe.get_roles(user):
		frappe.throw(f"Tài khoản {user} cần role {role}.")
	return user


class _as_user:
	"""Chạy một đoạn code dưới phiên của người dùng khác rồi trả lại phiên cũ."""

	def __init__(self, user):
		self.user = user

	def __enter__(self):
		self.previous = frappe.session.user
		frappe.set_user(self.user)

	def __exit__(self, *_exc):
		frappe.set_user(self.previous)


def _order_marker(index):
	return f"{ORDER_MARKER}-{index:02d}"


def _demo_order_names():
	return frappe.get_all(
		"Sales Order",
		filters=[["po_no", "like", f"{ORDER_MARKER}-%"]],
		pluck="name",
	) + frappe.get_all(
		"Sales Order",
		filters=[["po_no", "like", f"{LEGACY_ORDER_MARKER}%"]],
		pluck="name",
	)


# ----------------------------------------------------------------------------
# Dọn dữ liệu đơn demo cũ
# ----------------------------------------------------------------------------


def _cancel_and_delete(doctype, name):
	if not frappe.db.exists(doctype, name):
		return
	doc = frappe.get_doc(doctype, name)
	if doc.docstatus == 1:
		doc.flags.ignore_permissions = True
		doc.cancel()
	frappe.delete_doc(doctype, name, force=True, ignore_permissions=True)


def _linked_parents(child_doctype, fieldname, value, parent_doctype):
	return frappe.get_all(
		child_doctype,
		filters={fieldname: value, "parenttype": parent_doctype},
		pluck="parent",
		distinct=True,
	)


def _returns_against(doctype, names):
	# Không truy vấn với danh sách rỗng: Frappe coi "" như NULL và khớp mọi chứng từ gốc.
	if not names:
		return []
	return frappe.get_all(doctype, filters={"return_against": ["in", names]}, pluck="name")


def _process_reposts():
	try:
		from erpnext.stock.doctype.repost_item_valuation.repost_item_valuation import repost_entries

		repost_entries()
	except Exception:
		frappe.log_error(title="Demo seed: repost sau khi hủy chứng từ")


def _reset_order(name):
	# Các link ngược trên đơn chặn việc hủy phiếu giao, hóa đơn và phiếu nộp COD.
	frappe.db.set_value(
		"Sales Order",
		name,
		{
			"omni_delivery_note": None,
			"omni_sales_invoice": None,
			"omni_return_sales_invoice": None,
			"omni_cod_remittance": None,
		},
		update_modified=False,
	)
	# ERPNext không cho hủy hóa đơn/phiếu giao của đơn đã đóng (đơn trả hàng).
	if frappe.db.get_value("Sales Order", name, "status") == "Closed":
		frappe.get_doc("Sales Order", name).update_status("Draft")
	remittances = _linked_parents("COD Remittance Item", "sales_order", name, "COD Remittance")
	for remittance in remittances:
		_cancel_and_delete("COD Remittance", remittance)

	invoices = _linked_parents("Sales Invoice Item", "sales_order", name, "Sales Invoice")
	returns = _returns_against("Sales Invoice", invoices)
	invoice_names = list(dict.fromkeys(returns + invoices))
	payments = frappe.get_all(
		"Payment Entry Reference",
		filters={"reference_name": ["in", invoice_names + [name]], "parenttype": "Payment Entry"},
		pluck="parent",
		distinct=True,
	)
	for payment in payments:
		_cancel_and_delete("Payment Entry", payment)
	for invoice in invoice_names:
		_cancel_and_delete("Sales Invoice", invoice)

	notes = _linked_parents("Delivery Note Item", "against_sales_order", name, "Delivery Note")
	note_returns = _returns_against("Delivery Note", notes)
	for note in list(dict.fromkeys(note_returns + notes)):
		_cancel_and_delete("Delivery Note", note)
	_process_reposts()

	so = frappe.get_doc("Sales Order", name)
	if so.docstatus == 1:
		so.flags.ignore_permissions = True
		so.cancel()
	for reservation in frappe.get_all(
		"Stock Reservation Entry",
		filters={"voucher_type": "Sales Order", "voucher_no": name},
		pluck="name",
	):
		_cancel_and_delete("Stock Reservation Entry", reservation)
	frappe.db.delete("Order Status Log", {"sales_order": name})
	frappe.delete_doc("Sales Order", name, force=True, ignore_permissions=True)


def _reset_demo():
	"""Xóa đơn web demo (cũ và mới) cùng chứng từ liên quan, khách và địa chỉ demo cũ."""
	removed = 0
	for name in _demo_order_names():
		_reset_order(name)
		frappe.db.commit()
		removed += 1

	for address in frappe.get_all(
		"Address", filters={"address_title": ["like", f"{LEGACY_ADDRESS_PREFIX}%"]}, pluck="name"
	):
		frappe.delete_doc("Address", address, force=True, ignore_permissions=True)

	legacy_customers = frappe.get_all(
		"Customer", filters={"name": ["like", f"{LEGACY_CUSTOMER_PREFIX} %"]}, pluck="name"
	)
	for customer in legacy_customers:
		suffix = customer.rsplit(" ", 1)[-1]
		if suffix.isdigit() and int(suffix) <= CUSTOMER_COUNT:
			continue  # _seed_customers đổi tên những khách này thành khách thật
		try:
			frappe.delete_doc("Customer", customer, ignore_permissions=True)
		except frappe.LinkExistsError:
			frappe.db.set_value("Customer", customer, "disabled", 1)
	frappe.db.commit()
	return removed


# ----------------------------------------------------------------------------
# Đơn web đi qua state machine
# ----------------------------------------------------------------------------


class _ItemPicker:
	"""Chọn biến thể còn hàng (trừ phần đã giữ chỗ) theo kho, không lặp trong một lần seed."""

	def __init__(self, prices):
		self.prices = prices
		self.pools = {}

	def take(self, warehouse, count):
		pool = self.pools.get(warehouse)
		if pool is None:
			codes = frappe.db.sql(
				"""
				SELECT b.item_code
				FROM `tabBin` b
				INNER JOIN `tabItem` i ON i.name = b.item_code
				WHERE b.warehouse = %s
					AND IFNULL(i.variant_of, '') != ''
					AND i.disabled = 0
					AND b.actual_qty - IFNULL(b.reserved_stock, 0) >= 3
				ORDER BY b.item_code
				""",
				warehouse,
				pluck=True,
			)
			pool = [code for code in codes if self.prices.get(code)]
			random.Random(f"{ORDER_MARKER}:{warehouse}").shuffle(pool)
			self.pools[warehouse] = pool
		if len(pool) < count:
			frappe.throw(f"Kho {warehouse} không đủ biến thể còn hàng để tạo đơn demo.")
		return [pool.pop() for _ in range(count)]


def _create_order(index, spec, customer, stores, picker, company, central_warehouse, marker=None):
	address = _ensure_customer_address(customer, spec["customer"] + 1)
	city = CUSTOMERS[spec["customer"]][3]
	is_pickup = spec["delivery"] == DELIVERY_PICKUP
	store = stores[PICKUP_STORE_BY_CITY[city]] if is_pickup else None
	warehouse = store.warehouse if is_pickup else central_warehouse
	order_date = add_days(getdate(nowdate()), -spec["days_ago"])
	delivery_date = add_days(order_date, 3)
	item_count = 1 if index % 3 == 0 else 2
	address_display = address.get_display()
	order = frappe.get_doc(
		{
			"doctype": "Sales Order",
			"customer": customer,
			"company": company,
			"order_type": "Shopping Cart",
			"transaction_date": order_date,
			"delivery_date": delivery_date,
			"po_no": marker or _order_marker(index),
			"customer_address": address.name,
			"shipping_address_name": address.name,
			"address_display": address_display,
			"shipping_address": address_display,
			"contact_display": CUSTOMERS[spec["customer"]][0],
			"contact_mobile": address.phone,
			"contact_email": address.email_id,
			"selling_price_list": PRICE_LIST,
			"currency": PRICE_CURRENCY,
			"conversion_rate": 1,
			"ignore_pricing_rule": 1,
			"set_warehouse": warehouse,
			"omni_is_online": 1,
			"omni_delivery_method": spec["delivery"],
			"omni_pickup_store": store.name if is_pickup else None,
			"omni_payment_method": spec["payment"],
			"items": [
				{
					"item_code": code,
					"qty": 1,
					"rate": picker.prices[code],
					"price_list_rate": picker.prices[code],
					"warehouse": warehouse,
					"delivery_date": delivery_date,
				}
				for code in picker.take(warehouse, item_count)
			],
		}
	)
	order.flags.ignore_permissions = True
	order.insert(ignore_permissions=True)
	order.submit()
	return order.name


def _drive_order(name, spec):
	"""Đưa đơn tới trạng thái đích bằng đúng các bước và đúng người như ngoài đời."""
	from omni_retail.orders import service
	from omni_retail.orders.state_machine import transition

	path = transition_path(spec["status"], spec["delivery"], spec["cancel_from"])
	users = {"staff": STAFF_USER, "shipper": SHIPPER_USER}
	needs_confirm = spec["payment"] == PAY_TRANSFER and spec["confirmed"]
	if needs_confirm and PROCESSING not in path:
		with _as_user(STAFF_USER):
			service.confirm_payment(name, reference=f"CK {name}")

	for target in path:
		note = spec["note"] if target in (FAILED, CANCELLED, RETURNED) else None
		with _as_user(users[step_actor(target, spec["delivery"])]):
			transition(name, target, reason=note)
		if target == PROCESSING and needs_confirm:
			with _as_user(STAFF_USER):
				service.confirm_payment(name, reference=f"CK {name}")


OPEN_HOUR = 8
CLOSE_HOUR = 21
STEP_MINUTES = (40, 95, 150, 70, 210, 120, 55)


def business_timeline(start, count, latest, seed=0):
	"""Mốc thời gian cho `count` bước, chỉ trong giờ làm việc và không vượt quá `latest`."""
	for scale in (1, 0.5, 0.25):
		times = [start]
		for step in range(1, count):
			minutes = STEP_MINUTES[(seed + step) % len(STEP_MINUTES)] * scale
			moment = times[-1] + timedelta(minutes=minutes)
			if moment.hour >= CLOSE_HOUR or moment.hour < OPEN_HOUR:
				day = moment.date() + timedelta(days=1) if moment.hour >= CLOSE_HOUR else moment.date()
				moment = datetime.combine(day, time(OPEN_HOUR, (seed * 7 + step * 11) % 50))
			times.append(moment)
		if times[-1] <= latest:
			return times
	# Đơn mới đặt hôm nay: dồn đều các bước vào khoảng còn lại trước `latest`.
	first = min(start, latest - timedelta(minutes=15 * (count - 1)))
	span = (latest - first) / max(count - 1, 1)
	return [first + span * step for step in range(count)]


def _backdate_timeline(name, days_ago, index):
	"""Lùi nhật ký và các mốc thời gian để timeline trải trên những ngày trước."""
	logs = frappe.get_all(
		"Order Status Log",
		filters={"sales_order": name},
		fields=["name", "from_status", "to_status"],
		order_by="creation asc",
	)
	if not logs:
		return
	latest = now_datetime() - timedelta(minutes=10)
	start = get_datetime(
		f"{add_days(nowdate(), -days_ago)} {OPEN_HOUR + index % 9:02d}:{(index * 17) % 60:02d}:00"
	)
	times = business_timeline(start, len(logs), latest, seed=index)

	updates = {}
	for log, log_time in zip(logs, times):
		frappe.db.set_value("Order Status Log", log.name, "log_time", log_time, update_modified=False)
		if log.to_status in (READY_SHIP, READY_PICKUP) and log.from_status != log.to_status:
			updates["omni_ready_at"] = log_time
		if log.to_status == DONE and log.from_status != DONE:
			updates["omni_delivered_at"] = log_time
	if updates:
		frappe.db.set_value("Sales Order", name, updates, update_modified=False)


def _seed_online_orders(customers, stores, prices):
	company = frappe.defaults.get_global_default("company") or frappe.db.get_value("Company", {}, "name")
	central_warehouse = frappe.db.get_single_value("Omni Retail Settings", "central_warehouse")
	if not central_warehouse:
		frappe.throw("Omni Retail Settings chưa cấu hình kho trung tâm.")
	stores_by_name = {store.name: store for store in stores}
	missing = set(PICKUP_STORE_BY_CITY.values()) - set(stores_by_name)
	if missing:
		frappe.throw(f"Thiếu cửa hàng cho đơn nhận tại điểm bán: {', '.join(sorted(missing))}.")

	picker = _ItemPicker(prices)
	created = []
	for index, spec in enumerate(ORDER_SPECS, start=1):
		existing = frappe.db.get_value("Sales Order", {"po_no": _order_marker(index)}, "name")
		if existing:
			created.append(existing)
			continue
		name = _create_order(
			index, spec, customers[spec["customer"]], stores_by_name, picker, company, central_warehouse
		)
		_drive_order(name, spec)
		_backdate_timeline(name, spec["days_ago"], index)
		frappe.db.commit()
		created.append(name)
	return created


def _seed_cod_remittances(order_names):
	"""Một phiếu đã nộp đủ, một phiếu nháp lệch thiếu, một đơn shipper còn giữ tiền."""
	cod_done = frappe.get_all(
		"Sales Order",
		filters={
			"name": ["in", order_names],
			"omni_status": DONE,
			"omni_payment_method": PAY_COD,
			"omni_delivery_method": DELIVERY_HOME,
			"omni_shipper": SHIPPER_USER,
			"docstatus": 1,
		},
		fields=["name", "grand_total"],
		order_by="omni_delivered_at asc",
	)
	if len(cod_done) < 4:
		frappe.throw("Cần ít nhất 4 đơn COD giao thành công để tạo phiếu đối soát demo.")

	created = []
	specs = ((cod_done[:2], 0, None, True), (cod_done[2:3], -10000, REMITTANCE_SHORT_NOTE, False))
	for orders, difference, notes, submit in specs:
		names = [row.name for row in orders]
		if frappe.get_all(
			"COD Remittance Item",
			filters={"sales_order": ["in", names], "parenttype": "COD Remittance"},
			limit=1,
		):
			continue
		expected = sum(flt(row.grand_total) for row in orders)
		doc = frappe.get_doc(
			{
				"doctype": "COD Remittance",
				"shipper": SHIPPER_USER,
				"posting_date": nowdate(),
				"actual_amount": expected + difference,
				"notes": notes,
				"items": [{"sales_order": name} for name in names],
			}
		)
		doc.insert(ignore_permissions=True)
		if submit:
			doc.submit()
		created.append(doc.name)
	return created


def _is_test_account_email(email):
	local_part, separator, domain = (email or "").strip().partition("@")
	return bool(
		separator and local_part.lower().startswith("test") and domain.lower() == "example.com"
	)


def _cleanup_cod_remittances(order_names=None):
	admin_remittances = frappe.get_all(
		"COD Remittance",
		filters={"shipper": "Administrator"},
		fields=["name", "docstatus"],
	)
	drafts = [row for row in admin_remittances if cint(row.docstatus) == 0]
	updated = []
	skipped = [
		{"name": row.name, "reason": "Phiếu đã submit; không sửa chứng từ kế toán đã ghi nhận."}
		for row in admin_remittances
		if cint(row.docstatus) == 1
	]
	if not drafts:
		return {"updated": updated, "skipped": skipped}

	if not frappe.db.exists("User", SHIPPER_USER) or ROLE_SHIPPER not in frappe.get_roles(
		SHIPPER_USER
	):
		return {
			"updated": updated,
			"skipped": skipped
			+ [
				{
					"name": row.name,
					"reason": f"Không tìm thấy tài khoản shipper hợp lệ {SHIPPER_USER}.",
				}
				for row in drafts
			],
		}

	order_filters = {
		"docstatus": 1,
		"omni_is_online": 1,
		"omni_status": DONE,
		"omni_payment_method": PAY_COD,
		"omni_delivery_method": DELIVERY_HOME,
		"omni_shipper": SHIPPER_USER,
		"omni_cod_remitted": 0,
	}
	if order_names is not None:
		if not order_names:
			return {
				"updated": updated,
				"skipped": skipped
				+ [{"name": row.name, "reason": "Không có đơn seed để đối soát."} for row in drafts],
			}
		order_filters["name"] = ["in", order_names]

	for row in drafts:
		orders = frappe.get_all(
			"Sales Order",
			filters=order_filters,
			fields=["name", "grand_total"],
			order_by="omni_delivered_at asc",
		)
		if not orders:
			skipped.append({"name": row.name, "reason": "Không có đơn COD hợp lệ đang chờ nộp."})
			continue

		order_names_to_check = [order.name for order in orders]
		linked_items = frappe.get_all(
			"COD Remittance Item",
			filters={
				"sales_order": ["in", order_names_to_check],
				"parenttype": "COD Remittance",
				"parentfield": "items",
			},
			fields=["parent", "sales_order"],
		)
		blocked_orders = set()
		for linked_item in linked_items:
			if linked_item.parent == row.name:
				continue
			parent_status = frappe.db.get_value("COD Remittance", linked_item.parent, "docstatus")
			if cint(parent_status) in (0, 1):
				blocked_orders.add(linked_item.sales_order)

		orders = [order for order in orders if order.name not in blocked_orders]
		if not orders:
			skipped.append(
				{"name": row.name, "reason": "Các đơn COD hợp lệ đã thuộc phiếu đối soát khác."}
			)
			continue

		remittance = frappe.get_doc("COD Remittance", row.name)
		remittance.shipper = SHIPPER_USER
		remittance.posting_date = remittance.posting_date or nowdate()
		remittance.set("items", [])
		for order in orders:
			remittance.append("items", {"sales_order": order.name})
		remittance.actual_amount = sum(flt(order.grand_total) for order in orders)
		remittance.notes = None
		remittance.save(ignore_permissions=True)
		remittance.submit()
		updated.append(
			{
				"name": remittance.name,
				"shipper": remittance.shipper,
				"orders": [order.name for order in orders],
				"amount": flt(remittance.expected_amount),
				"docstatus": remittance.docstatus,
			}
		)

	return {"updated": updated, "skipped": skipped}


def _cleanup_administrator_customer():
	if not frappe.db.exists("Customer", "Administrator"):
		return {"deleted": False, "reason": "Customer không tồn tại."}

	from frappe.model.delete_doc import get_dynamic_linked_docs, get_linked_docs

	customer = frappe.get_doc("Customer", "Administrator")
	links = get_linked_docs(customer, method="Delete") + get_dynamic_linked_docs(
		customer, method="Delete"
	)
	references = {
		(link["reference_doctype"], link["reference_docname"])
		for link in links
	}

	submitted, drafts, other = [], [], []
	for doctype, name in references:
		if not frappe.db.exists(doctype, name):
			continue
		doc = frappe.get_doc(doctype, name)
		if cint(doc.docstatus) == 2:
			continue
		reference = {"doctype": doctype, "name": name}
		if doc.meta.is_submittable and cint(doc.docstatus) == 1:
			submitted.append(reference)
		elif doc.meta.is_submittable and cint(doc.docstatus) == 0:
			drafts.append(reference)
		else:
			other.append(reference)

	if submitted:
		return {
			"deleted": False,
			"reason": "Customer đang được chứng từ đã submit tham chiếu; giữ nguyên để bảo toàn dữ liệu.",
			"references": submitted,
		}
	if other:
		return {
			"deleted": False,
			"reason": "Customer còn liên kết với hồ sơ không phải chứng từ nháp; không xóa tự động.",
			"references": other,
		}

	for reference in drafts:
		frappe.delete_doc(reference["doctype"], reference["name"], ignore_permissions=True)

	try:
		frappe.delete_doc("Customer", "Administrator", ignore_permissions=True)
	except frappe.LinkExistsError as error:
		return {"deleted": False, "reason": str(error)}
	return {"deleted": True, "drafts_deleted": drafts}


def _cleanup_test_users():
	deleted, skipped = [], []
	users = frappe.get_all(
		"User",
		filters={"email": ["like", "test%@example.com"]},
		fields=["name", "email"],
		limit_page_length=1000,
	)
	for user in users:
		email = (user.email or "").strip().lower()
		if not _is_test_account_email(email):
			continue
		if email in OFFICIAL_DEMO_USER_EMAILS:
			skipped.append({"email": email, "reason": "Tài khoản demo chính thức được bảo vệ."})
			continue
		try:
			frappe.delete_doc("User", user.name, ignore_permissions=True)
		except frappe.LinkExistsError as error:
			skipped.append({"email": email, "reason": str(error)})
		else:
			deleted.append(email)
	return {"deleted": deleted, "skipped": skipped}


def _cleanup_demo_data(order_names=None):
	"""Repair draft COD remittances and safely remove disposable demo identities."""
	remittances = _cleanup_cod_remittances(order_names)
	customer = _cleanup_administrator_customer()
	users = _cleanup_test_users()
	return {
		"cod_remittances": remittances,
		"administrator_customer": customer,
		"test_users": users,
	}


def cleanup_demo_data():
	"""Run the demo data cleanup independently and commit its successful changes."""
	previous_user = frappe.session.user
	frappe.set_user("Administrator")
	try:
		result = _cleanup_demo_data()
		frappe.db.commit()
		print(f"omni_retail.demo.seed.cleanup_demo_data: {result}")
		return result
	finally:
		frappe.set_user(previous_user)


def _self_check(order_names):
	"""Kiểm tra đơn demo có đủ chứng từ đúng với trạng thái; ném lỗi nếu sai."""
	problems = []

	def submitted(doctype, name):
		return bool(name) and frappe.db.get_value(doctype, name, "docstatus") == 1

	for name in order_names:
		so = frappe.get_doc("Sales Order", name)
		status = so.omni_status
		label = f"{name} ({status})"
		if "DEMO" in (so.customer_name or "").upper():
			problems.append(f"{label}: tên khách còn chữ DEMO")
		transitions = frappe.get_all(
			"Order Status Log",
			filters={"sales_order": name},
			fields=["from_status", "to_status"],
			order_by="log_time asc, creation asc",
		)
		real = [row for row in transitions if row.from_status != row.to_status]
		if not real or real[-1].to_status != status:
			problems.append(f"{label}: nhật ký không kết thúc ở trạng thái hiện tại")
		if status == CANCELLED:
			if so.docstatus != 2:
				problems.append(f"{label}: đơn hủy nhưng chứng từ chưa hủy")
			continue
		if so.docstatus != 1:
			problems.append(f"{label}: đơn chưa ở trạng thái đã ghi nhận")
		if so.omni_payment_method == PAY_TRANSFER and status not in (PENDING, PROCESSING):
			if not cint(so.omni_payment_confirmed):
				problems.append(f"{label}: chuyển khoản chưa xác nhận")
		if status in (READY_SHIP, READY_PICKUP) and not so.omni_ready_at:
			problems.append(f"{label}: thiếu thời điểm sẵn sàng")
		if status == SHIPPING:
			if not submitted("Delivery Note", so.omni_delivery_note):
				problems.append(f"{label}: thiếu phiếu giao đã ghi nhận")
			if so.omni_shipper != SHIPPER_USER:
				problems.append(f"{label}: shipper không đúng")
		if status in (DONE, RETURNED):
			if not submitted("Delivery Note", so.omni_delivery_note):
				problems.append(f"{label}: thiếu phiếu giao")
			if not submitted("Sales Invoice", so.omni_sales_invoice):
				problems.append(f"{label}: thiếu hóa đơn")
			if not so.omni_delivered_at:
				problems.append(f"{label}: thiếu thời điểm giao xong")
		if status == RETURNED and not submitted("Sales Invoice", so.omni_return_sales_invoice):
			problems.append(f"{label}: thiếu hóa đơn trả hàng")
		if status == FAILED and so.omni_delivery_note:
			problems.append(f"{label}: phiếu giao chưa được trả về kho")

	cod_held = frappe.db.sql(
		"""
		SELECT COALESCE(SUM(grand_total), 0)
		FROM `tabSales Order`
		WHERE docstatus = 1 AND omni_is_online = 1 AND omni_status = %s
			AND omni_payment_method = %s AND COALESCE(omni_cod_remitted, 0) = 0
			AND omni_shipper = %s AND name IN %s
		""",
		(DONE, PAY_COD, SHIPPER_USER, tuple(order_names) or ("",)),
	)[0][0]
	result = {"orders_checked": len(order_names), "cod_held_by_shipper": flt(cod_held), "problems": problems}
	if problems:
		frappe.throw("Seed đơn demo chưa đúng:<br>" + "<br>".join(problems))
	return result


def _demo_purchase_plan():
	plan_name = frappe.db.exists("Purchase Plan", LEGACY_PLAN_NAME)
	if not plan_name:
		for title in (PLAN_TITLE, LEGACY_PLAN_TITLE):
			plan_name = frappe.db.get_value("Purchase Plan", {"title": title}, "name")
			if plan_name:
				break
	if plan_name:
		return frappe.get_doc("Purchase Plan", plan_name)
	return frappe.new_doc("Purchase Plan")


def _matching_demo_purchase_orders(plan_name):
	expected = sorted((code, qty, rate) for code, qty, rate in PLAN_ITEMS)
	matches = []
	for row in frappe.get_all(
		"Purchase Order",
		filters={"omni_purchase_plan": plan_name, "docstatus": ["!=", 2]},
		fields=["name", "docstatus"],
	):
		po = frappe.get_doc("Purchase Order", row.name)
		actual = sorted((item.item_code, flt(item.qty), flt(item.rate)) for item in po.items)
		if actual == [(code, flt(qty), flt(rate)) for code, qty, rate in expected]:
			matches.append(po.name)
	return matches


def update_demo_purchase_plan():
	"""Upsert the single demo purchase plan and ensure its matching Purchase Order is submitted."""
	previous_user = frappe.session.user
	frappe.set_user("Administrator")
	try:
		company = frappe.defaults.get_global_default("company") or frappe.db.get_value("Company", {}, "name")
		if not company:
			frappe.throw("Cần cấu hình Company trước khi cập nhật Purchase Plan demo.")

		supplier = "Dệt kim Hòa Bình"
		if not frappe.db.exists("Supplier", supplier):
			frappe.throw(f"Không tìm thấy nhà cung cấp {supplier}; hãy chạy seed dữ liệu nền trước.")

		items = []
		for item_code, qty, rate in PLAN_ITEMS:
			item = frappe.get_cached_value(
				"Item", item_code, ["item_name", "item_group", "lead_time_days"], as_dict=True
			)
			if not item:
				frappe.throw(f"Không tìm thấy SKU {item_code}; hãy tạo dữ liệu sản phẩm demo trước.")
			items.append(
				{
					"item_code": item_code,
					"item_name": item.item_name,
					"item_group": item.item_group,
					"supplier": supplier,
					"sold_recent": qty,
					"baseline_forecast": qty,
					"seasonal_factor": 1,
					"ai_factor": 1,
					"ai_forecast": qty,
					"actual_sold_qty": qty,
					"lead_time_days": item.lead_time_days,
					"suggested_qty": qty,
					"approved_qty": qty,
					"rate": rate,
					"reason": "Kế hoạch nhập hàng Thu Đông 2026 (dữ liệu demo).",
				}
			)

		plan = _demo_purchase_plan()
		existing_purchase_orders = [
			name for name in (plan.purchase_orders or "").splitlines() if name.strip()
		]
		plan.update(
			{
				"title": PLAN_TITLE,
				"status": "Chờ duyệt",
				"company": company,
				"run_date": getdate(nowdate()),
				"forecast_from": add_days(getdate(nowdate()), -35),
				"forecast_to": add_days(getdate(nowdate()), -7),
				"horizon_days": 28,
				"baseline_mape": 18.5,
				"ai_mape": 6.5,
				"mape_improvement_text": "AI giảm sai số từ 18.50% xuống 6.50%",
				"ai_used": 1,
				"triggered_by": "DEMO Thu Đông 2026",
				"ai_summary": "Kế hoạch nhập hàng Thu Đông 2026; MAPE AI đạt 6.5%.",
			}
		)
		plan.set("items", [])
		for row in items:
			plan.append("items", row)
		plan.save(ignore_permissions=True)

		matching_purchase_orders = _matching_demo_purchase_orders(plan.name)
		if not matching_purchase_orders:
			created_purchase_orders = plan.approve_and_create_pos()
			plan.reload()
			plan.purchase_orders = "\n".join(
				dict.fromkeys(existing_purchase_orders + created_purchase_orders)
			)
			plan.save(ignore_permissions=True)
			matching_purchase_orders = _matching_demo_purchase_orders(plan.name)
		if not matching_purchase_orders:
			frappe.throw(f"Không tạo được Purchase Order cho kế hoạch {plan.name}.")

		for po_name in matching_purchase_orders:
			po = frappe.get_doc("Purchase Order", po_name)
			if po.docstatus == 0:
				po.submit()

		plan.reload()
		plan.title = PLAN_TITLE
		plan.status = "Đã tạo PO"
		plan.ai_used = 1
		plan.baseline_mape = 18.5
		plan.ai_mape = 6.5
		plan.mape_improvement_text = "AI giảm sai số từ 18.50% xuống 6.50%"
		plan.purchase_orders = "\n".join(
			dict.fromkeys(
				[
					name
					for name in (plan.purchase_orders or "").splitlines()
					if name.strip()
				]
				+ matching_purchase_orders
			)
		)
		plan.save(ignore_permissions=True)
		frappe.db.commit()
		return {
			"purchase_plan": plan.name,
			"status": plan.status,
			"baseline_mape": plan.baseline_mape,
			"ai_mape": plan.ai_mape,
			"total_amount": flt(plan.total_amount),
			"purchase_orders": matching_purchase_orders,
		}
	finally:
		frappe.set_user(previous_user)


def _seed_expired_purchase_plan():
	return update_demo_purchase_plan()["purchase_plan"]


def run(reset=False):
	"""Tạo bảng giá và giao dịch demo 9.1; reset=1 xóa đơn web demo cũ rồi tạo lại."""
	_require_user(STAFF_USER, "Nhân viên bán hàng")
	_require_user(SHIPPER_USER, "Shipper")
	frappe.set_user("Administrator")
	mute_emails = frappe.flags.mute_emails
	frappe.flags.mute_emails = True
	try:
		removed = _reset_demo() if cint(reset) else 0
		templates, variants, prices = _seed_prices()
		customers = _seed_customers()
		stores = _get_stores()
		pos_invoices, pos_stock_entries = _seed_pos_invoices(stores, variants, prices)
		online_orders = _seed_online_orders(customers, stores, prices)
		cleanup = _cleanup_demo_data(order_names=online_orders)
		remittances = _seed_cod_remittances(online_orders)
		purchase_plan = _seed_expired_purchase_plan()
		check = _self_check(online_orders)
	finally:
		frappe.flags.mute_emails = mute_emails
		frappe.set_user("Administrator")
	frappe.db.commit()
	frappe.clear_cache()

	summary = {
		"legacy_orders_removed": removed,
		"templates_priced": len(templates),
		"variants_priced": len(variants),
		"standard_rates_set": len(prices),
		"customers": len(customers),
		"pos_invoices_created": len(pos_invoices),
		"pos_stock_entries_created": len(pos_stock_entries),
		"online_orders_present": len(online_orders),
		"cleanup": cleanup,
		"cod_remittances_created": len(remittances),
		"purchase_plan": purchase_plan,
		"self_check": check,
	}
	print(f"omni_retail.demo.seed: {summary}")
	return summary
