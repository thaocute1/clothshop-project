"""Các tool tra cứu dữ liệu thật trong ERPNext (read-only, có kiểm tra quyền theo vai trò) cho Desk Assistant."""

import frappe
from frappe.utils import add_days, cint, date_diff, flt, fmt_money, getdate, now_datetime, nowdate

from omni_retail.assistant.knowledge import _strip_accents, can_access_scope, portal_action, user_capabilities
from omni_retail.constants import (
	ACTOR_STAFF,
	DONE,
	FAILED,
	PAY_COD,
	PENDING,
	PROCESSING,
	READY_PICKUP,
	READY_SHIP,
	SHIPPING,
)
from omni_retail.orders.state_machine import next_statuses

TOOL_LABELS = {
	"get_online_order_summary": "Đơn hàng online",
	"lookup_sales_order": "Tra cứu đơn hàng",
	"check_item_stock": "Tồn kho sản phẩm",
	"get_pos_shift_status": "Trạng thái ca POS",
	"get_purchase_plans_status": "Kế hoạch mua hàng",
	"get_transfer_plans_status": "Yêu cầu chuyển kho",
	"get_cod_pending_remittance": "Đơn COD chưa đối soát",
	"get_today_sales_summary": "Doanh thu hôm nay",
	"get_revenue_comparison": "So sánh doanh thu & lợi nhuận",
	"get_branch_performance": "Hiệu quả các chi nhánh",
	"get_top_selling_products": "Sản phẩm bán chạy",
	"get_low_stock_and_slow_moving": "Cảnh báo tồn kho & tồn lâu",
	"get_replenishment_alerts": "AI Đề xuất nhập hàng",
	"get_supplier_payables_summary": "Công nợ & Nhà cung cấp",
	"get_delayed_orders_and_diagnostics": "Đơn chậm & chẩn đoán tồn/doanh thu",
	"get_sales_analytics": "Phân tích doanh thu",
	"get_top_selling_and_low_stock": "Sản phẩm bán chạy & sắp hết",
	"get_return_requests_status": "Yêu cầu trả hàng (BORIS)",
	"get_active_promotions": "Khuyến mãi & Coupon",
	"get_shipper_cod_limits": "Hạn mức COD Shipper",
	"get_daily_briefing": "Tổng hợp việc cần xử lý",
}

TOOL_DEFINITIONS = [
	{
		"scope": "sales",
		"schema": {
			"type": "function",
			"function": {
				"name": "get_online_order_summary",
				"description": "Thống kê số lượng đơn hàng online theo từng trạng thái (Chờ xác nhận, Đang xử lý, Sẵn sàng giao hàng, Sẵn sàng nhận tại điểm bán, Giao thất bại) và liệt kê tối đa 5 đơn mới nhất đang Chờ xác nhận.",
				"parameters": {"type": "object", "properties": {}, "required": []},
			},
		},
	},
	{
		"scope": "sales",
		"schema": {
			"type": "function",
			"function": {
				"name": "lookup_sales_order",
				"description": "Tra cứu chi tiết một đơn hàng (Sales Order) theo mã đơn, gồm trạng thái hiện tại, hình thức giao/thanh toán, tổng tiền và các trạng thái kế tiếp hợp lệ mà nhân viên có thể chuyển.",
				"parameters": {
					"type": "object",
					"properties": {
						"order_name": {
							"type": "string",
							"description": "Mã Sales Order, ví dụ SAL-ORD-2026-00001",
						}
					},
					"required": ["order_name"],
				},
			},
		},
	},
	{
		"scope": "any",
		"schema": {
			"type": "function",
			"function": {
				"name": "check_item_stock",
				"description": "Kiểm tra tồn kho thực tế (actual_qty) theo từng kho/chi nhánh của sản phẩm theo mã SKU hoặc tên sản phẩm.",
				"parameters": {
					"type": "object",
					"properties": {
						"query": {
							"type": "string",
							"description": "Mã sản phẩm (item_code) hoặc từ khóa tên sản phẩm (ví dụ: áo thun, quần jeans).",
						}
					},
					"required": ["query"],
				},
			},
		},
	},
	{
		"scope": "sales",
		"schema": {
			"type": "function",
			"function": {
				"name": "get_pos_shift_status",
				"description": "Kiểm tra xem hiện tại người dùng (hoặc chi nhánh) có ca bán hàng POS (POS Opening Entry) nào đang mở hay chưa.",
				"parameters": {"type": "object", "properties": {}, "required": []},
			},
		},
	},
	{
		"scope": "warehouse",
		"schema": {
			"type": "function",
			"function": {
				"name": "get_purchase_plans_status",
				"description": "Xem danh sách Kế hoạch mua hàng AI (Purchase Plan) gần đây đang Chờ duyệt / Đã tạo PO và số lượng Đơn đặt hàng (Purchase Order) đang chờ nhập kho.",
				"parameters": {"type": "object", "properties": {}, "required": []},
			},
		},
	},
	{
		"scope": "warehouse",
		"schema": {
			"type": "function",
			"function": {
				"name": "get_transfer_plans_status",
				"description": "Xem các Yêu cầu chuyển hàng (Transfer Plan) gần đây từ Kho trung tâm về chi nhánh (nháp và đã ghi sổ).",
				"parameters": {"type": "object", "properties": {}, "required": []},
			},
		},
	},
	{
		"scope": "manager",
		"schema": {
			"type": "function",
			"function": {
				"name": "get_cod_pending_remittance",
				"description": "Thống kê các đơn COD online đã giao Thành công nhưng chưa đối soát nộp tiền (COD Remittance), gom theo từng shipper.",
				"parameters": {"type": "object", "properties": {}, "required": []},
			},
		},
	},
	{
		"scope": "any",
		"schema": {
			"type": "function",
			"function": {
				"name": "get_sales_analytics",
				"description": "Xem doanh thu tách theo từng chi nhánh (Quận 1, Hải Châu, Cầu Giấy) và kênh POS / Web online theo khoảng thời gian (today, 7_days, 30_days).",
				"parameters": {
					"type": "object",
					"properties": {
						"store": {
							"type": "string",
							"description": "Tên hoặc từ khóa chi nhánh (ví dụ: Quận 1, Hải Châu, Cầu Giấy). Bỏ trống để xem tất cả chi nhánh.",
						},
						"period": {
							"type": "string",
							"enum": ["today", "7_days", "30_days"],
							"description": "Khoảng thời gian: today (hôm nay), 7_days (7 ngày gần nhất), 30_days (30 ngày gần nhất).",
						},
					},
					"required": [],
				},
			},
		},
	},
	{
		"scope": "any",
		"schema": {
			"type": "function",
			"function": {
				"name": "get_top_selling_and_low_stock",
				"description": "Xem top sản phẩm bán chạy nhất và danh sách SKU sắp hết hàng (tồn khả dụng thấp) theo chi nhánh hoặc toàn chuỗi.",
				"parameters": {
					"type": "object",
					"properties": {
						"store": {
							"type": "string",
							"description": "Tên chi nhánh hoặc kho (ví dụ: Quận 1, Hải Châu, Cầu Giấy, Kho trung tâm). Bỏ trống để xem toàn hệ thống.",
						},
						"days": {
							"type": "integer",
							"description": "Số ngày tính bán chạy (mặc định 7 ngày).",
						},
						"low_stock_threshold": {
							"type": "integer",
							"description": "Ngưỡng cảnh báo sắp hết hàng (mặc định 5).",
						},
					},
					"required": [],
				},
			},
		},
	},
	{
		"scope": "sales",
		"schema": {
			"type": "function",
			"function": {
				"name": "get_return_requests_status",
				"description": "Thống kê và liệt kê các yêu cầu trả hàng tại quầy (BORIS / Return Request) đang Chờ duyệt, Chờ nhận hàng hoàn, Chờ hoàn tiền.",
				"parameters": {"type": "object", "properties": {}, "required": []},
			},
		},
	},
	{
		"scope": "sales",
		"schema": {
			"type": "function",
			"function": {
				"name": "get_active_promotions",
				"description": "Xem danh sách chương trình khuyến mãi (Pricing Rule) và mã giảm giá (Coupon Code) đang có hiệu lực hôm nay.",
				"parameters": {"type": "object", "properties": {}, "required": []},
			},
		},
	},
	{
		"scope": "manager",
		"schema": {
			"type": "function",
			"function": {
				"name": "get_shipper_cod_limits",
				"description": "Kiểm tra tình trạng giữ tiền mặt COD của từng Shipper so với hạn mức (mặc định 5.000.000 đ) và cảnh báo shipper quá hạn hoặc gần chạm trần.",
				"parameters": {"type": "object", "properties": {}, "required": []},
			},
		},
	},
	{
		"scope": "any",
		"schema": {
			"type": "function",
			"function": {
				"name": "get_daily_briefing",
				"description": "Tổng hợp nhanh mọi đầu việc vận hành cần xử lý ngay hôm nay (đơn chờ, giao thất bại, sắp hết hàng, kế hoạch chờ duyệt, BORIS, cảnh báo COD) tự động lọc đúng theo vai trò người dùng.",
				"parameters": {"type": "object", "properties": {}, "required": []},
			},
		},
	},
	{
		"scope": "manager",
		"schema": {
			"type": "function",
			"function": {
				"name": "get_revenue_comparison",
				"description": "So sánh doanh thu hôm nay, tháng này với tháng trước, giá vốn, lợi nhuận gộp/ròng, chi phí vận hành và COD chưa đối soát.",
				"parameters": {"type": "object", "properties": {}, "required": []},
			},
		},
	},
	{
		"scope": "manager",
		"schema": {
			"type": "function",
			"function": {
				"name": "get_branch_performance",
				"description": "Xếp hạng hiệu quả các chi nhánh (doanh thu cao nhất, thấp nhất, lợi nhuận, biên LN, số đơn).",
				"parameters": {"type": "object", "properties": {}, "required": []},
			},
		},
	},
	{
		"scope": "sales",
		"schema": {
			"type": "function",
			"function": {
				"name": "get_top_selling_products",
				"description": "Liệt kê top sản phẩm bán chạy nhất trong 30 ngày gần nhất theo doanh thu và số lượng.",
				"parameters": {"type": "object", "properties": {}, "required": []},
			},
		},
	},
	{
		"scope": "any",
		"schema": {
			"type": "function",
			"function": {
				"name": "get_low_stock_and_slow_moving",
				"description": "Thống kê tổng tồn kho thực tế, các sản phẩm hết hàng, sắp hết hàng và tồn kho lâu (>= 30 ngày).",
				"parameters": {"type": "object", "properties": {}, "required": []},
			},
		},
	},
	{
		"scope": "warehouse_or_manager",
		"schema": {
			"type": "function",
			"function": {
				"name": "get_replenishment_alerts",
				"description": "Lấy danh sách sản phẩm cần nhập thêm hàng trong tuần này từ mô hình dự báo nhu cầu & tồn kho thực tế.",
				"parameters": {"type": "object", "properties": {}, "required": []},
			},
		},
	},
	{
		"scope": "warehouse_or_manager",
		"schema": {
			"type": "function",
			"function": {
				"name": "get_supplier_payables_summary",
				"description": "Thống kê công nợ phải trả, công nợ quá hạn và tổng giá trị nhập hàng theo từng Nhà cung cấp.",
				"parameters": {"type": "object", "properties": {}, "required": []},
			},
		},
	},
	{
		"scope": "manager",
		"schema": {
			"type": "function",
			"function": {
				"name": "get_delayed_orders_and_diagnostics",
				"description": "Kiểm tra đơn hàng đang bị chậm xử lý/giao hàng quá 2 ngày và chẩn đoán khi tồn kho tăng nhưng doanh thu giảm.",
				"parameters": {"type": "object", "properties": {}, "required": []},
			},
		},
	},
]


