"""Thiết lập hệ thống. Mọi hàm đều idempotent: chạy lại nhiều lần không sinh trùng dữ liệu."""

import json

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.utils import cint, getdate

from omni_retail.constants import (
	ALL_DISPATCH_STATUSES,
	ALL_STATUSES,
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
	ROLE_SALES_STAFF,
	ROLE_SHIPPER,
	ROLE_STORE_MANAGER,
	ROLE_WAREHOUSE_MANAGER,
	RETURNED,
	SHIPPING,
)
from omni_retail.setup import masters

COMPANY_NAME = "ClothShop"
COMPANY_ABBR = "CS"

ROLE_PROFILES = {
	ROLE_STORE_MANAGER: [ROLE_STORE_MANAGER, "Sales Manager", "Sales User", "Stock User", "Accounts User", "Item Manager"],
	ROLE_WAREHOUSE_MANAGER: [ROLE_WAREHOUSE_MANAGER, "Stock Manager", "Stock User", "Purchase Manager", "Purchase User", "Item Manager"],
	ROLE_SALES_STAFF: [ROLE_SALES_STAFF, "Sales User"],
	ROLE_SHIPPER: [ROLE_SHIPPER],
}


def after_install():
	ensure_base()
	ensure_vietqr_settings()


def after_migrate():
	from omni_retail.omni_retail.doctype.omni_retail_settings.omni_retail_settings import cleanup_unreadable_passwords

	cleanup_unreadable_passwords()
	ensure_base()
	ensure_vietqr_settings()
	ensure_permissions()
	ensure_pos_access()
	ensure_stock_report_access()
	ensure_store_geo_data()
	ensure_central_warehouse_geo_data()
	ensure_return_request_shortcut()
	ensure_dashboard_workspace_shortcut()
	ensure_pos_shipper_shortcut()
	ensure_sales_order_kanban()
	ensure_brand_settings()
	from omni_retail.customers import sync_internal_customer_flags

	sync_internal_customer_flags()


def ensure_sales_order_kanban():
	from frappe.desk.doctype.kanban_board.kanban_board import get_order_for_column

	board_name = "Đơn hàng online"
	status_field = frappe.get_meta("Sales Order").get_field("omni_status")
	if not status_field:
		frappe.throw("Không tìm thấy trường omni_status để tạo Kanban đơn hàng.")

	colors = {
		PENDING: "Gray",
		PROCESSING: "Blue",
		READY_SHIP: "Blue",
		READY_PICKUP: "Blue",
		SHIPPING: "Blue",
		DONE: "Green",
		FAILED: "Orange",
		CANCELLED: "Red",
		RETURNED: "Orange",
	}
	board = (
		frappe.get_doc("Kanban Board", board_name)
		if frappe.db.exists("Kanban Board", board_name)
		else frappe.new_doc("Kanban Board")
	)
	board.kanban_board_name = board_name
	board.reference_doctype = "Sales Order"
	board.field_name = "omni_status"
	board.private = 0
	board.show_labels = 1
	board.filters = frappe.as_json([["Sales Order", "omni_is_online", "=", 1]])
	board.fields = frappe.as_json(["transaction_date", "grand_total"])
	board.set("columns", [])
	for status in (status_field.options or "").splitlines():
		if not status:
			continue
		board.append(
			"columns",
			{
				"column_name": status,
				"status": "Active",
				"indicator": colors.get(status, "Gray"),
				"order": get_order_for_column(board, status),
			},
		)
	board.save(ignore_permissions=True)


def ensure_base():
	ensure_roles()
	ensure_custom_fields()


def setup_all():
	"""Gọi từ docker/init-site.sh sau khi cài app."""
	ensure_base()
	ensure_company()
	ensure_fiscal_years()
	ensure_payment_modes()
	central = masters.ensure_warehouse("Kho trung tâm")
	masters.store_group_warehouse()
	ensure_settings(central)
	ensure_item_attributes()
	ensure_webshop()
	ensure_loyalty_program()
	ensure_seasonal_events()
	ensure_role_profiles()
	ensure_permissions()
	ensure_pos_access()
	ensure_stock_report_access()
	ensure_workspaces()
	ensure_dashboard_workspace_shortcut()
	ensure_email_account()
	ensure_language()
	ensure_brand_settings()
	from omni_retail.customers import sync_internal_customer_flags

	sync_internal_customer_flags()
	frappe.db.commit()
	frappe.clear_cache()


# ----------------------------------------------------------------------------
def ensure_roles():
	for role in (ROLE_STORE_MANAGER, ROLE_WAREHOUSE_MANAGER, ROLE_SALES_STAFF):
		if not frappe.db.exists("Role", role):
			frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": 1}).insert(ignore_permissions=True)
	if not frappe.db.exists("Role", ROLE_SHIPPER):
		frappe.get_doc({"doctype": "Role", "role_name": ROLE_SHIPPER, "desk_access": 0}).insert(ignore_permissions=True)
	# Không gán home_page cho Role: Administrator có mọi role nên sẽ bị đưa vào /shipper.
	# Trang mặc định của shipper do permissions.website_home_page quyết định.
	frappe.db.set_value("Role", ROLE_SHIPPER, {"desk_access": 0, "home_page": ""})


