app_name = "omni_retail"
app_title = "Omni Retail"
app_publisher = "ClothShop"
app_description = "Omnichannel Retail & Supply Chain on ERPNext"
app_email = "admin@clothshop.local"
app_license = "MIT"

required_apps = ["erpnext", "webshop"]

override_whitelisted_methods = {
	"webshop.webshop.shopping_cart.cart.update_cart": "omni_retail.orders.checkout.update_cart",
}

after_install = "omni_retail.setup.install.after_install"
after_migrate = "omni_retail.setup.install.after_migrate"

# Desk
doctype_js = {
	"Sales Order": "public/js/sales_order.js",
	"Transfer Plan": "public/js/transfer_plan.js",
	"Purchase Receipt": "public/js/purchase_receipt.js",
}

doctype_list_js = {
	"Transfer Plan": "public/js/transfer_plan_list.js",
	"Sales Order": "public/js/sales_order.js",
}

# Website (Webshop): checkout mở rộng + theo dõi đơn
web_include_js = [
	"/assets/omni_retail/js/omni_web.js",
	"/assets/omni_retail/js/storefront.js?v=4",
]
web_include_css = [
	"/assets/omni_retail/css/modaura_tokens.css?v=1",
	"/assets/omni_retail/css/modaura_components.css?v=1",
	"/assets/omni_retail/css/omni_web.css",
	"/assets/omni_retail/css/brand.css",
	"/assets/omni_retail/css/storefront.css?v=4",
]
app_include_js = [
	"/assets/omni_retail/js/desk_guard.js?v=3",
	"/assets/omni_retail/js/omni_dashboard_cache.js?v=2",
	"/assets/omni_retail/js/omni_sidebar.js?v=5",
	"/assets/omni_retail/js/omni_assistant.js",
	"/assets/omni_retail/js/omni_pos.js?v=6",
	"/assets/omni_retail/js/omni_dispatch.js",
]
app_include_css = [
	"/assets/omni_retail/css/modaura_tokens.css?v=1",
	"/assets/omni_retail/css/modaura_components.css?v=1",
	"/assets/omni_retail/css/omni_dashboard.css",
	"/assets/omni_retail/css/brand.css",
	"/assets/omni_retail/css/omni_assistant.css",
	"/assets/omni_retail/css/omni_pos.css?v=5",
	"/assets/omni_retail/css/stock_entry.css?v=1",
]

# Trang chủ: Website Settings.home_page = "index"; điều hướng tự động theo Role khi đăng nhập
get_website_user_home_page = "omni_retail.permissions.website_home_page"
on_session_creation = "omni_retail.permissions.on_session_creation"
before_request = [
	"omni_retail.permissions.enforce_login_home_page",
	"omni_retail.permissions.enforce_operational_desk_lock",
]
website_redirects = [
	{"source": "/all-products", "target": "/shop"},
	{"source": "/cart", "target": "/checkout"},
	{"source": "/ops", "target": "/boss"},
]
website_route_rules = [
	{"from_route": "/login", "to_route": "modaura_login"},
]
# Khách vãng lai vào /orders, /me... được chuyển tới đăng nhập thay vì trang 403;
# vai trò vận hành (quanly, kho, banhang, shipper) không trượt về Desk /app
page_renderer = [
	"omni_retail.guest_redirect.GuestLoginRedirect",
	"omni_retail.guest_redirect.OperationalDeskRedirect",
]

fixtures = [
	{"dt": "Custom Field", "filters": [["fieldname", "like", "omni_%"]]},
	{"dt": "Workspace", "filters": [["module", "=", "Omni Retail"]]},
	{"dt": "Kanban Board", "filters": [["name", "=", "Đơn hàng online"]]},
]

doc_events = {
	"Sales Order": {
		"before_save": "omni_retail.orders.state_machine.validate_before_save",
		"before_validate": "omni_retail.orders.events.sales_order_before_validate",
		"on_submit": "omni_retail.orders.events.sales_order_on_submit",
		"on_update": "omni_retail.orders.state_machine.process_saved_transition",
	},
	"Purchase Receipt": {
		"before_submit": "omni_retail.stock.batch_utils.assign_batches_before_purchase_receipt_submit",
	},
	"Customer": {
		"before_save": "omni_retail.customers.flag_customer_before_save",
	},
}

scheduler_events = {
	"daily": [
		"omni_retail.orders.tasks.expire_pickup_orders",
		"omni_retail.forecasting.tasks.scheduled_run",
		"omni_retail.forecasting.mape.update_expired_plans",
	],
	"cron": {
		# 20:30 hằng ngày (trước 21:00): nhắc shipper nộp tiền COD & gửi báo cáo cho quản lý
		"30 20 * * *": [
			"omni_retail.orders.tasks.send_cod_remittance_reminders",
		],
	},
}

permission_query_conditions = {
	"Customer": "omni_retail.permissions.customer_query_conditions",
	"Sales Order": "omni_retail.permissions.sales_order_query_conditions",
	"POS Shipper": "omni_retail.permissions.pos_shipper_query_conditions",
}
has_permission = {
	"Customer": "omni_retail.permissions.customer_has_permission",
	"Sales Order": "omni_retail.permissions.sales_order_has_permission",
	"POS Shipper": "omni_retail.permissions.pos_shipper_has_permission",
}