def get_allowed_tool_schemas(roles):
	caps = user_capabilities(roles)
	return [item["schema"] for item in TOOL_DEFINITIONS if can_access_scope(item["scope"], caps)]


def _tool_scope(tool_name):
	for item in TOOL_DEFINITIONS:
		if item["schema"]["function"]["name"] == tool_name:
			return item["scope"]
	return None


def _vnd(amount):
	try:
		return fmt_money(flt(amount), precision=0, currency="VND")
	except Exception:
		return f"{int(round(flt(amount))):,} VND"


def _get_online_order_summary(roles=None):
	rows = frappe.db.sql(
		"""
		SELECT omni_status, COUNT(*) AS cnt
		FROM `tabSales Order`
		WHERE docstatus = 1 AND omni_is_online = 1
		GROUP BY omni_status
		""",
		as_dict=True,
	)
	counts = {row.omni_status: cint(row.cnt) for row in rows if row.omni_status}
	newest_pending = frappe.get_all(
		"Sales Order",
		filters={"docstatus": 1, "omni_is_online": 1, "omni_status": PENDING},
		fields=["name", "customer_name", "grand_total", "omni_delivery_method", "transaction_date"],
		order_by="creation desc",
		limit=5,
	)
	pending_cnt = counts.get(PENDING, 0)
	processing_cnt = counts.get(PROCESSING, 0)
	ready_ship_cnt = counts.get(READY_SHIP, 0)
	ready_pickup_cnt = counts.get(READY_PICKUP, 0)
	shipping_cnt = counts.get(SHIPPING, 0)
	failed_cnt = counts.get(FAILED, 0)

	summary_lines = [
		f"- **Chờ xác nhận:** {pending_cnt} đơn",
		f"- **Đang xử lý:** {processing_cnt} đơn",
		f"- **Sẵn sàng giao hàng:** {ready_ship_cnt} đơn | **Đang giao:** {shipping_cnt} đơn",
		f"- **Sẵn sàng nhận tại điểm bán:** {ready_pickup_cnt} đơn",
		f"- **Giao thất bại (cần xử lý):** {failed_cnt} đơn",
	]
	if newest_pending:
		summary_lines.append("\n**Đơn chờ xác nhận mới nhất:**")
		for o in newest_pending:
			summary_lines.append(
				f"- `{o.name}` — {o.customer_name} ({o.omni_delivery_method or 'Online'}, {_vnd(o.grand_total)})"
			)

	actions = [
		portal_action("sales", roles, label=f"Quản lý đơn hàng ({pending_cnt} chờ)"),
		portal_action("bopis", roles, label="Bàn giao BOPIS"),
		{"label": "Kanban Đơn online (ERP)", "route": ["List", "Sales Order", "Kanban", "Đơn hàng online"]},
	]
	return {
		"data": {
			"counts": counts,
			"newest_pending": newest_pending,
		},
		"summary": "\n".join(summary_lines),
		"actions": actions,
	}


def _lookup_sales_order(order_name="", roles=None):
	name = str(order_name or "").strip()
	if not name:
		return {"data": {"error": "Thiếu mã đơn hàng."}, "summary": "Vui lòng cung cấp mã đơn hàng (ví dụ: `SAL-ORD-2026-00001`).", "actions": []}

	if not frappe.db.exists("Sales Order", name):
		return {
			"data": {"error": f"Không tìm thấy đơn {name}."},
			"summary": f"Không tìm thấy đơn hàng `{name}` trong hệ thống.",
			"actions": [portal_action("sales", roles, label="Quản lý đơn hàng")],
		}

	doc = frappe.get_doc("Sales Order", name)
	if not frappe.has_permission("Sales Order", "read", doc):
		return {"data": {"error": "Không có quyền xem đơn hàng này."}, "summary": "Bạn không có quyền xem đơn hàng này.", "actions": []}

	is_online = cint(doc.get("omni_is_online"))
	status = doc.get("omni_status") or doc.status
	delivery = doc.get("omni_delivery_method") or ""
	payment = doc.get("omni_payment_method") or ""
	allowed_next = next_statuses(status, delivery, (ACTOR_STAFF,)) if (is_online and doc.docstatus == 1) else []

	lines = [
		f"**Đơn hàng `{doc.name}`** — Khách: **{doc.customer_name}**",
		f"- Trạng thái: **{status}** (docstatus={doc.docstatus})",
		f"- Tổng tiền: **{_vnd(doc.grand_total)}**",
	]
	if is_online:
		lines.append(f"- Hình thức nhận: {delivery or 'Chưa rõ'} | Thanh toán: {payment or 'Chưa rõ'}")
		if allowed_next:
			lines.append(f"- Bước chuyển tiếp hợp lệ cho nhân viên: **{', '.join(allowed_next)}**")
		else:
			lines.append("- Hiện không có bước chuyển trạng thái trực tiếp dành cho nhân viên (có thể đang chờ Shipper hoặc đã kết thúc).")

	return {
		"data": {
			"name": doc.name,
			"customer_name": doc.customer_name,
			"is_online": is_online,
			"omni_status": status,
			"delivery_method": delivery,
			"payment_method": payment,
			"grand_total": flt(doc.grand_total),
			"allowed_next_for_staff": allowed_next,
		},
		"summary": "\n".join(lines),
		"actions": [{"label": f"Mở đơn {doc.name}", "route": ["Form", "Sales Order", doc.name]}],
	}