def ensure_custom_fields():
	ro = {"read_only": 1, "no_copy": 1, "allow_on_submit": 1}
	online = "eval:doc.omni_is_online"
	fields = {
		"Purchase Receipt": [
			dict(fieldname="omni_supplier_lot", label="Mã lô nhà cung cấp", fieldtype="Data",
				insert_after="supplier", read_only=1, no_copy=1),
			dict(fieldname="omni_receipt_request", label="Mã yêu cầu nhập kho", fieldtype="Data",
				insert_after="omni_supplier_lot", read_only=1, no_copy=1, hidden=1, unique=1),
			dict(fieldname="omni_receipt_payload", label="Nội dung yêu cầu nhập kho", fieldtype="Data",
				insert_after="omni_receipt_request", read_only=1, no_copy=1, hidden=1),
		],
		"Purchase Receipt Item": [
			dict(fieldname="omni_received_batches", label="Lô tại thời điểm nhận", fieldtype="Small Text",
				insert_after="batch_no", read_only=1, no_copy=1, hidden=1),
		],
		"Sales Order": [
			dict(fieldname="omni_section", label="Đơn online (Omnichannel)", fieldtype="Section Break", insert_after="customer_name"),
			dict(fieldname="omni_is_online", label="Là đơn online", fieldtype="Check", insert_after="omni_section", in_standard_filter=1),
			dict(fieldname="omni_status", label="Trạng thái xử lý", fieldtype="Select", options="\n" + "\n".join(ALL_STATUSES),
				insert_after="omni_is_online", in_list_view=1, in_standard_filter=1, depends_on=online, **ro),
			dict(fieldname="omni_delivery_method", label="Hình thức nhận hàng", fieldtype="Select",
				options="\n".join(["", DELIVERY_HOME, DELIVERY_PICKUP]), insert_after="omni_status", depends_on=online, in_standard_filter=1),
			dict(fieldname="omni_pickup_store", label="Nhận tại điểm bán", fieldtype="Link", options="Retail Store",
				insert_after="omni_delivery_method", depends_on=f"eval:doc.omni_delivery_method=='{DELIVERY_PICKUP}'", in_standard_filter=1),
			dict(fieldname="omni_assigned_store", label="Chi nhánh điều phối xử lý", fieldtype="Link", options="Retail Store",
				insert_after="omni_pickup_store", depends_on=online, in_list_view=1, in_standard_filter=1, **ro),
			dict(fieldname="omni_routing_reason", label="Lý do điều phối chi nhánh", fieldtype="Small Text",
				insert_after="omni_assigned_store", depends_on=online, **ro),
			dict(fieldname="omni_cb1", fieldtype="Column Break", insert_after="omni_pickup_store"),
			dict(fieldname="omni_payment_method", label="Hình thức thanh toán", fieldtype="Select",
				options="\n".join(["", PAY_COD, PAY_TRANSFER]), insert_after="omni_cb1", depends_on=online),
			dict(fieldname="omni_payment_confirmed", label="Đã nhận thanh toán", fieldtype="Check", insert_after="omni_payment_method", depends_on=online, **ro),
			dict(fieldname="omni_payos_order_code", label="Mã giao dịch payOS (orderCode)", fieldtype="Data", insert_after="omni_payment_confirmed", depends_on=online, **ro),
			dict(fieldname="omni_payos_checkout_url", label="Link thanh toán payOS", fieldtype="Data", insert_after="omni_payos_order_code", depends_on=online, **ro),
			dict(fieldname="omni_payos_qr_code", label="Dữ liệu QR payOS", fieldtype="Small Text", insert_after="omni_payos_checkout_url", depends_on=online, hidden=1, **ro),
			dict(fieldname="omni_refund_required", label="Cần hoàn tiền cho khách", fieldtype="Check", insert_after="omni_payos_qr_code", depends_on=online, **ro),
			dict(fieldname="omni_handled_by", label="Nhân viên tiếp nhận", fieldtype="Link", options="User", insert_after="omni_refund_required", depends_on=online, **ro),
			dict(fieldname="omni_cb2", fieldtype="Column Break", insert_after="omni_handled_by"),
			dict(fieldname="omni_shipper", label="Shipper", fieldtype="Link", options="User", insert_after="omni_cb2", depends_on=online, **ro),
			dict(fieldname="omni_shipper_dispatch_status", label="Trạng thái điều phối Shipper", fieldtype="Select",
				options="\n" + "\n".join(ALL_DISPATCH_STATUSES), insert_after="omni_shipper", depends_on=online, in_standard_filter=1, **ro),
			dict(fieldname="omni_shipper_dispatch_note", label="Ghi chú điều phối Shipper", fieldtype="Small Text",
				insert_after="omni_shipper_dispatch_status", depends_on=online, **ro),
			dict(fieldname="omni_delivery_attempts", label="Số lần giao", fieldtype="Int", insert_after="omni_shipper_dispatch_note", depends_on=online, **ro),
			dict(fieldname="omni_delivery_failures", label="Số lần giao thất bại", fieldtype="Int",
				insert_after="omni_delivery_attempts", depends_on=online, **ro),
			dict(fieldname="omni_ready_at", label="Sẵn sàng lúc", fieldtype="Datetime", insert_after="omni_delivery_failures", depends_on=online, **ro),
			dict(fieldname="omni_delivered_at", label="Hoàn tất lúc", fieldtype="Datetime", insert_after="omni_ready_at", depends_on=online, **ro),
			dict(fieldname="omni_payment_reference", label="Mã tham chiếu chuyển khoản", fieldtype="Data",
				insert_after="omni_delivered_at", depends_on=online, **ro),
			dict(fieldname="omni_delivery_note", label="Phiếu giao hàng online", fieldtype="Link", options="Delivery Note",
				insert_after="omni_payment_reference", depends_on=online, **ro),
			dict(fieldname="omni_failed_return_delivery_note", label="Phiếu nhập gần nhất của đơn giao thất bại", fieldtype="Link", options="Delivery Note",
				insert_after="omni_delivery_note", depends_on=online, **ro),
			dict(fieldname="omni_sales_invoice", label="Hóa đơn bán hàng online", fieldtype="Link", options="Sales Invoice",
				insert_after="omni_delivery_note", depends_on=online, **ro),
			dict(fieldname="omni_return_sales_invoice", label="Hóa đơn trả hàng", fieldtype="Link", options="Sales Invoice",
				insert_after="omni_sales_invoice", depends_on=online, **ro),
			dict(fieldname="omni_cod_remittance", label="Đối soát COD", fieldtype="Link", options="COD Remittance",
				insert_after="omni_return_sales_invoice", depends_on=online, **ro),
			dict(fieldname="omni_cod_remitted", label="Đã nộp COD", fieldtype="Check",
				insert_after="omni_cod_remittance", default="0", depends_on=online, **ro),
			dict(fieldname="omni_applied_coupon_code", label="Mã Coupon áp dụng", fieldtype="Data",
				insert_after="omni_cod_remitted", depends_on=online, **ro),
			dict(fieldname="omni_promo_discount_amount", label="Tiền giảm từ khuyến mãi", fieldtype="Currency",
				insert_after="omni_applied_coupon_code", depends_on=online, **ro),
		],
		"Customer": [
			dict(fieldname="omni_is_internal_account", label="Tài khoản nội bộ (không phải khách hàng)", fieldtype="Check",
				insert_after="customer_group", default="0", in_standard_filter=1),
		],
		"Quotation": [
			dict(fieldname="omni_delivery_method", label="Hình thức nhận hàng", fieldtype="Select",
				options="\n".join(["", DELIVERY_HOME, DELIVERY_PICKUP]), insert_after="order_type", allow_on_submit=1),
			dict(fieldname="omni_pickup_store", label="Nhận tại điểm bán", fieldtype="Link", options="Retail Store",
				insert_after="omni_delivery_method", allow_on_submit=1),
			dict(fieldname="omni_payment_method", label="Hình thức thanh toán", fieldtype="Select",
				options="\n".join(["", PAY_COD, PAY_TRANSFER]), insert_after="omni_pickup_store", allow_on_submit=1),
			dict(fieldname="omni_applied_coupon_code", label="Mã Coupon áp dụng", fieldtype="Data",
				insert_after="omni_payment_method", allow_on_submit=1),
		],
		"Supplier": [
			dict(fieldname="omni_order_email", label="Email nhận đơn đặt hàng", fieldtype="Data", options="Email", insert_after="supplier_name"),
			dict(fieldname="omni_contact_person", label="Người liên hệ", fieldtype="Data", insert_after="omni_order_email"),
			dict(fieldname="omni_phone", label="Số điện thoại NCC", fieldtype="Data", insert_after="omni_contact_person"),
			dict(fieldname="omni_address_text", label="Địa chỉ nhà cung cấp", fieldtype="Small Text", insert_after="omni_phone"),
			dict(fieldname="omni_product_categories", label="Nhóm hàng cung cấp", fieldtype="Data", insert_after="omni_address_text"),
			dict(fieldname="omni_cooperation_status", label="Trạng thái hợp tác", fieldtype="Select",
				options="Đang hợp tác\nTạm ngưng\nNgừng hợp tác", insert_after="omni_product_categories", default="Đang hợp tác"),
			dict(fieldname="omni_rating", label="Đánh giá hiệu quả (1-5)", fieldtype="Float", precision="1", insert_after="omni_cooperation_status"),
		],
		"Pricing Rule": [
			dict(fieldname="omni_apply_channel", label="Kênh áp dụng", fieldtype="Select",
				options="Tất cả kênh\nPOS\nOnline", insert_after="disable", default="Tất cả kênh"),
			dict(fieldname="omni_promo_kind", label="Loại ưu đãi", fieldtype="Select",
				options="Promotion\nCoupon\nVoucher", insert_after="omni_apply_channel", default="Promotion"),
			dict(fieldname="omni_allow_stacking", label="Cho phép cộng dồn", fieldtype="Check",
				insert_after="omni_promo_kind", default="0"),
		],
		"Coupon Code": [
			dict(fieldname="omni_apply_channel", label="Kênh áp dụng", fieldtype="Select",
				options="Tất cả kênh\nPOS\nOnline", insert_after="coupon_type", default="Tất cả kênh"),
			dict(fieldname="omni_promo_kind", label="Loại mã ưu đãi", fieldtype="Select",
				options="Coupon\nVoucher", insert_after="omni_apply_channel", default="Coupon"),
			dict(fieldname="omni_max_uses_per_customer", label="Giới hạn lượt / khách", fieldtype="Int",
				insert_after="maximum_use", default="0"),
		],
		"Item": [
			dict(fieldname="omni_moq_step", label="Bội số đóng gói mua hàng", fieldtype="Float", insert_after="min_order_qty", default="5"),
			dict(fieldname="omni_min_stock", label="Tồn kho an toàn tối thiểu", fieldtype="Float", insert_after="omni_moq_step", default="5"),
		],
		"Warehouse": [
			dict(fieldname="latitude", label="Vĩ độ", fieldtype="Float", insert_after="warehouse_name", precision="6"),
			dict(fieldname="longitude", label="Kinh độ", fieldtype="Float", insert_after="latitude", precision="6"),
		],
		"Address": [
			dict(fieldname="latitude", label="Vĩ độ", fieldtype="Float", insert_after="country", precision="6"),
			dict(fieldname="longitude", label="Kinh độ", fieldtype="Float", insert_after="latitude", precision="6"),
		],
		"Purchase Order": [
			dict(fieldname="omni_purchase_plan", label="Kế hoạch mua hàng (AI)", fieldtype="Link", options="Purchase Plan",
				insert_after="supplier", read_only=1, no_copy=1, in_standard_filter=1),
		],
		"POS Invoice": [
			dict(fieldname="omni_applied_promo_label", label="Ưu đãi đang áp dụng", fieldtype="Data",
				insert_after="coupon_code", read_only=1, no_copy=1),
			dict(fieldname="omni_applied_coupon_code", label="Mã Coupon áp dụng", fieldtype="Data",
				insert_after="omni_applied_promo_label", read_only=1, no_copy=1),
			dict(fieldname="omni_promo_discount_amount", label="Tiền tiết kiệm từ ưu đãi", fieldtype="Currency",
				insert_after="omni_applied_coupon_code", read_only=1, no_copy=1),
		],
		"Retail Store": [
			dict(fieldname="omni_monthly_target", label="Mục tiêu doanh thu tháng", fieldtype="Currency",
				insert_after="manager", default="0"),
		],
	}
	create_custom_fields(fields, update=True)


