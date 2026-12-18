"""Ngữ cảnh & thanh điều hướng dùng chung cho các cổng Zero-ERP (Boss, Warehouse, POS, Shipper)."""

import frappe

from omni_retail.constants import (
	ROLE_SALES_STAFF,
	ROLE_SHIPPER,
	ROLE_STORE_MANAGER,
	ROLE_WAREHOUSE_MANAGER,
)


def _portal_nav_for_user(user, roles):
	roles_set = set(roles or ())
	is_it = user == "Administrator" or "System Manager" in roles_set

	if is_it:
		return [
			{"key": "boss", "label": "Dashboard Quản trị", "href": "/boss", "icon": "chart"},
			{"key": "warehouse", "label": "Dashboard Kho vận", "href": "/warehouse-hub", "icon": "box"},
			{"key": "store_dash", "label": "Dashboard Chi nhánh", "href": "/store-dashboard", "icon": "store"},
			{"key": "sales_dash", "label": "Dashboard Bán hàng", "href": "/sales-dashboard", "icon": "clipboard"},
			{"key": "pos", "label": "POS bán hàng", "href": "/pos-hub", "icon": "pos"},
			{"key": "shipper", "label": "Giao hàng", "href": "/shipper", "icon": "truck"},
		]

	if ROLE_STORE_MANAGER in roles_set:
		return [
			{"key": "store_dash", "label": "Dashboard Chi nhánh", "href": "/store-dashboard", "icon": "store"},
			{"key": "sales_dash", "label": "Dashboard Bán hàng", "href": "/sales-dashboard", "icon": "clipboard"},
			{"key": "boss", "label": "Dashboard Quản trị", "href": "/boss", "icon": "chart"},
			{"key": "pos", "label": "POS bán hàng", "href": "/pos-hub", "icon": "pos"},
		]

	if ROLE_WAREHOUSE_MANAGER in roles_set:
		return [
			{"key": "overview", "label": "Tổng quan Kho", "href": "/warehouse-hub#overview", "icon": "chart"},
			{"key": "step-1", "label": "1. Nhập hàng & AI", "href": "/warehouse-hub#step-1", "icon": "clipboard"},
			{"key": "step-2", "label": "2. Nhập kho & Lô", "href": "/warehouse-hub#step-2", "icon": "box"},
			{"key": "step-3", "label": "3. Điều chuyển", "href": "/warehouse-hub#step-3", "icon": "truck"},
			{"key": "step-4", "label": "4. Kiểm kê & Hoàn", "href": "/warehouse-hub#step-4", "icon": "return"},
		]

	if ROLE_SALES_STAFF in roles_set:
		return [
			{"key": "sales_dash", "label": "Dashboard Bán hàng", "href": "/sales-dashboard", "icon": "chart"},
			{"key": "quick_pos", "label": "Bán hàng POS", "href": "/pos-hub#quick_pos", "icon": "pos"},
			{"key": "bopis", "label": "Bàn giao BOPIS", "href": "/pos-hub#bopis", "icon": "bag"},
			{"key": "boris", "label": "Đổi trả BORIS", "href": "/pos-hub#boris", "icon": "return"},
			{"key": "close-shift", "label": "Chốt ca POS", "href": "/pos-hub#close-shift", "icon": "cash"},
		]

	if ROLE_SHIPPER in roles_set:
		return [
			{"key": "available", "label": "Đơn chờ nhận", "href": "/shipper#available", "icon": "clipboard"},
			{"key": "mine", "label": "Đang đi giao", "href": "/shipper#mine", "icon": "truck"},
			{"key": "returns", "label": "Lấy hàng hoàn", "href": "/shipper#returns", "icon": "return"},
			{"key": "history", "label": "Lịch sử giao", "href": "/shipper#history", "icon": "check"},
		]

	return []


def _workplace_label(user, roles):
	roles_set = set(roles or ())
	if user == "Administrator" or "System Manager" in roles_set:
		return "Quản trị hệ thống · MODAURA"
	if ROLE_STORE_MANAGER in roles_set:
		managed = frappe.get_all("Retail Store", filters={"manager": user, "is_active": 1}, pluck="store_name")
		if managed:
			return ", ".join(managed)
		return "Quản lý điểm bán lẻ · MODAURA"
	if ROLE_WAREHOUSE_MANAGER in roles_set:
		return "Kho trung tâm · MODAURA"
	if ROLE_SALES_STAFF in roles_set:
		assigned_wh = frappe.db.sql(
			"""
			SELECT pp.warehouse
			FROM `tabPOS Profile User` ppu
			INNER JOIN `tabPOS Profile` pp ON pp.name = ppu.parent AND pp.disabled = 0
			WHERE ppu.user = %s
			ORDER BY ppu.`default` DESC, ppu.creation ASC
			LIMIT 1
			""",
			(user,),
			pluck=True,
		)
		if assigned_wh:
			store_name = frappe.db.get_value("Retail Store", {"warehouse": assigned_wh[0]}, "store_name")
			if store_name:
				return store_name
		return "POS · MODAURA"
	if ROLE_SHIPPER in roles_set:
		return "Giao hàng · MODAURA"
	return "MODAURA"