def _check_item_stock(query="", roles=None):
	q = str(query or "").strip()
	if not q:
		return {
			"data": {"error": "Thiếu từ khóa sản phẩm."},
			"summary": "Vui lòng nhập tên hoặc mã sản phẩm cần kiểm tra tồn kho.",
			"actions": [portal_action("inventory", roles)],
		}

	like_q = f"%{q}%"
	items = frappe.db.sql(
		"""
		SELECT name, item_name, has_variants
		FROM `tabItem`
		WHERE disabled = 0
			AND (name LIKE %(q)s OR item_name LIKE %(q)s)
		ORDER BY has_variants ASC, item_name ASC
		LIMIT 6
		""",
		{"q": like_q},
		as_dict=True,
	)
	if not items:
		return {
			"data": {"items": []},
			"summary": f"Không tìm thấy sản phẩm nào khớp với từ khóa **\"{q}\"**.",
			"actions": [portal_action("products", roles)],
		}

	# Nếu khớp item template, lấy thêm các biến thể của nó
	item_codes = [it.name for it in items if not cint(it.has_variants)]
	templates = [it.name for it in items if cint(it.has_variants)]
	if templates and len(item_codes) < 6:
		variants = frappe.get_all(
			"Item",
			filters={"variant_of": ["in", templates], "disabled": 0},
			fields=["name", "item_name"],
			limit=6 - len(item_codes),
		)
		for v in variants:
			if v.name not in item_codes:
				item_codes.append(v.name)
				items.append(v)

	if not item_codes:
		return {
			"data": {"items": items},
			"summary": f"Tìm thấy sản phẩm mẫu cho **\"{q}\"** nhưng chưa có biến thể/tồn kho cụ thể.",
			"actions": [portal_action("inventory", roles)],
		}

	bins = frappe.get_all(
		"Bin",
		filters={"item_code": ["in", item_codes], "actual_qty": ["!=", 0]},
		fields=["item_code", "warehouse", "actual_qty", "reserved_qty", "projected_qty"],
		order_by="item_code asc, actual_qty desc",
		limit=40,
	)
	name_map = {it.name: it.item_name for it in items}
	by_item = {}
	for b in bins:
		by_item.setdefault(b.item_code, []).append(b)

	lines = [f"**Kết quả tồn kho cho \"{q}\":**"]
	result_items = []
	for code in item_codes[:5]:
		wh_list = by_item.get(code, [])
		total = sum(flt(b.actual_qty) for b in wh_list)
		result_items.append(
			{
				"item_code": code,
				"item_name": name_map.get(code, code),
				"total_qty": total,
				"warehouses": [
					{"warehouse": b.warehouse, "actual_qty": flt(b.actual_qty), "reserved_qty": flt(b.reserved_qty)}
					for b in wh_list
				],
			}
		)
		if wh_list:
			wh_text = ", ".join(f"{b.warehouse}: **{int(flt(b.actual_qty))}**" for b in wh_list[:5])
			lines.append(f"- `{code}` ({name_map.get(code, code)}): tổng **{int(total)}** ({wh_text})")
		else:
			lines.append(f"- `{code}` ({name_map.get(code, code)}): **0** (hết hàng tại tất cả kho)")

	return {
		"data": {"query": q, "items": result_items},
		"summary": "\n".join(lines),
		"actions": [portal_action("inventory", roles)],
	}


def _get_pos_shift_status(roles=None):
	user = frappe.session.user
	own_open = frappe.get_all(
		"POS Opening Entry",
		filters={"user": user, "status": "Open", "docstatus": 1},
		fields=["name", "pos_profile", "period_start_date"],
		order_by="creation desc",
		limit=3,
	)
	all_open_cnt = frappe.db.count("POS Opening Entry", {"status": "Open", "docstatus": 1})

	if own_open:
		first = own_open[0]
		summary = (
			f"Bạn đang có **ca POS mở**: `{first.name}` (Hồ sơ POS: **{first.pos_profile}**, bắt đầu: {first.period_start_date}). "
			"Bạn có thể bán hàng ngay tại `/pos-hub#quick_pos` hoặc chốt ca tại `/pos-hub#close-shift`."
		)
		actions = [
			portal_action("pos", roles, label="Mở POS bán hàng"),
			portal_action("close_shift", roles, label="Chốt ca POS"),
		]
	else:
		summary = (
			f"Tài khoản của bạn hiện **chưa có ca POS nào đang mở** (toàn hệ thống hiện có {all_open_cnt} ca đang mở). "
			"Hãy tạo và Submit một **POS Opening Entry** trước khi bán tại quầy."
		)
		actions = [
			portal_action("pos", roles, label="Mở POS bán hàng"),
			{"label": "Tạo Mở ca POS (ERP)", "route": ["Form", "POS Opening Entry", "new-pos-opening-entry-1"]},
		]

	return {
		"data": {"user": user, "own_open_shifts": own_open, "total_open_shifts": all_open_cnt},
		"summary": summary,
		"actions": actions,
	}


def _get_purchase_plans_status(roles=None):
	plans = frappe.get_all(
		"Purchase Plan",
		filters={"status": ["in", ["Đang chạy", "Chờ duyệt", "Đã tạo PO"]]},
		fields=["name", "title", "status", "run_date", "total_amount"],
		order_by="creation desc",
		limit=5,
	)
	draft_pos = frappe.db.count("Purchase Order", {"docstatus": 0})
	to_receive_pos = frappe.db.count(
		"Purchase Order", {"docstatus": 1, "status": ["in", ["To Receive and Bill", "To Receive"]]}
	)

	lines = [
		f"- **Purchase Order nháp:** {draft_pos} đơn | **PO đang chờ nhập kho:** {to_receive_pos} đơn",
	]
	if plans:
		lines.append("\n**Kế hoạch mua hàng (AI) cần theo dõi:**")
		for p in plans:
			lines.append(f"- `{p.name}` — {p.title or 'Kế hoạch mua hàng'} | Trạng thái: **{p.status}** ({_vnd(p.total_amount)})")
	else:
		lines.append("- Hiện không có `Purchase Plan` nào ở trạng thái `Chờ duyệt` hoặc `Đã tạo PO`.")

	actions = [
		portal_action("replenishment", roles),
		{"label": "Đơn đặt hàng PO (ERP)", "route": ["List", "Purchase Order"]},
	]
	if plans:
		actions.insert(0, {"label": f"Mở {plans[0].name}", "route": ["Form", "Purchase Plan", plans[0].name]})

	return {
		"data": {"plans": plans, "draft_pos": draft_pos, "to_receive_pos": to_receive_pos},
		"summary": "\n".join(lines),
		"actions": actions,
	}