def ensure_company():
	if frappe.db.count("Company"):
		return
	from frappe.desk.page.setup_wizard.setup_wizard import setup_complete

	year = getdate().year
	frappe.flags.mute_emails = True
	result = setup_complete(
		{
			"currency": "VND",
			"full_name": "Quản trị hệ thống",
			"company_name": COMPANY_NAME,
			"timezone": "Asia/Ho_Chi_Minh",
			"company_abbr": COMPANY_ABBR,
			"industry": "Retail",
			"country": "Vietnam",
			"fy_start_date": f"{year}-01-01",
			"fy_end_date": f"{year}-12-31",
			"language": "english",
			"company_tagline": "Thời trang đa kênh",
			"email": "admin@clothshop.local",
			"password": "admin",
			"chart_of_accounts": "Standard",
		}
	)
	if not frappe.db.count("Company"):
		frappe.throw(f"Setup wizard thất bại: {result}")
	frappe.db.commit()


def ensure_fiscal_years():
	year = getdate().year
	for y in (year - 2, year - 1, year, year + 1):
		if frappe.db.exists("Fiscal Year", {"year_start_date": f"{y}-01-01"}):
			continue
		frappe.get_doc(
			{"doctype": "Fiscal Year", "year": str(y), "year_start_date": f"{y}-01-01", "year_end_date": f"{y}-12-31"}
		).insert(ignore_permissions=True)


def ensure_payment_modes():
	c = masters.company()
	comp = frappe.get_doc("Company", c)
	cash_account = comp.default_cash_account or frappe.db.get_value(
		"Account", {"company": c, "account_type": "Cash", "is_group": 0}, "name"
	)
	bank_account = comp.default_bank_account or frappe.db.get_value(
		"Account", {"company": c, "account_type": "Bank", "is_group": 0}, "name"
	)
	if not bank_account:
		parent = frappe.db.get_value("Account", {"company": c, "account_type": "Bank", "is_group": 1}, "name")
		bank_account = (
			frappe.get_doc(
				{
					"doctype": "Account",
					"account_name": "Tài khoản ngân hàng",
					"parent_account": parent,
					"company": c,
					"account_type": "Bank",
					"is_group": 0,
				}
			)
			.insert(ignore_permissions=True)
			.name
		)
	if not comp.default_bank_account:
		frappe.db.set_value("Company", c, "default_bank_account", bank_account)

	for name, typ, account in (("Tiền mặt", "Cash", cash_account), ("Chuyển khoản", "Bank", bank_account)):
		if not frappe.db.exists("Mode of Payment", name):
			frappe.get_doc({"doctype": "Mode of Payment", "mode_of_payment": name, "type": typ, "enabled": 1}).insert(
				ignore_permissions=True
			)
		mop = frappe.get_doc("Mode of Payment", name)
		if not any(a.company == c for a in mop.accounts):
			mop.append("accounts", {"company": c, "default_account": account})
			mop.save(ignore_permissions=True)