def _admin_nav_groups(is_admin):
	groups = [
		{
			"title": "Tổng quan",
			"items": [
				{"key": "dashboard", "label": "Dashboard", "href": "#dashboard", "icon": "chart"},
			],
		},
		{
			"title": "Vận hành",
			"items": [
				{"key": "sales", "label": "Kinh doanh", "href": "#sales", "icon": "pos"},
				{"key": "products", "label": "Sản phẩm", "href": "#products", "icon": "tag"},
				{"key": "inventory", "label": "Kho vận", "href": "#inventory", "icon": "box"},
				{"key": "stock-entry", "label": "Yêu cầu chuyển hàng", "href": "#stock-entry", "icon": "truck"},
				{"key": "suppliers", "label": "Nhà cung cấp", "href": "#suppliers", "icon": "store"},
				{"key": "replenishment", "label": "Kế hoạch mua hàng AI", "href": "#replenishment", "icon": "clipboard"},
				{"key": "delivery", "label": "Giao hàng & COD", "href": "#delivery", "icon": "truck"},
			],
		},
		{
			"title": "Quản trị",
			"items": [
				{"key": "finance", "label": "Tài chính", "href": "#finance", "icon": "cash"},
				{"key": "branches", "label": "Chi nhánh", "href": "#branches", "icon": "store"},
				{"key": "reports", "label": "Báo cáo", "href": "#reports", "icon": "clipboard"},
			],
		},
	]
	if is_admin:
		groups.append(
			{
				"title": "Hệ thống",
				"items": [
					{"key": "users", "label": "Người dùng", "href": "#users", "icon": "users"},
					{"key": "system", "label": "Hệ thống", "href": "#system", "icon": "settings"},
				],
			}
		)
		groups.append(
			{
				"title": "Chuyển nhanh",
				"items": [
					{"key": "wh-portal", "label": "Dashboard Kho vận", "href": "/warehouse-hub", "icon": "box"},
					{"key": "store-portal", "label": "Dashboard Chi nhánh", "href": "/store-dashboard", "icon": "store"},
					{"key": "sales-portal", "label": "Dashboard Bán hàng", "href": "/sales-dashboard", "icon": "clipboard"},
					{"key": "pos-portal", "label": "POS bán hàng", "href": "/pos-hub", "icon": "pos"},
					{"key": "shipper-portal", "label": "Giao hàng", "href": "/shipper", "icon": "truck"},
				],
			}
		)
	else:
		groups.append(
			{
				"title": "Dashboard nghiệp vụ",
				"items": [
					{"key": "store-portal", "label": "Dashboard Chi nhánh", "href": "/store-dashboard", "icon": "store"},
					{"key": "sales-portal", "label": "Dashboard Bán hàng", "href": "/sales-dashboard", "icon": "clipboard"},
					{"key": "pos-portal", "label": "POS bán hàng", "href": "/pos-hub", "icon": "pos"},
				],
			}
		)
	return groups


def build_portal_context(context, active_nav, page_title, allowed_roles, current_path="/"):
	"""Kiểm tra quyền & chuẩn bị ngữ cảnh chuẩn cho portal_base.html."""
	user = frappe.session.user
	if user == "Guest":
		frappe.local.flags.redirect_location = f"/login?redirect-to={current_path}"
		raise frappe.Redirect

	roles = set(frappe.get_roles(user))
	if user != "Administrator" and "System Manager" not in roles and not roles.intersection(set(allowed_roles)):
		frappe.throw("Bạn không có quyền mở màn hình này.", frappe.PermissionError)

	is_admin = user == "Administrator" or "System Manager" in roles
	is_boss_console = current_path == "/boss"
	admin_nav_map = {
		"overview": "dashboard" if is_boss_console else "boss",
		"step-1": "warehouse",
		"quick_pos": "pos",
		"available": "shipper",
	}
	context.no_cache = 1
	context.show_sidebar = False
	context.title = page_title
	context.portal_title = page_title
	context.portal_user_name = frappe.utils.get_fullname(user) or user
	context.portal_workplace = _workplace_label(user, roles)
	context.portal_nav = (
		[
			{"key": "dashboard", "label": "Dashboard", "href": "#dashboard", "icon": "chart"},
			{"key": "sales", "label": "Kinh doanh", "href": "#sales", "icon": "pos"},
			{"key": "inventory", "label": "Kho vận", "href": "#inventory", "icon": "box"},
			{"key": "stock-entry", "label": "Chuyển hàng", "href": "#stock-entry", "icon": "truck"},
			{"key": "delivery", "label": "Giao hàng", "href": "#delivery", "icon": "truck"},
		]
		if is_boss_console
		else _portal_nav_for_user(user, roles)
	)
	context.portal_nav_groups = _admin_nav_groups(is_admin) if is_boss_console else []
	context.portal_active_nav = admin_nav_map.get(active_nav, active_nav) if (is_admin or is_boss_console) else active_nav
	context.portal_is_shipper = ROLE_SHIPPER in roles and "System Manager" not in roles
	context.portal_is_admin = is_admin
	context.can_run_forecast = is_admin or ROLE_WAREHOUSE_MANAGER in roles
	return context