def _get_transfer_plans_status(roles=None):
	plans = frappe.get_all(
		"Transfer Plan",
		fields=["name", "posting_date", "central_warehouse", "docstatus", "stock_entry"],
		order_by="creation desc",
		limit=5,
	)
	draft_cnt = frappe.db.count("Transfer Plan", {"docstatus": 0})

	lines = [f"- **Yêu cầu chuyển hàng đang ở trạng thái Nháp:** {draft_cnt} phiếu"]
	if plans:
		lines.append("\n**Transfer Plan gần đây:**")
		for p in plans:
			st = "Nháp" if p.docstatus == 0 else ("Đã ghi sổ" if p.docstatus == 1 else "Đã hủy")
			se_info = f" → `{p.stock_entry}`" if p.stock_entry else ""
			lines.append(f"- `{p.name}` ({p.posting_date}) — **{st}**{se_info}")
	else:
		lines.append("- Chưa có phiếu `Transfer Plan` nào.")

	return {
		"data": {"draft_count": draft_cnt, "recent_plans": plans},
		"summary": "\n".join(lines),
		"actions": [portal_action("transfer", roles)],
	}


def _get_cod_pending_remittance(roles=None):
	rows = frappe.db.sql(
		"""
		SELECT COALESCE(NULLIF(omni_shipper, ''), 'Chưa gán shipper') AS shipper,
			COUNT(*) AS order_count,
			SUM(grand_total) AS total_amount
		FROM `tabSales Order`
		WHERE docstatus = 1
			AND omni_is_online = 1
			AND omni_status = %(done)s
			AND omni_payment_method = %(cod)s
			AND COALESCE(omni_cod_remitted, 0) = 0
		GROUP BY COALESCE(NULLIF(omni_shipper, ''), 'Chưa gán shipper')
		ORDER BY total_amount DESC
		""",
		{"done": DONE, "cod": PAY_COD},
		as_dict=True,
	)
	total_orders = sum(cint(r.order_count) for r in rows)
	total_amount = sum(flt(r.total_amount) for r in rows)

	if not rows:
		summary = "Hiện **không có đơn COD online nào** đã giao thành công mà chưa đối soát."
	else:
		lines = [f"Hiện có **{total_orders} đơn COD** chưa đối soát, tổng tiền **{_vnd(total_amount)}**:"]
		for r in rows:
			lines.append(f"- Shipper `{r.shipper}`: **{cint(r.order_count)} đơn** — {_vnd(r.total_amount)}")
		summary = "\n".join(lines)

	return {
		"data": {"total_orders": total_orders, "total_amount": total_amount, "by_shipper": rows},
		"summary": summary,
		"actions": [
			portal_action("delivery", roles),
			{"label": "Tạo phiếu COD (ERP)", "route": ["Form", "COD Remittance", "new-cod-remittance-1"]},
		],
	}


def _resolve_store_filter(store_query=""):
	"""Tìm danh sách Retail Store đang hoạt động, có tôn trọng User Permission nếu user bị giới hạn chi nhánh."""
	stores = frappe.get_list(
		"Retail Store",
		filters={"is_active": 1},
		fields=["name", "store_name", "warehouse", "pos_profile"],
		order_by="store_name asc",
	)
	if not store_query:
		return stores
	q = _strip_accents(store_query).strip()
	matched = [
		s
		for s in stores
		if q in _strip_accents(s.store_name) or q in _strip_accents(s.name) or q in _strip_accents(s.warehouse)
	]
	return matched


def _get_sales_analytics(store="", period="today", roles=None):
	today = nowdate()
	period = period if period in ("today", "7_days", "30_days") else "today"
	if period == "7_days":
		start_date = add_days(today, -6)
		period_label = f"7 ngày ({start_date} → {today})"
	elif period == "30_days":
		start_date = add_days(today, -29)
		period_label = f"30 ngày ({start_date} → {today})"
	else:
		start_date = today
		period_label = f"hôm nay ({today})"

	stores = _resolve_store_filter(store)
	if store and not stores:
		return {
			"data": {"error": f"Không tìm thấy chi nhánh khớp với '{store}'."},
			"summary": f"Không tìm thấy chi nhánh nào khớp với **{store}** (hoặc bạn không có quyền xem chi nhánh này).",
			"actions": [portal_action("dashboard", roles)],
		}

	pos_by_profile = {}
	pos_rows = frappe.db.sql(
		"""
		SELECT pos_profile, COUNT(*) AS cnt, COALESCE(SUM(base_grand_total), 0) AS total
		FROM `tabPOS Invoice`
		WHERE docstatus = 1 AND posting_date BETWEEN %(start)s AND %(end)s
		GROUP BY pos_profile
		""",
		{"start": start_date, "end": today},
		as_dict=True,
	)
	for r in pos_rows:
		pos_by_profile[r.pos_profile] = {"cnt": cint(r.cnt), "total": flt(r.total)}

	# Doanh thu Web online theo chi nhánh được gán (omni_assigned_store / omni_pickup_store)
	web_rows = frappe.db.sql(
		"""
		SELECT COALESCE(NULLIF(so.omni_assigned_store, ''), NULLIF(so.omni_pickup_store, ''), 'Kho trung tâm') AS store_key,
			COUNT(*) AS cnt,
			COALESCE(SUM(si.base_grand_total), 0) AS total
		FROM `tabSales Invoice` si
		INNER JOIN `tabSales Order` so ON so.omni_sales_invoice = si.name
		WHERE si.docstatus = 1 AND COALESCE(si.is_consolidated, 0) = 0 AND COALESCE(si.is_pos, 0) = 0
			AND so.docstatus = 1 AND so.omni_is_online = 1 AND so.omni_status = %(done)s
			AND si.posting_date BETWEEN %(start)s AND %(end)s
		GROUP BY store_key
		""",
		{"start": start_date, "end": today, "done": DONE},
		as_dict=True,
	)
	web_by_store = {r.store_key: {"cnt": cint(r.cnt), "total": flt(r.total)} for r in web_rows}

	store_breakdown = []
	total_pos = 0.0
	total_pos_cnt = 0
	total_web = 0.0
	total_web_cnt = 0

	for st in stores:
		p_info = pos_by_profile.get(st.pos_profile, {"cnt": 0, "total": 0.0})
		w_info = web_by_store.get(st.name, {"cnt": 0, "total": 0.0})
		st_total = flt(p_info["total"]) + flt(w_info["total"])
		total_pos += flt(p_info["total"])
		total_pos_cnt += cint(p_info["cnt"])
		total_web += flt(w_info["total"])
		total_web_cnt += cint(w_info["cnt"])
		store_breakdown.append(
			{
				"store": st.store_name,
				"pos_revenue": flt(p_info["total"]),
				"pos_count": cint(p_info["cnt"]),
				"web_revenue": flt(w_info["total"]),
				"web_count": cint(w_info["cnt"]),
				"total_revenue": st_total,
			}
		)

	# Nếu không lọc 1 cửa hàng cụ thể, cộng thêm đơn Web chưa gán chi nhánh (Kho trung tâm)
	unassigned_web = web_by_store.get("Kho trung tâm", {"cnt": 0, "total": 0.0})
	if not store and cint(unassigned_web["cnt"]) > 0:
		total_web += flt(unassigned_web["total"])
		total_web_cnt += cint(unassigned_web["cnt"])

	grand = total_pos + total_web
	scope_title = stores[0].store_name if (store and len(stores) == 1) else "toàn hệ thống"
	lines = [
		f"**Doanh thu {scope_title} — {period_label}:** **{_vnd(grand)}**",
		f"- Kênh **POS tại quầy:** {_vnd(total_pos)} ({total_pos_cnt} hóa đơn)",
		f"- Kênh **Web online (hoàn thành):** {_vnd(total_web)} ({total_web_cnt} đơn)",
	]
	if len(store_breakdown) > 1 or (not store and store_breakdown):
		lines.append("\n**Chi tiết theo chi nhánh:**")
		for sb in store_breakdown:
			lines.append(
				f"- **{sb['store']}:** {_vnd(sb['total_revenue'])} (POS: {_vnd(sb['pos_revenue'])} / {sb['pos_count']} đơn · Web: {_vnd(sb['web_revenue'])} / {sb['web_count']} đơn)"
			)
		if not store and cint(unassigned_web["cnt"]) > 0:
			lines.append(
				f"- **Kho trung tâm (Web chưa gán quầy):** {_vnd(unassigned_web['total'])} ({unassigned_web['cnt']} đơn)"
			)

	return {
		"data": {
			"as_of": _as_of(),
			"currency": "VND",
			"period": period,
			"start_date": start_date,
			"end_date": today,
			"store_filter": store or None,
			"total_revenue": grand,
			"pos_revenue": total_pos,
			"pos_count": total_pos_cnt,
			"web_revenue": total_web,
			"web_count": total_web_cnt,
			"stores": store_breakdown,
		},
		"summary": "\n".join(lines),
		"actions": [portal_action("dashboard", roles)],
	}