def _set_single(doctype, values):
	doc = frappe.get_single(doctype)
	changed = False
	for k, v in values.items():
		if doc.meta.has_field(k) and doc.get(k) != v:
			doc.set(k, v)
			changed = True
	if changed:
		doc.flags.ignore_mandatory = True
		doc.save(ignore_permissions=True)


def ensure_settings(central):
	_set_single(
		"Stock Settings",
		{
			"default_warehouse": central,
			"allow_negative_stock": 0,
			"enable_stock_reservation": 1,
			"auto_reserve_serial_and_batch": 1,
			"pick_serial_and_batch_based_on": "FIFO",
			"auto_create_serial_and_batch_bundle_for_outward": 1,
		},
	)
	_set_single("Accounts Settings", {"unlink_advance_payment_on_cancelation_of_order": 1})

	s = frappe.get_single("Omni Retail Settings")
	defaults = {
		"central_warehouse": central,
		"cod_mode_of_payment": "Tiền mặt",
		"transfer_mode_of_payment": "Chuyển khoản",
		"bank_transfer_info": "",
		"pickup_expiry_days": 5,
		"return_window_days": 7,
		"max_delivery_attempts": 3,
		"default_shipper_max_orders": 5,
		"ai_enabled": 1,
		"ai_model": frappe.conf.get("openrouter_model") or "deepseek/deepseek-chat",
		"ai_base_url": "https://openrouter.ai/api/v1",
		"schedule": "Hằng tuần (thứ Hai)",
		"min_ai_factor": 0.3,
		"max_ai_factor": 3,
		"history_weeks": 78,
		"cover_days": 30,
		"safety_days": 7,
		"default_lead_time_days": 7,
	}
	changed = False
	for k, v in defaults.items():
		if not s.get(k):
			s.set(k, v)
			changed = True
	if changed:
		s.save(ignore_permissions=True)
	ensure_vietqr_settings(s)


def ensure_vietqr_settings(settings=None):
	if settings is None:
		settings = frappe.get_single("Omni Retail Settings")
	defaults = {
		"vietqr_bank_id": "MB",
		"vietqr_account_no": "0901234567",
		"vietqr_account_name": "CLOTHSHOP OMNI RETAIL",
	}
	changed = False
	for fieldname, value in defaults.items():
		if not (settings.get(fieldname) or "").strip():
			settings.set(fieldname, value)
			changed = True
	if changed:
		settings.save(ignore_permissions=True)


def ensure_item_attributes():
	specs = {
		"Kích cỡ": [("S", "S"), ("M", "M"), ("L", "L"), ("XL", "XL")],
		"Màu": [("Đen", "DEN"), ("Trắng", "TRG"), ("Xanh navy", "NVY"), ("Be", "BE"), ("Đỏ", "DO"), ("Xám", "XAM")],
	}
	for attr, values in specs.items():
		if frappe.db.exists("Item Attribute", attr):
			doc = frappe.get_doc("Item Attribute", attr)
		else:
			doc = frappe.get_doc({"doctype": "Item Attribute", "attribute_name": attr})
		existing = {v.attribute_value for v in doc.item_attribute_values}
		abbrs = {v.abbr for v in doc.item_attribute_values}
		added = False
		for value, ab in values:
			if value not in existing and ab not in abbrs:
				doc.append("item_attribute_values", {"attribute_value": value, "abbr": ab})
				added = True
		if added or doc.is_new():
			doc.save(ignore_permissions=True)


def ensure_checkout_gateway():
	"""Webshop chỉ bật nút Đặt hàng khi có Payment Gateway Account. Hệ thống không dùng cổng thanh toán
	(COD / chuyển khoản xác nhận tay) nên khai báo một gateway hình thức."""
	c = masters.company()
	gateway = "COD - Chuyển khoản"
	if not frappe.db.exists("Payment Gateway", gateway):
		frappe.get_doc({"doctype": "Payment Gateway", "gateway": gateway}).insert(ignore_permissions=True)
	name = frappe.db.get_value("Payment Gateway Account", {"payment_gateway": gateway}, "name")
	if not name:
		account = frappe.get_cached_value("Company", c, "default_bank_account") or frappe.db.get_value(
			"Account", {"company": c, "account_type": "Bank", "is_group": 0}, "name"
		)
		name = (
			frappe.get_doc(
				{
					"doctype": "Payment Gateway Account",
					"payment_gateway": gateway,
					"payment_account": account,
					"currency": frappe.get_cached_value("Company", c, "default_currency"),
					"is_default": 1,
				}
			)
			.insert(ignore_permissions=True)
			.name
		)
	return name


def ensure_webshop():
	c = masters.company()
	gateway_account = ensure_checkout_gateway()
	values = {
		"enabled": 1,
		"company": c,
		"price_list": masters.selling_price_list(),
		"default_customer_group": frappe.db.get_value("Customer Group", {"is_group": 0}, "name"),
		"quotation_series": "SAL-QTN-.YYYY.-",
		"payment_gateway_account": gateway_account,
		"enable_checkout": 1,
		"payment_success_url": "Orders",
		"show_price": 1,
		"show_stock_availability": 1,
		"show_quantity_in_website": 0,
		"enable_variants": 1,
		"allow_items_not_in_stock": 0,
		"show_apply_coupon_code_in_website": 1,
		"enable_wishlist": 1,
		"products_per_page": 12,
	}
	_set_single("Webshop Settings", values)
	# "index" = trang chủ riêng www/index.html. Không đặt default_portal_home: Frappe xét giá trị này
	# trước hook get_website_user_home_page, nên đặt sẽ làm shipper không vào được /shipper.
	_set_single("Website Settings", {"home_page": "index", "app_name": COMPANY_NAME})
	_set_single("Portal Settings", {"default_portal_home": ""})


def ensure_loyalty_program():
	name = "Thành viên ClothShop"
	if frappe.db.exists("Loyalty Program", name):
		return
	c = masters.company()
	comp = frappe.get_cached_doc("Company", c)
	expense = frappe.db.get_value(
		"Account", {"company": c, "root_type": "Expense", "is_group": 0, "account_name": ["like", "%Marketing%"]}, "name"
	) or frappe.db.get_value("Account", {"company": c, "root_type": "Expense", "is_group": 0}, "name")
	frappe.get_doc(
		{
			"doctype": "Loyalty Program",
			"loyalty_program_name": name,
			"loyalty_program_type": "Multiple Tier Program",
			"from_date": f"{getdate().year - 2}-01-01",
			"auto_opt_in": 1,
			"company": c,
			"conversion_factor": 100,  # 1 điểm = 100đ khi đổi
			"expiry_duration": 365,
			"expense_account": expense,
			"cost_center": comp.cost_center,
			"collection_rules": [
				{"tier_name": "Bạc", "collection_factor": 10000, "min_spent": 0},
				{"tier_name": "Vàng", "collection_factor": 8000, "min_spent": 5000000},
				{"tier_name": "Kim cương", "collection_factor": 5000, "min_spent": 20000000},
			],
		}
	).insert(ignore_permissions=True)