def _as_of():
	return now_datetime().strftime("%d/%m/%Y %H:%M")


def _get_revenue_comparison(roles=None):
	from omni_retail.admin_console import get_admin_dashboard
	from omni_retail.omni_retail.page.omni_dashboard.revenue_analytics import (
		_compute_period_metrics,
		_fetch_sales_lines,
		get_allowed_store_scope,
	)

	today = getdate(nowdate())
	month_start = today.replace(day=1)
	prev_month_end = add_days(month_start, -1)
	prev_month_start = prev_month_end.replace(day=1)

	dash_today = get_admin_dashboard(preset="today")
	dash_month = get_admin_dashboard(preset="month")
	scope = get_allowed_store_scope()
	curr_lines, curr_meta = _fetch_sales_lines(month_start, today, warehouses=scope["allowed_warehouses"])
	prev_lines, prev_meta = _fetch_sales_lines(prev_month_start, prev_month_end, warehouses=scope["allowed_warehouses"])
	m_curr = _compute_period_metrics(curr_lines, curr_meta, month_start, today, warehouses=scope["allowed_warehouses"])
	m_prev = _compute_period_metrics(prev_lines, prev_meta, prev_month_start, prev_month_end, warehouses=scope["allowed_warehouses"])

	rev_curr = m_curr["net_revenue"]
	rev_prev = m_prev["net_revenue"]
	if rev_prev > 0:
		pct = round(((rev_curr - rev_prev) / rev_prev) * 100.0, 1)
		comp_txt = f"{'+' if pct >= 0 else ''}{pct}% so với tháng trước ({prev_month_start} → {prev_month_end})"
	else:
		pct = None
		comp_txt = "Tháng trước chưa có doanh thu ghi nhận để tính tỷ lệ %."

	tk = dash_today["kpis"]
	mk = dash_month["kpis"]
	ts = _as_of()
	summary = (
		f"**Tổng hợp Doanh thu & Lợi nhuận** *(dữ liệu lúc {ts})*:\n"
		f"- **Hôm nay ({today}):** Doanh thu thuần **{_vnd(tk['net_revenue'])}** "
		f"(POS: {_vnd(tk['pos_revenue'])} | Online: {_vnd(tk['web_revenue'])}, {tk['orders_count']} đơn)\n"
		f"- **Tháng này ({month_start} → {today}):** Doanh thu thuần **{_vnd(rev_curr)}**, "
		f"Tháng trước: **{_vnd(rev_prev)}** → {comp_txt}\n"
		f"- **Lợi nhuận gộp tháng này:** **{_vnd(mk['gross_profit'])}** (Biên LN {mk['gross_margin_pct']}%) | "
		f"Chi phí vận hành (GL): {_vnd(mk['operating_expenses'])} | **Lợi nhuận ròng:** **{_vnd(mk['net_profit'])}**\n"
		f"- **COD chưa đối soát:** {_vnd(mk['cod_unreconciled_amount'])}"
	)
	return {
		"data": {"as_of": ts, "today": tk, "month": mk, "prev_month_revenue": rev_prev, "mom_growth_pct": pct},
		"summary": summary,
		"actions": [
			portal_action("finance", roles),
			portal_action("dashboard", roles),
		],
	}


def _get_branch_performance(roles=None):
	from omni_retail.admin_console import get_admin_dashboard

	dash = get_admin_dashboard(preset="last_30")
	stores = [s for s in (dash.get("store_comparison") or []) if s.get("store_id") not in ("__unassigned__", "__central__")]
	if not stores:
		stores = dash.get("store_comparison") or []
	ts = _as_of()
	if not stores:
		return {"data": {"as_of": ts, "stores": []}, "summary": f"Chưa có dữ liệu chi nhánh *(lúc {ts})*.", "actions": []}

	ranked = sorted(stores, key=lambda s: s["revenue"], reverse=True)
	highest = ranked[0]
	lowest = ranked[-1]
	lines = [
		f"**Hiệu quả các chi nhánh (30 ngày gần nhất)** *(dữ liệu lúc {ts})*:",
		f"- **Cao nhất:** **{highest['store_name']}** — {_vnd(highest['revenue'])} (LN gộp {_vnd(highest['profit'])}, {highest['orders']} đơn)",
		f"- **Thấp nhất:** **{lowest['store_name']}** — {_vnd(lowest['revenue'])} (LN gộp {_vnd(lowest['profit'])}, {lowest['orders']} đơn)",
		"\n**Chi tiết từng chi nhánh:**",
	]
	for s in ranked:
		g = f"{'+' if s['growth_pct'] >= 0 else ''}{s['growth_pct']}%" if s.get("growth_pct") is not None else "Chưa có kỳ trước"
		lines.append(
			f"- **{s['store_name']}:** DT {_vnd(s['revenue'])} (POS {_vnd(s['pos_revenue'])} / Online {_vnd(s['web_revenue'])}) · LN {_vnd(s['profit'])} ({s['margin']}%) · {g}"
		)
	if lowest["revenue"] < highest["revenue"] * 0.6:
		lines.append(f"\n*Khuyến nghị:* Kiểm tra tồn kho & bổ sung SKU bán chạy cho **{lowest['store_name']}**.")
	return {
		"data": {"as_of": ts, "highest": highest, "lowest": lowest, "stores": ranked},
		"summary": "\n".join(lines),
		"actions": [portal_action("branches", roles)],
	}


def _get_top_selling_products(roles=None):
	from omni_retail.admin_console import get_admin_dashboard

	dash = get_admin_dashboard(preset="last_30")
	top = ((dash.get("top_products") or {}).get("by_revenue") or [])[:8]
	ts = _as_of()
	if not top:
		return {"data": {"as_of": ts, "items": []}, "summary": f"Chưa có giao dịch bán hàng trong 30 ngày *(lúc {ts})*.", "actions": []}
	lines = [f"**Top sản phẩm bán chạy (30 ngày gần nhất)** *(dữ liệu lúc {ts})*:"]
	for i, p in enumerate(top, 1):
		lines.append(
			f"{i}. `{p['item_code']}` **{p['item_name']}**: SL **{int(p['sold_qty'])}** · Doanh thu **{_vnd(p['revenue'])}** · LN {_vnd(p['profit'])} ({p['margin']}%)"
		)
	return {
		"data": {"as_of": ts, "items": top},
		"summary": "\n".join(lines),
		"actions": [portal_action("products", roles), portal_action("dashboard", roles)],
	}