def ensure_seasonal_events():
	y = getdate().year
	events = [
		("Mùa đông (miền Bắc lạnh)", "Mùa vụ", f"{y}-11-01", f"{y + 1}-02-15", 1, "Áo khoác, Áo len, Quần dài",
			"Thời tiết lạnh: nhu cầu áo khoác, áo len tăng mạnh; áo thun, quần short, váy giảm."),
		("Mùa hè", "Mùa vụ", f"{y}-04-15", f"{y}-08-31", 1, "Áo thun, Quần short, Váy đầm",
			"Nắng nóng: áo thun, quần short, váy đầm bán chạy; đồ giữ ấm gần như không bán."),
		("Tựu trường", "Sự kiện mua sắm", f"{y}-08-10", f"{y}-09-10", 1, "Áo sơ mi, Quần dài",
			"Học sinh, sinh viên mua sơ mi và quần dài."),
		("Quốc tế Phụ nữ 8/3", "Lễ tết", f"{y}-03-01", f"{y}-03-08", 1, "Váy đầm", "Nhu cầu quà tặng, váy đầm tăng."),
		("Sale 11.11", "Sự kiện mua sắm", f"{y}-11-08", f"{y}-11-12", 1, "", "Ngày hội mua sắm online, đơn online tăng mạnh."),
		("Black Friday", "Sự kiện mua sắm", f"{y}-11-23", f"{y}-11-30", 1, "", "Khuyến mãi lớn toàn ngành, nhu cầu tăng trên mọi dòng hàng."),
		("Giáng sinh & Năm mới", "Lễ tết", f"{y}-12-15", f"{y + 1}-01-02", 1, "Áo len, Áo khoác, Váy đầm", "Mua sắm đi chơi lễ, quà tặng."),
		# Tết âm lịch không trùng ngày dương hằng năm -> khai báo theo từng năm
		("Tết Nguyên đán 2027", "Lễ tết", "2027-01-10", "2027-02-05", 0, "",
			"Mua sắm quần áo mới trước Tết (mùng 1 là 06/02/2027): cao điểm 3-4 tuần trước Tết, sau Tết nhu cầu giảm sâu 2 tuần."),
	]
	for name, typ, start, end, recurring, groups, note in events:
		if frappe.db.exists("Seasonal Event", name):
			continue
		frappe.get_doc(
			{
				"doctype": "Seasonal Event", "event_name": name, "event_type": typ, "from_date": start, "to_date": end,
				"recurring_yearly": recurring, "affected_item_groups": groups, "impact_note": note, "is_active": 1,
			}
		).insert(ignore_permissions=True)


def ensure_role_profiles():
	for name, roles in ROLE_PROFILES.items():
		roles = [r for r in roles if frappe.db.exists("Role", r)]
		if frappe.db.exists("Role Profile", name):
			doc = frappe.get_doc("Role Profile", name)
			if {r.role for r in doc.roles} == set(roles):
				continue
			doc.set("roles", [{"role": r} for r in roles])
		else:
			doc = frappe.get_doc({"doctype": "Role Profile", "role_profile": name, "roles": [{"role": r} for r in roles]})
			doc.name = name
		# Role Profile khóa chứng từ khi xếp hàng cập nhật user; gỡ khóa còn sót từ lần chạy dở
		try:
			doc.unlock()
		except Exception:
			pass
		doc.save(ignore_permissions=True) if frappe.db.exists("Role Profile", name) else doc.insert(ignore_permissions=True)
		frappe.db.commit()


def _grant(doctype, role, rights):
	from frappe.permissions import add_permission, update_permission_property

	if not frappe.db.exists("DocType", doctype):
		return
	if not frappe.db.exists("Custom DocPerm", {"parent": doctype, "role": role, "permlevel": 0}):
		add_permission(doctype, role, 0)
	for right in rights:
		update_permission_property(doctype, role, 0, right, 1, validate=False)


def ensure_permissions():
	full = ("read", "write", "create", "submit", "cancel", "print", "report", "email")
	entry = ("read", "write", "create", "submit", "print", "report")
	read = ("read", "print", "report")
	# bán tại quầy
	# POS trừ kho theo lô -> người bán cần quyền tạo Serial and Batch Bundle
	for dt in ("POS Invoice", "POS Opening Entry", "POS Closing Entry", "Serial and Batch Bundle"):
		_grant(dt, ROLE_SALES_STAFF, entry)
		_grant(dt, ROLE_STORE_MANAGER, full)
	for dt in ("POS Profile", "Mode of Payment", "Loyalty Program", "Pricing Rule", "Coupon Code", "Sales Invoice",
			"Delivery Note", "Payment Entry", "Batch", "Warehouse", "Item Price", "Price List", "Company",
			"Sales Taxes and Charges Template"):
		_grant(dt, ROLE_SALES_STAFF, read)
	for dt in ("POS Profile", "Mode of Payment", "Company", "Sales Taxes and Charges Template", "Price List"):
		_grant(dt, ROLE_STORE_MANAGER, read)
	_grant("Item Price", ROLE_STORE_MANAGER, ("read", "write", "create", "print", "report"))
	# khuyến mãi do quản lý điểm bán phụ trách
	for dt in ("Pricing Rule", "Promotional Scheme", "Coupon Code", "Loyalty Program"):
		_grant(dt, ROLE_STORE_MANAGER, ("read", "write", "create", "delete", "print", "report"))
	_grant("Material Request", ROLE_STORE_MANAGER, entry)
	_grant("Retail Store", ROLE_STORE_MANAGER, ("read", "write", "print", "report"))
	_grant("Material Request", ROLE_SALES_STAFF, read)
	_grant("Purchase Plan", ROLE_STORE_MANAGER, ("read", "write", "create", "print", "report"))
	_grant("Purchase Order", ROLE_STORE_MANAGER, ("read", "write", "create", "submit", "print", "report"))
	# quản lý kho: đồng bộ đầy đủ quyền đọc/tạo/duyệt toàn bộ chuỗi cung ứng & tồn kho
	_grant("Purchase Plan", ROLE_WAREHOUSE_MANAGER, ("read", "write", "create", "delete", "print", "report", "email", "export", "share"))
	for dt in ("Purchase Order", "Lot Receipt", "Purchase Receipt", "Transfer Plan", "Stock Entry", "Material Request", "Stock Reconciliation"):
		_grant(dt, ROLE_WAREHOUSE_MANAGER, ("read", "write", "create", "submit", "cancel", "print", "report", "email"))
	for dt in ("Batch", "Warehouse", "Item", "Seasonal Event"):
		_grant(dt, ROLE_WAREHOUSE_MANAGER, ("read", "write", "create", "print", "report"))
	_grant("Bin", ROLE_WAREHOUSE_MANAGER, ("read", "report"))
	_grant("Return Request", ROLE_WAREHOUSE_MANAGER, read)
	# quản lý kho: quản lý bảng giá mua, thêm mới NCC và đọc chứng từ tham chiếu đối soát COD / hoàn hàng
	for dt in ("Item Price", "Supplier"):
		_grant(dt, ROLE_WAREHOUSE_MANAGER, ("read", "write", "create", "print", "report"))
	for dt in ("Sales Invoice", "Payment Entry", "Mode of Payment", "Price List", "Company", "Account", "Delivery Note", "Retail Store", "Stock Ledger Entry"):
		_grant(dt, ROLE_WAREHOUSE_MANAGER, read)
	# nhân viên bán hàng: đồng bộ đầy đủ quyền POS, BOPIS (Sales Order), BORIS (Return Request) & khách hàng
	for dt in ("Sales Order", "Delivery Note", "Stock Reservation Entry"):
		_grant(dt, ROLE_SALES_STAFF, entry)
	for dt in ("Return Request", "Customer"):
		_grant(dt, ROLE_SALES_STAFF, ("read", "write", "create", "print", "report"))
	for dt in ("Item", "Bin", "Mode of Payment", "Retail Store", "POS Profile"):
		_grant(dt, ROLE_SALES_STAFF, read)
	# khách trên Webshop: chỉ đọc hồ sơ của chính mình (giới hạn trong omni_retail/permissions.py)
	if frappe.db.exists("Role", "Customer"):
		_grant("Customer", "Customer", ("read",))

	# Khóa phân quyền Page omni-dashboard: chỉ System Manager và Quản lý điểm bán lẻ
	if frappe.db.exists("Page", "omni-dashboard"):
		dash_page = frappe.get_doc("Page", "omni-dashboard")
		allowed = ["System Manager", ROLE_STORE_MANAGER]
		existing = [r.role for r in dash_page.roles]
		if existing != allowed:
			dash_page.set("roles", [{"role": r} for r in allowed if frappe.db.exists("Role", r)])
			dash_page.save(ignore_permissions=True)


def ensure_pos_access():
	"""Đảm bảo Nhân viên bán hàng và Quản lý điểm bán lẻ truy cập & thấy lối tắt /app/point-of-sale."""
	# 1. Bật domain Retail trong Domain Settings (Page point-of-sale có restrict_to_domain='Retail';
	#    nếu không bật, Workspace sẽ ẩn shortcut POS với mọi tài khoản ngoài Administrator).
	if frappe.db.exists("Domain", "Retail"):
		ds = frappe.get_single("Domain Settings")
		active = {d.domain for d in ds.active_domains}
		if "Retail" not in active:
			ds.append("active_domains", {"domain": "Retail"})
			ds.save(ignore_permissions=True)

	# 2. Gắn trực tiếp 2 role vào Page 'point-of-sale'
	if frappe.db.exists("Page", "point-of-sale"):
		page = frappe.get_doc("Page", "point-of-sale")
		existing_roles = {r.role for r in page.roles}
		changed = False
		for role in (ROLE_SALES_STAFF, ROLE_STORE_MANAGER):
			if frappe.db.exists("Role", role) and role not in existing_roles:
				page.append("roles", {"role": role})
				changed = True
		if changed:
			page.save(ignore_permissions=True)

	# 3. Đảm bảo quyền đọc POS Profile / thuế cho cả 2 role
	read = ("read", "print", "report")
	for role in (ROLE_SALES_STAFF, ROLE_STORE_MANAGER):
		for dt in ("POS Profile", "Mode of Payment", "Company", "Sales Taxes and Charges Template"):
			_grant(dt, role, read)


def ensure_stock_report_access():
	"""Tắt chế độ Prepared Report trên Stock Balance để hiển thị tồn kho realtime ngay khi mở,
	đồng thời mở quyền xem báo cáo Tồn kho cho cả 3 vai trò vận hành trên Desk."""
	if frappe.db.exists("Report", "Stock Balance"):
		frappe.db.set_value(
			"Report",
			"Stock Balance",
			{"prepared_report": 0, "disable_prepared_report_automation": 1},
			update_modified=False,
		)
		existing_roles = set(
			frappe.get_all(
				"Has Role",
				filters={"parenttype": "Report", "parent": "Stock Balance"},
				pluck="role",
			)
		)
		idx = len(existing_roles)
		for role in (ROLE_WAREHOUSE_MANAGER, ROLE_STORE_MANAGER, ROLE_SALES_STAFF):
			if frappe.db.exists("Role", role) and role not in existing_roles:
				idx += 1
				frappe.get_doc(
					{
						"doctype": "Has Role",
						"parent": "Stock Balance",
						"parenttype": "Report",
						"parentfield": "roles",
						"idx": idx,
						"role": role,
					}
				).db_insert()
	for dt in ("Stock Ledger Entry", "Bin", "Item"):
		_grant(dt, ROLE_SALES_STAFF, ("read", "report"))
	# Đảm bảo tất cả liên kết Report trên Workspace trỏ vào /app/query-report/<Report> thay vì Report Builder rỗng
	frappe.db.sql(
		"""
		UPDATE `tabWorkspace Link`
		SET is_query_report = 1
		WHERE parent IN ('Điểm bán lẻ', 'Kho & Mua hàng') AND link_type = 'Report'
		"""
	)


def _workspace(name, icon, roles, shortcuts, cards):
	"""shortcuts: [(label, type, link_to, extra)]; cards: [(card label, [(label, link_type, link_to)])]"""
	content = [{"id": frappe.generate_hash(length=10), "type": "header", "data": {"text": f'<span class="h4"><b>{name}</b></span>', "col": 12}}]
	sc_rows, link_rows = [], []
	for label, typ, link_to, extra in shortcuts:
		if typ == "DocType" and not frappe.db.exists("DocType", link_to):
			continue
		row = {"label": label, "type": typ, "link_to": link_to, "color": "Grey"}
		row.update(extra or {})
		sc_rows.append(row)
		content.append({"id": frappe.generate_hash(length=10), "type": "shortcut", "data": {"shortcut_name": label, "col": 3}})
	content.append({"id": frappe.generate_hash(length=10), "type": "spacer", "data": {"col": 12}})
	for card, links in cards:
		links = [l for l in links if frappe.db.exists(l[1], l[2])]
		if not links:
			continue
		link_rows.append({"type": "Card Break", "label": card, "link_count": len(links)})
		for label, link_type, link_to in links:
			link_rows.append(
				{
					"type": "Link",
					"label": label,
					"link_type": link_type,
					"link_to": link_to,
					"is_query_report": 1 if link_type == "Report" else 0,
				}
			)
		content.append({"id": frappe.generate_hash(length=10), "type": "card", "data": {"card_name": card, "col": 4}})

	exists = frappe.db.exists("Workspace", name)
	if exists:
		doc = frappe.get_doc("Workspace", name)
	else:
		doc = frappe.get_doc({"doctype": "Workspace", "label": name, "title": name, "name": name})
	doc.update({"module": "Omni Retail", "icon": icon, "public": 1, "is_hidden": 0, "content": json.dumps(content, ensure_ascii=False)})
	doc.set("roles", [{"role": r} for r in roles])
	doc.set("shortcuts", sc_rows)
	doc.set("links", link_rows)
	doc.flags.ignore_links = True
	doc.save(ignore_permissions=True) if exists else doc.insert(ignore_permissions=True)