def _get_low_stock_and_slow_moving(roles=None):
	from omni_retail.omni_retail.page.omni_dashboard.revenue_analytics import (
		_build_inventory_snapshot,
		_store_warehouse_maps,
		get_allowed_store_scope,
	)

	scope = get_allowed_store_scope()
	wh_to_store, _ = _store_warehouse_maps(scope)
	snap = _build_inventory_snapshot(warehouses=scope["allowed_warehouses"], wh_to_store=wh_to_store)
	s = snap["summary"]
	ts = _as_of()
	low_rows = [r for r in snap["rows"] if any(a["code"] in ("out", "low") for a in r["alerts"])][:8]
	slow_rows = (snap.get("slow_moving_rows") or [])[:5]
	lines = [
		f"**Tổng quan tồn kho hiện tại** *(dữ liệu lúc {ts})*:",
		f"- **Tổng tồn:** **{s['total_qty']:,}** SP | **Giá trị tồn (giá vốn):** **{_vnd(s['total_value'])}**",
		f"- **Cảnh báo:** {s['out_of_stock']} SKU hết hàng · {s['low_stock']} SKU sắp hết (<= ngưỡng tối thiểu) · {s['slow_moving']} SKU tồn lâu (>= 30 ngày)",
	]
	if low_rows:
		lines.append("\n**Một số SKU hết / sắp hết cần lưu ý:**")
		for r in low_rows:
			lines.append(f"- `{r['item_code']}` ({r['item_name']}) tại **{r['store_name']}**: còn **{r['actual_qty']:g}** SP")
	if slow_rows:
		lines.append("\n**SKU tồn lâu nhất:**")
		for r in slow_rows:
			lines.append(f"- `{r['item_code']}` ({r['store_name']}): **{r['actual_qty']:g}** SP · {r['idle_days']} ngày chưa xuất ({_vnd(r['stock_value'])})")
	return {
		"data": {"as_of": ts, "summary": s, "low_rows": low_rows, "slow_rows": slow_rows},
		"summary": "\n".join(lines),
		"actions": [portal_action("inventory", roles)],
	}


def _get_replenishment_alerts(roles=None):
	from omni_retail.ai_replenishment import build_replenishment_recommendations

	res = build_replenishment_recommendations()
	recs = res.get("recommendations") or []
	s = res.get("summary") or {}
	ts = res.get("as_of") or _as_of()
	if not recs:
		return {
			"data": {"as_of": ts, "recommendations": []},
			"summary": f"Hiện các SKU đang đủ tồn kho an toàn, chưa phát sinh đề xuất nhập khẩn *(dữ liệu lúc {ts})*.",
			"actions": [],
		}
	lines = [
		f"**Đề xuất nhập hàng tuần này (AI Replenishment)** *(dữ liệu lúc {ts})*:",
		f"- Tổng **{s.get('recommended_count', 0)} SKU** cần bổ sung ({s.get('urgent_count', 0)} khẩn cấp/cao), dự kiến **{s.get('total_suggested_qty', 0):,} SP** (~{_vnd(s.get('estimated_cost', 0))}).",
	]
	for r in recs[:7]:
		lines.append(
			f"- `[{r['priority']}]` `{r['item_code']}` **{r['item_name']}**: Tồn **{r['current_stock']:g}** | Dự báo nhu cầu **{r['forecast_demand']:g}** | Đề xuất nhập **+{r['suggested_qty']:g}** ({r['supplier']}, nhập trước {r['order_by_date']}, độ tin cậy {r['confidence']})"
		)
	if s.get("insufficient_data_count"):
		lines.append(f"\n*Lưu ý:* Có {s['insufficient_data_count']} SKU chưa đủ dữ liệu lịch sử bán, hệ thống đánh dấu độ tin cậy **Thấp** (dựa vào ngưỡng tối thiểu).")
	return {
		"data": {"as_of": ts, "summary": s, "recommendations": recs[:10]},
		"summary": "\n".join(lines),
		"actions": [portal_action("replenishment", roles)],
	}


def _get_supplier_payables_summary(roles=None):
	from omni_retail.admin_console import get_suppliers_module

	res = get_suppliers_module(preset="last_30")
	s = res["summary"]
	ts = _as_of()
	top_pay = sorted(res["suppliers"], key=lambda x: (x["payable_amount"], x["total_purchase_value"]), reverse=True)
	lines = [
		f"**Tổng quan Nhà cung cấp & Công nợ phải trả** *(dữ liệu lúc {ts})*:",
		f"- Tổng **{s['total_suppliers']} NCC** ({s['active_suppliers']} đang hợp tác) · Tổng công nợ phải trả: **{_vnd(s['total_payable'])}** (Quá hạn: **{_vnd(s['overdue_payable'])}**)",
	]
	for sup in top_pay[:6]:
		lines.append(
			f"- **{sup['supplier_name']}** ({sup['name']}): Công nợ **{_vnd(sup['payable_amount'])}** (Quá hạn {_vnd(sup['overdue_payable'])}) · Tổng mua **{_vnd(sup['total_purchase_value'])}** ({sup['po_count']} PO, {sup['pr_count']} phiếu nhập)"
		)
	return {
		"data": {"as_of": ts, "summary": s, "suppliers": top_pay},
		"summary": "\n".join(lines),
		"actions": [portal_action("suppliers", roles)],
	}


def _get_delayed_orders_and_diagnostics(roles=None):
	from omni_retail.admin_console import get_admin_dashboard

	ts = _as_of()
	cutoff = add_days(nowdate(), -2)
	delayed = frappe.db.sql(
		"""
		SELECT name, customer_name, transaction_date, omni_status, omni_assigned_store,
			COALESCE(NULLIF(rounded_total, 0), grand_total) AS amount
		FROM `tabSales Order`
		WHERE docstatus = 1 AND omni_is_online = 1
			AND omni_status NOT IN ('Thành công', 'Đã hủy', 'Đã trả hàng')
			AND transaction_date <= %s
		ORDER BY transaction_date ASC
		LIMIT 10
		""",
		(cutoff,),
		as_dict=True,
	)

	dash = get_admin_dashboard(preset="last_30")
	k = dash["kpis"]
	# Kiểm tra lượng nhập hàng 30 ngày gần nhất vs xuất bán
	in_val_row = frappe.db.sql(
		"""
		SELECT COALESCE(SUM(base_grand_total), 0) AS val, COUNT(*) AS cnt
		FROM `tabPurchase Receipt`
		WHERE docstatus = 1 AND posting_date >= %s
		""",
		(add_days(nowdate(), -30),),
		as_dict=True,
	)[0]
	lines = [f"**Chẩn đoán Vận hành & Tồn kho / Doanh thu** *(dữ liệu lúc {ts})*:"]
	lines.append(f"- **Đơn hàng online chậm (>= 2 ngày chưa hoàn tất):** **{len(delayed)} đơn**")
	for o in delayed[:5]:
		days = date_diff(nowdate(), o.transaction_date)
		lines.append(f"  - `{o.name}` ({o.customer_name}): **{o.omni_status}**, trễ **{days} ngày** ({_vnd(o.amount)})")

	rev_g = k.get("revenue_growth_pct")
	rev_g_txt = f"{rev_g}%" if rev_g is not None else "Chưa đủ dữ liệu kỳ trước"
	lines.append(
		f"- **Đối chiếu Tồn kho vs Doanh thu (30 ngày):** Tồn kho hiện tại **{k['inventory_qty']:,} SP** ({_vnd(k['inventory_value'])}), "
		f"trong 30 ngày đã nhập **{cint(in_val_row.cnt)} phiếu** ({_vnd(in_val_row.val)}); "
		f"tăng trưởng doanh thu so với kỳ trước: **{rev_g_txt}**."
	)
	lines.append(
		f"- **Các điểm nghẽn hiện hữu:** {k['slow_moving_count']} SKU tồn lâu (>= 30 ngày), "
		f"{k['out_of_stock_count']} SKU hết hàng tại điểm bán (gây hụt doanh thu dù tổng tồn lớn), "
		f"{k['pending_dispatch_count']} đơn chờ chia chi nhánh."
	)
	return {
		"data": {"as_of": ts, "delayed_orders": delayed, "recent_receipts": in_val_row, "kpis": k},
		"summary": "\n".join(lines),
		"actions": [portal_action("sales", roles), portal_action("delivery", roles)],
	}