def ensure_workspaces():
	from omni_retail.constants import PENDING, PROCESSING, READY_PICKUP

	def so_filter(status):
		return {"stats_filter": json.dumps({"omni_is_online": 1, "omni_status": status, "docstatus": 1}, ensure_ascii=False)}

	_workspace(
		"Điểm bán lẻ", "retail", [ROLE_STORE_MANAGER, ROLE_SALES_STAFF, "System Manager"],
		[
			("Bán tại quầy (POS)", "Page", "point-of-sale", None),
			("Đơn chờ xác nhận", "DocType", "Sales Order", so_filter(PENDING)),
			("Đơn đang xử lý", "DocType", "Sales Order", so_filter(PROCESSING)),
			("Đơn chờ khách đến nhận", "DocType", "Sales Order", so_filter(READY_PICKUP)),
			("Khách hàng", "DocType", "Customer", None),
			("Yêu cầu chuyển hàng từ kho", "DocType", "Material Request", None),
			("Chương trình khuyến mãi", "DocType", "Promotional Scheme", None),
			("Mã coupon", "DocType", "Coupon Code", None),
		],
		[
			("Bán hàng", [("Đơn hàng", "DocType", "Sales Order"), ("Hóa đơn POS", "DocType", "POS Invoice"),
				("Mở ca POS", "DocType", "POS Opening Entry"), ("Đóng ca POS", "DocType", "POS Closing Entry"),
				("Khách hàng", "DocType", "Customer")]),
			("Ưu đãi", [("Chương trình khuyến mãi", "DocType", "Promotional Scheme"), ("Quy tắc giá", "DocType", "Pricing Rule"),
				("Mã coupon", "DocType", "Coupon Code"), ("Chương trình tích điểm", "DocType", "Loyalty Program")]),
			("Điểm bán & tồn kho", [("Điểm bán lẻ", "DocType", "Retail Store"), ("Tồn kho", "Report", "Stock Balance"),
				("Yêu cầu chuyển hàng", "DocType", "Material Request"), ("Doanh số theo sản phẩm", "Report", "Item-wise Sales Register")]),
		],
	)
	_workspace(
		"Kho & Mua hàng", "stock", [ROLE_WAREHOUSE_MANAGER, "System Manager"],
		[
			("Kế hoạch mua hàng (AI)", "DocType", "Purchase Plan", None),
			("Kế hoạch chuyển hàng", "DocType", "Transfer Plan", None),
			("Đơn nhập hàng (PO)", "DocType", "Purchase Order", None),
			("Nhập hàng theo lô", "DocType", "Lot Receipt", None),
			("Phiếu nhập kho", "DocType", "Purchase Receipt", None),
			("Phiếu xuất/chuyển kho", "DocType", "Stock Entry", None),
			("Yêu cầu chuyển hàng", "DocType", "Material Request", None),
			("Sản phẩm", "DocType", "Item", None),
			("Lô sản phẩm", "DocType", "Batch", None),
			("Nhà cung cấp", "DocType", "Supplier", None),
		],
		[
			("Hàng hóa", [("Sản phẩm", "DocType", "Item"), ("Dòng sản phẩm", "DocType", "Item Group"),
				("Lô sản phẩm", "DocType", "Batch"), ("Bảng giá", "DocType", "Item Price")]),
			("Nhập - xuất kho", [("Nhập hàng theo lô", "DocType", "Lot Receipt"), ("Đơn nhập hàng", "DocType", "Purchase Order"), ("Phiếu nhập kho", "DocType", "Purchase Receipt"),
				("Phiếu xuất/chuyển kho", "DocType", "Stock Entry"), ("Phiếu giao hàng", "DocType", "Delivery Note"),
				("Kho", "DocType", "Warehouse"), ("Tồn kho", "Report", "Stock Balance"), ("Sổ kho", "Report", "Stock Ledger")]),
			("AI dự báo & mua hàng", [("Kế hoạch mua hàng", "DocType", "Purchase Plan"), ("Kế hoạch chuyển hàng", "DocType", "Transfer Plan"),
				("Sự kiện / mùa vụ", "DocType", "Seasonal Event"),
				("Nhà cung cấp", "DocType", "Supplier"), ("Cấu hình Omni Retail", "DocType", "Omni Retail Settings")]),
		],
	)


def ensure_store_geo_data():
	"""Cập nhật khu vực & tọa độ mẫu cho 3 chi nhánh hiện có nếu còn trống."""
	defaults = {
		"ClothShop Quận 1": {"city": "TP. Hồ Chí Minh", "district": "Quận 1", "latitude": 10.7731, "longitude": 106.7030},
		"ClothShop Hải Châu": {"city": "Đà Nẵng", "district": "Quận Hải Châu", "latitude": 16.0604, "longitude": 108.2213},
		"ClothShop Cầu Giấy": {"city": "Hà Nội", "district": "Quận Cầu Giấy", "latitude": 21.0368, "longitude": 105.7826},
	}
	for store_name, vals in defaults.items():
		if not frappe.db.exists("Retail Store", store_name):
			continue
		cur = frappe.db.get_value("Retail Store", store_name, list(vals.keys()), as_dict=True) or {}
		updates = {k: v for k, v in vals.items() if not cur.get(k)}
		if updates:
			frappe.db.set_value("Retail Store", store_name, updates, update_modified=False)


def ensure_central_warehouse_geo_data():
	central = frappe.db.get_single_value("Omni Retail Settings", "central_warehouse")
	if not central or not frappe.db.exists("Warehouse", central):
		return
	warehouse = frappe.get_doc("Warehouse", central)
	updates = {}
	if not warehouse.get("latitude"):
		updates["latitude"] = 10.7769
	if not warehouse.get("longitude"):
		updates["longitude"] = 106.7009
	if updates:
		frappe.db.set_value("Warehouse", central, updates, update_modified=False)