def _get_top_selling_and_low_stock(store="", days=7, low_stock_threshold=5, roles=None):
	days = max(1, min(cint(days) or 7, 90))
	threshold = max(1, cint(low_stock_threshold) or 5)
	today = nowdate()
	start_date = add_days(today, -(days - 1))

	stores = _resolve_store_filter(store)
	warehouses = [s.warehouse for s in stores if s.warehouse]
	if store and "trung tam" in _strip_accents(store):
		central = frappe.db.get_single_value("Omni Retail Settings", "central_warehouse")
		if central and central not in warehouses:
			warehouses.append(central)

	wh_filter_sql = "AND b.warehouse IN %(warehouses)s" if warehouses else ""
	params = {"start": start_date, "end": today, "threshold": threshold}
	if warehouses:
		params["warehouses"] = tuple(warehouses)

	top_pos = frappe.db.sql(
		f"""
		SELECT pii.item_code, COALESCE(MAX(i.item_name), pii.item_code) AS item_name,
			SUM(pii.qty) AS qty_sold, SUM(pii.base_net_amount) AS revenue
		FROM `tabPOS Invoice Item` pii
		INNER JOIN `tabPOS Invoice` pi ON pi.name = pii.parent
		LEFT JOIN `tabItem` i ON i.name = pii.item_code
		WHERE pi.docstatus = 1 AND pi.posting_date BETWEEN %(start)s AND %(end)s
			{"AND pi.pos_profile IN %(pos_profiles)s" if (store and stores) else ""}
		GROUP BY pii.item_code
		ORDER BY qty_sold DESC
		LIMIT 5
		""",
		{
			**params,
			**({"pos_profiles": tuple(s.pos_profile for s in stores if s.pos_profile) or ("",)} if (store and stores) else {}),
		},
		as_dict=True,
	)

	low_stock = frappe.db.sql(
		f"""
		SELECT b.item_code, i.item_name, b.warehouse,
			GREATEST(b.actual_qty - b.reserved_qty, 0) AS avail_qty
		FROM `tabBin` b
		INNER JOIN `tabItem` i ON i.name = b.item_code
		WHERE i.is_stock_item = 1 AND i.disabled = 0
			AND GREATEST(b.actual_qty - b.reserved_qty, 0) <= %(threshold)s
			{wh_filter_sql}
		ORDER BY avail_qty ASC, b.warehouse ASC
		LIMIT 10
		""",
		params,
		as_dict=True,
	)

	lines = [f"**Phân tích sản phẩm ({days} ngày gần nhất · ngưỡng cảnh báo tồn ≤ {threshold}):**"]
	if top_pos:
		lines.append("\n**Top bán chạy tại POS:**")
		for r in top_pos:
			lines.append(f"- `{r.item_code}` — {r.item_name}: **{cint(r.qty_sold)} cái** ({_vnd(r.revenue)})")
	else:
		lines.append(f"\n- Chưa có dữ liệu bán POS trong {days} ngày qua.")

	if low_stock:
		lines.append("\n**SKU sắp hết / hết hàng:**")
		for r in low_stock:
			lines.append(f"- `{r.item_code}` ({r.item_name}) tại **{r.warehouse}**: còn **{cint(r.avail_qty)}**")
	else:
		lines.append(f"\n- Không có SKU nào có tồn khả dụng ≤ {threshold}.")

	return {
		"data": {"top_selling": top_pos, "low_stock": low_stock},
		"summary": "\n".join(lines),
		"actions": [
			portal_action("inventory", roles),
			portal_action("dashboard", roles),
		],
	}


def _get_return_requests_status(roles=None):
	rows = frappe.db.sql(
		"""
		SELECT status, COUNT(*) AS cnt
		FROM `tabReturn Request`
		GROUP BY status
		""",
		as_dict=True,
	)
	counts = {r.status: cint(r.cnt) for r in rows if r.status}
	active_statuses = ["Chờ duyệt", "Chờ shipper lấy hàng hoàn", "Chờ nhận hàng hoàn", "Chờ hoàn tiền"]
	pending_list = frappe.get_all(
		"Return Request",
		filters={"status": ["in", active_statuses]},
		fields=["name", "sales_order", "customer_name", "status", "return_store", "refund_amount"],
		order_by="creation desc",
		limit=5,
	)

	lines = [
		"**Tình hình Trả hàng tại quầy (BORIS / Return Request):**",
		f"- Chờ duyệt: **{counts.get('Chờ duyệt', 0)}**",
		f"- Chờ nhận hàng hoàn: **{counts.get('Chờ nhận hàng hoàn', 0)}** (Shipper lấy: {counts.get('Chờ shipper lấy hàng hoàn', 0)})",
		f"- Chờ hoàn tiền: **{counts.get('Chờ hoàn tiền', 0)}** | Đã hoàn tiền: **{counts.get('Đã hoàn tiền', 0)}**",
	]
	if pending_list:
		lines.append("\n**Phiếu cần xử lý gần nhất:**")
		for r in pending_list:
			lines.append(
				f"- `{r.name}` (Đơn `{r.sales_order}` · {r.customer_name or 'Khách'}) — **{r.status}** · {_vnd(r.refund_amount)}"
			)

	return {
		"data": {"counts": counts, "pending": pending_list},
		"summary": "\n".join(lines),
		"actions": [
			portal_action("boris", roles),
			{"label": "Return Request (ERP)", "route": ["List", "Return Request"]},
		],
	}


def _get_active_promotions():
	today = nowdate()
	rules = frappe.db.sql(
		"""
		SELECT name, title, apply_on, discount_percentage, discount_amount, valid_from, valid_upto
		FROM `tabPricing Rule`
		WHERE disable = 0 AND selling = 1
			AND (valid_from IS NULL OR valid_from <= %(today)s)
			AND (valid_upto IS NULL OR valid_upto >= %(today)s)
		ORDER BY priority DESC, modified DESC
		LIMIT 10
		""",
		{"today": today},
		as_dict=True,
	)
	coupons = frappe.db.sql(
		"""
		SELECT name, coupon_code, pricing_rule, maximum_use, used, valid_from, valid_upto
		FROM `tabCoupon Code`
		WHERE (valid_from IS NULL OR valid_from <= %(today)s)
			AND (valid_upto IS NULL OR valid_upto >= %(today)s)
		ORDER BY modified DESC
		LIMIT 10
		""",
		{"today": today},
		as_dict=True,
	)

	lines = [f"**Khuyến mãi & Coupon đang hiệu lực ({today}):**"]
	if rules:
		lines.append("\n**Chương trình khuyến mãi (`Pricing Rule`):**")
		for r in rules:
			disc = f"Giảm {flt(r.discount_percentage):g}%" if flt(r.discount_percentage) else f"Giảm {_vnd(r.discount_amount)}"
			lines.append(f"- **{r.title or r.name}**: {disc} (Áp dụng: {r.apply_on})")
	else:
		lines.append("\n- Hiện không có `Pricing Rule` bán hàng nào đang bật.")

	if coupons:
		lines.append("\n**Mã giảm giá (`Coupon Code`):**")
		for c in coupons:
			lines.append(f"- Mã `{c.coupon_code}` (Đã dùng {cint(c.used)}/{cint(c.maximum_use) or '∞'})")

	return {
		"data": {"pricing_rules": rules, "coupons": coupons},
		"summary": "\n".join(lines),
		"actions": [
			{"label": "Mở Pricing Rule", "route": ["List", "Pricing Rule"]},
			{"label": "Mở Coupon Code", "route": ["List", "Coupon Code"]},
		],
	}