def ensure_return_request_shortcut():
	"""Thêm lối tắt Yêu cầu trả hàng / hoàn tiền (BORIS) vào Workspace Điểm bán lẻ."""
	if not frappe.db.exists("DocType", "Return Request"):
		return
	label = "Yêu cầu trả hàng / hoàn tiền"
	for name in ("Điểm bán lẻ",):
		if not frappe.db.exists("Workspace", name):
			continue
		workspace = frappe.get_doc("Workspace", name)
		if any(row.type == "DocType" and row.link_to == "Return Request" for row in workspace.shortcuts):
			continue
		workspace.append(
			"shortcuts",
			{
				"label": label,
				"type": "DocType",
				"link_to": "Return Request",
				"color": "Orange",
				"stats_filter": json.dumps({"status": ["in", ["Chờ duyệt", "Chờ shipper lấy hàng hoàn", "Shipper đang lấy hàng hoàn", "Chờ nhận hàng hoàn", "Chờ hoàn tiền"]]}, ensure_ascii=False),
			},
		)
		content = json.loads(workspace.content or "[]")
		index = next(
			(i for i, block in enumerate(content) if block.get("type") == "spacer"),
			len(content),
		)
		content.insert(
			index,
			{
				"id": frappe.generate_hash(length=10),
				"type": "shortcut",
				"data": {"shortcut_name": label, "col": 3},
			},
		)
		workspace.content = json.dumps(content, ensure_ascii=False)
		workspace.flags.ignore_links = True
		workspace.save(ignore_permissions=True)


def ensure_dashboard_workspace_shortcut():
	label = "Bảng điều hành"
	# Bảng điều hành (omni-dashboard) chỉ cấp quyền cho Quản lý điểm bán lẻ & System Manager;
	# gỡ lối tắt khỏi Workspace Kho & Mua hàng nếu còn sót để Quản lý kho không bấm vào trang bị chặn.
	if frappe.db.exists("Workspace", "Kho & Mua hàng"):
		wh_ws = frappe.get_doc("Workspace", "Kho & Mua hàng")
		kept_shortcuts = [
			row for row in wh_ws.shortcuts if not (row.type == "Page" and row.link_to == "omni-dashboard")
		]
		wh_content = json.loads(wh_ws.content or "[]")
		kept_content = [
			block
			for block in wh_content
			if not (block.get("type") == "shortcut" and (block.get("data") or {}).get("shortcut_name") == label)
		]
		if len(kept_shortcuts) != len(wh_ws.shortcuts) or len(kept_content) != len(wh_content):
			wh_ws.set("shortcuts", kept_shortcuts)
			wh_ws.content = json.dumps(kept_content, ensure_ascii=False)
			wh_ws.flags.ignore_links = True
			wh_ws.save(ignore_permissions=True)

	for name in ("Điểm bán lẻ",):
		if not frappe.db.exists("Workspace", name):
			continue

		workspace = frappe.get_doc("Workspace", name)
		if any(
			row.type == "Page" and row.link_to == "omni-dashboard"
			for row in workspace.shortcuts
		):
			continue

		workspace.append(
			"shortcuts",
			{"label": label, "type": "Page", "link_to": "omni-dashboard", "color": "Grey"},
		)
		content = json.loads(workspace.content or "[]")
		index = next(
			(i for i, block in enumerate(content) if block.get("type") == "spacer"),
			len(content),
		)
		content.insert(
			index,
			{
				"id": frappe.generate_hash(length=10),
				"type": "shortcut",
				"data": {"shortcut_name": label, "col": 3},
			},
		)
		workspace.content = json.dumps(content, ensure_ascii=False)
		workspace.flags.ignore_links = True
		workspace.save(ignore_permissions=True)


def ensure_pos_shipper_shortcut():
	"""Thêm lối tắt quản lý Shipper theo chi nhánh POS vào Workspace Điểm bán lẻ."""
	if not frappe.db.exists("DocType", "POS Shipper"):
		return
	label = "Shipper theo POS"
	for name in ("Điểm bán lẻ",):
		if not frappe.db.exists("Workspace", name):
			continue
		workspace = frappe.get_doc("Workspace", name)
		if any(row.type == "DocType" and row.link_to == "POS Shipper" for row in workspace.shortcuts):
			continue
		workspace.append(
			"shortcuts",
			{
				"label": label,
				"type": "DocType",
				"link_to": "POS Shipper",
				"color": "Blue",
				"stats_filter": json.dumps({"is_active": 1}, ensure_ascii=False),
			},
		)
		content = json.loads(workspace.content or "[]")
		index = next(
			(i for i, block in enumerate(content) if block.get("type") == "spacer"),
			len(content),
		)
		content.insert(
			index,
			{
				"id": frappe.generate_hash(length=10),
				"type": "shortcut",
				"data": {"shortcut_name": label, "col": 3},
			},
		)
		workspace.content = json.dumps(content, ensure_ascii=False)
		workspace.flags.ignore_links = True
		workspace.save(ignore_permissions=True)

	if (
		frappe.db.exists("User", "shipper@clothshop.local")
		and frappe.db.exists("Retail Store", "ClothShop Quận 1")
		and not frappe.db.exists("POS Shipper", {"shipper_user": "shipper@clothshop.local"})
	):
		frappe.get_doc(
			{
				"doctype": "POS Shipper",
				"shipper_user": "shipper@clothshop.local",
				"retail_store": "ClothShop Quận 1",
				"is_active": 1,
				"can_accept_orders": 1,
				"max_active_orders": 5,
				"priority": 10,
			}
		).insert(ignore_permissions=True)


def ensure_language():
	_set_single("System Settings", {"language": "vi", "time_zone": "Asia/Ho_Chi_Minh", "enable_onboarding": 0})
	frappe.db.set_value("User", "Administrator", "language", "vi")


def ensure_brand_settings():
	"""Đồng bộ tên thương hiệu MODAURA và logo chính thức lên Website Settings."""
	logo = "/assets/omni_retail/images/modaura-logo.jpg"
	brand_html = (
		f'<img src="{logo}" alt="MODAURA" '
		'style="height:34px;border-radius:6px;object-fit:contain;background:#fff;padding:2px 6px;">'
	)
	_set_single(
		"Website Settings",
		{
			"app_name": "MODAURA",
			"title_prefix": "MODAURA",
			"brand_html": brand_html,
			"banner_image": logo,
			"splash_image": logo,
			"favicon": logo,
			"copyright": "MODAURA",
		},
	)


def ensure_email_account():
	"""Tài khoản email gửi đi mặc định (dev: Mailpit, không cần xác thực). Đổi sang SMTP thật trong Email Account."""
	if frappe.db.exists("Email Account", {"default_outgoing": 1, "enable_outgoing": 1}):
		return
	frappe.get_doc(
		{
			"doctype": "Email Account",
			"email_account_name": "Hệ thống ClothShop",
			"email_id": frappe.conf.get("omni_mail_from") or "noreply@clothshop.local",
			"enable_outgoing": 1,
			"default_outgoing": 1,
			"enable_incoming": 0,
			"smtp_server": frappe.conf.get("omni_mail_server") or "mailpit",
			"smtp_port": cint(frappe.conf.get("omni_mail_port")) or 1025,
			"no_smtp_authentication": 1,
			"use_tls": 0,
			"use_ssl_for_outgoing": 0,
			"always_use_account_email_id_as_sender": 1,
		}
	).insert(ignore_permissions=True)