def _get_shipper_cod_limits(roles=None):
	settings = frappe.get_single("Omni Retail Settings")
	hold_limit = flt(getattr(settings, "cod_hold_limit", 0) or 5_000_000)
	overdue_days = cint(getattr(settings, "cod_overdue_days", 0) or 1)
	cutoff_date = add_days(nowdate(), -overdue_days)

	rows = frappe.db.sql(
		"""
		SELECT COALESCE(NULLIF(omni_shipper, ''), 'Chưa gán shipper') AS shipper,
			COUNT(*) AS order_count,
			SUM(grand_total) AS held_amount,
			SUM(CASE WHEN DATE(COALESCE(omni_delivered_at, modified)) <= %(cutoff)s THEN 1 ELSE 0 END) AS overdue_count
		FROM `tabSales Order`
		WHERE docstatus = 1 AND omni_is_online = 1
			AND omni_status = %(done)s AND omni_payment_method = %(cod)s
			AND COALESCE(omni_cod_remitted, 0) = 0
		GROUP BY COALESCE(NULLIF(omni_shipper, ''), 'Chưa gán shipper')
		ORDER BY held_amount DESC
		""",
		{"done": DONE, "cod": PAY_COD, "cutoff": cutoff_date},
		as_dict=True,
	)

	if not rows:
		summary = f"Hiện không có Shipper nào đang giữ tiền COD chưa nộp (Hạn mức quy định: **{_vnd(hold_limit)}**)."
	else:
		lines = [f"**Theo dõi hạn mức COD Shipper (Trần: {_vnd(hold_limit)} · Quá hạn > {overdue_days} ngày):**"]
		for r in rows:
			held = flt(r.held_amount)
			pct = (held / hold_limit * 100.0) if hold_limit else 0.0
			flags = []
			if held >= hold_limit:
				flags.append("VƯỢT TRẦN (Bị khóa nhận đơn)")
			elif pct >= 80:
				flags.append(f"Gần chạm trần ({pct:.0f}%)")
			if cint(r.overdue_count) > 0:
				flags.append(f"{cint(r.overdue_count)} đơn quá hạn nộp")
			flag_text = f" — **{' · '.join(flags)}**" if flags else ""
			lines.append(f"- `{r.shipper}`: đang giữ **{_vnd(held)}** ({cint(r.order_count)} đơn){flag_text}")
		summary = "\n".join(lines)

	return {
		"data": {"hold_limit": hold_limit, "overdue_days": overdue_days, "shippers": rows},
		"summary": summary,
		"actions": [
			portal_action("delivery", roles),
			{"label": "Báo cáo COD theo Shipper (ERP)", "route": ["query-report", "COD Remittance by Shipper"]},
		],
	}


def _get_daily_briefing(roles=None):
	caps = user_capabilities(roles or [])
	lines = [f"**Tổng hợp công việc cần chú ý ({nowdate()}):**"]
	actions = []
	data = {}

	if caps["sales"]:
		pending_cnt = frappe.db.count("Sales Order", {"docstatus": 1, "omni_is_online": 1, "omni_status": PENDING})
		failed_cnt = frappe.db.count("Sales Order", {"docstatus": 1, "omni_is_online": 1, "omni_status": FAILED})
		ret_cnt = frappe.db.count(
			"Return Request",
			{"status": ["in", ["Chờ duyệt", "Chờ nhận hàng hoàn", "Chờ hoàn tiền"]]},
		)
		lines.append(
			f"- **Đơn hàng Online & BORIS:** {pending_cnt} đơn Chờ xác nhận · {failed_cnt} đơn Giao thất bại · {ret_cnt} phiếu Trả hàng BORIS cần xử lý."
		)
		data.update({"pending_orders": pending_cnt, "failed_orders": failed_cnt, "pending_returns": ret_cnt})
		actions.append(portal_action("sales", roles, label="Quản lý đơn hàng"))

	if caps["warehouse"]:
		pp_cnt = frappe.db.count("Purchase Plan", {"status": "Chờ duyệt"})
		tp_cnt = frappe.db.count("Transfer Plan", {"docstatus": 0})
		lines.append(f"- **Kho & Mua hàng:** {pp_cnt} Kế hoạch mua hàng (AI) chờ duyệt · {tp_cnt} Phiếu chuyển kho đang Nháp.")
		data.update({"pending_purchase_plans": pp_cnt, "draft_transfer_plans": tp_cnt})
		actions.append(portal_action("replenishment", roles))

	if caps["manager"]:
		cod = _get_cod_pending_remittance(roles=roles)["data"]
		lines.append(
			f"- **Đối soát COD:** {cod['total_orders']} đơn COD đã giao chưa nộp tiền ({_vnd(cod['total_amount'])})."
		)
		data["cod_pending_orders"] = cod["total_orders"]
		data["cod_pending_amount"] = cod["total_amount"]
		actions.append(portal_action("delivery", roles))

	low_res = _get_top_selling_and_low_stock(days=7, low_stock_threshold=5, roles=roles)["data"]["low_stock"]
	lines.append(f"- **Cảnh báo tồn kho:** Có {len(low_res)} SKU đang ở mức tồn khả dụng ≤ 5.")
	data["low_stock_alerts"] = len(low_res)
	actions.append(portal_action("dashboard", roles))

	return {"data": data, "summary": "\n".join(lines), "actions": actions}


def _get_today_sales_summary(roles=None):
	return _get_sales_analytics(store="", period="today", roles=roles)


TOOL_HANDLERS = {
	"get_online_order_summary": lambda args, roles=None: _get_online_order_summary(roles=roles),
	"lookup_sales_order": lambda args, roles=None: _lookup_sales_order((args or {}).get("order_name", ""), roles=roles),
	"check_item_stock": lambda args, roles=None: _check_item_stock((args or {}).get("query", ""), roles=roles),
	"get_pos_shift_status": lambda args, roles=None: _get_pos_shift_status(roles=roles),
	"get_purchase_plans_status": lambda args, roles=None: _get_purchase_plans_status(roles=roles),
	"get_transfer_plans_status": lambda args, roles=None: _get_transfer_plans_status(roles=roles),
	"get_cod_pending_remittance": lambda args, roles=None: _get_cod_pending_remittance(roles=roles),
	"get_today_sales_summary": lambda args, roles=None: _get_today_sales_summary(roles=roles),
	"get_revenue_comparison": lambda args, roles=None: _get_revenue_comparison(roles=roles),
	"get_branch_performance": lambda args, roles=None: _get_branch_performance(roles=roles),
	"get_top_selling_products": lambda args, roles=None: _get_top_selling_products(roles=roles),
	"get_low_stock_and_slow_moving": lambda args, roles=None: _get_low_stock_and_slow_moving(roles=roles),
	"get_replenishment_alerts": lambda args, roles=None: _get_replenishment_alerts(roles=roles),
	"get_supplier_payables_summary": lambda args, roles=None: _get_supplier_payables_summary(roles=roles),
	"get_delayed_orders_and_diagnostics": lambda args, roles=None: _get_delayed_orders_and_diagnostics(roles=roles),
	"get_sales_analytics": lambda args, roles=None: _get_sales_analytics(
		store=(args or {}).get("store", ""),
		period=(args or {}).get("period", "today"),
		roles=roles,
	),
	"get_top_selling_and_low_stock": lambda args, roles=None: _get_top_selling_and_low_stock(
		store=(args or {}).get("store", ""),
		days=(args or {}).get("days", 7),
		low_stock_threshold=(args or {}).get("low_stock_threshold", 5),
		roles=roles,
	),
	"get_return_requests_status": lambda args, roles=None: _get_return_requests_status(roles=roles),
	"get_active_promotions": lambda args, roles=None: _get_active_promotions(),
	"get_shipper_cod_limits": lambda args, roles=None: _get_shipper_cod_limits(roles=roles),
	"get_daily_briefing": lambda args, roles=None: _get_daily_briefing(roles=roles),
}


def execute_tool(tool_name, arguments, roles):
	"""Chạy một tool đã được kiểm tra phạm vi quyền của người dùng."""
	scope = _tool_scope(tool_name)
	caps = user_capabilities(roles)
	if not scope or not can_access_scope(scope, caps):
		return {
			"data": {"error": "Bạn không có quyền sử dụng công cụ tra cứu này."},
			"summary": "Bạn không có quyền sử dụng công cụ tra cứu này.",
			"actions": [],
		}
	handler = TOOL_HANDLERS.get(tool_name)
	if not handler:
		return {"data": {"error": f"Tool không tồn tại: {tool_name}"}, "summary": "", "actions": []}
	try:
		return handler(arguments or {}, roles=roles)
	except Exception as exc:
		frappe.log_error(title=f"omni_retail assistant tool error: {tool_name}")
		return {
			"data": {"error": f"Lỗi khi tra cứu dữ liệu: {str(exc)[:200]}"},
			"summary": f"Không thể tra cứu dữ liệu lúc này ({str(exc)[:120]}).",
			"actions": [],
		}
