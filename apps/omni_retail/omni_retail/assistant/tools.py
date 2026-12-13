"""Các tool tra cứu dữ liệu thật trong ERPNext (read-only, có kiểm tra quyền theo vai trò) cho Desk Assistant."""

import frappe
from frappe.utils import add_days, cint, flt, fmt_money, nowdate

from omni_retail.assistant.knowledge import _strip_accents, can_access_scope, user_capabilities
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


def _get_online_order_summary():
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
		{
			"label": f"Mở đơn chờ xác nhận ({pending_cnt})",
			"route": ["List", "Sales Order", "List"],
			"filters": {"omni_is_online": 1, "omni_status": PENDING, "docstatus": 1},
		},
		{"label": "Kanban Đơn online", "route": ["List", "Sales Order", "Kanban", "Đơn hàng online"]},
	]
	return {
		"data": {
			"counts": counts,
			"newest_pending": newest_pending,
		},
		"summary": "\n".join(summary_lines),
		"actions": actions,
	}


def _lookup_sales_order(order_name=""):
	name = str(order_name or "").strip()
	if not name:
		return {"data": {"error": "Thiếu mã đơn hàng."}, "summary": "Vui lòng cung cấp mã đơn hàng (ví dụ: `SAL-ORD-2026-00001`).", "actions": []}

	if not frappe.db.exists("Sales Order", name):
		return {
			"data": {"error": f"Không tìm thấy đơn {name}."},
			"summary": f"Không tìm thấy đơn hàng `{name}` trong hệ thống.",
			"actions": [{"label": "Danh sách Sales Order", "route": ["List", "Sales Order"]}],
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


def _check_item_stock(query=""):
	q = str(query or "").strip()
	if not q:
		return {
			"data": {"error": "Thiếu từ khóa sản phẩm."},
			"summary": "Vui lòng nhập tên hoặc mã sản phẩm cần kiểm tra tồn kho.",
			"actions": [{"label": "Báo cáo Stock Balance", "route": ["query-report", "Stock Balance"]}],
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
			"actions": [{"label": "Danh sách Sản phẩm", "route": ["List", "Item"]}],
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
			"actions": [{"label": "Báo cáo Stock Balance", "route": ["query-report", "Stock Balance"]}],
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
		"actions": [{"label": "Xem báo cáo Stock Balance", "route": ["query-report", "Stock Balance"]}],
	}


def _get_pos_shift_status():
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
			"Bạn có thể bán hàng ngay tại màn hình POS hoặc tạo **POS Closing Entry** khi kết thúc ca."
		)
		actions = [
			{"label": "Mở màn hình POS", "route": ["point-of-sale"]},
			{"label": "Đóng ca POS", "route": ["List", "POS Closing Entry"]},
		]
	else:
		summary = (
			f"Tài khoản của bạn hiện **chưa có ca POS nào đang mở** (toàn hệ thống hiện có {all_open_cnt} ca đang mở). "
			"Hãy tạo và Submit một **POS Opening Entry** trước khi bán tại quầy."
		)
		actions = [
			{"label": "Tạo Mở ca POS", "route": ["Form", "POS Opening Entry", "new-pos-opening-entry-1"]},
			{"label": "Mở màn hình POS", "route": ["point-of-sale"]},
		]

	return {
		"data": {"user": user, "own_open_shifts": own_open, "total_open_shifts": all_open_cnt},
		"summary": summary,
		"actions": actions,
	}


def _get_purchase_plans_status():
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
		{"label": "Kế hoạch mua hàng (AI)", "route": ["List", "Purchase Plan"]},
		{"label": "Đơn đặt hàng (PO)", "route": ["List", "Purchase Order"]},
	]
	if plans:
		actions.insert(0, {"label": f"Mở {plans[0].name}", "route": ["Form", "Purchase Plan", plans[0].name]})

	return {
		"data": {"plans": plans, "draft_pos": draft_pos, "to_receive_pos": to_receive_pos},
		"summary": "\n".join(lines),
		"actions": actions,
	}


def _get_transfer_plans_status():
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
		"actions": [{"label": "Mở Transfer Plan", "route": ["List", "Transfer Plan"]}],
	}


def _get_cod_pending_remittance():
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
			{"label": "Mở COD Remittance", "route": ["List", "COD Remittance"]},
			{"label": "Tạo phiếu COD mới", "route": ["Form", "COD Remittance", "new-cod-remittance-1"]},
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


def _get_sales_analytics(store="", period="today"):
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
			"actions": [{"label": "Mở Omni Dashboard", "route": ["omni-dashboard"]}],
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
		"actions": [{"label": "Mở Omni Dashboard", "route": ["omni-dashboard"]}],
	}


def _get_top_selling_and_low_stock(store="", days=7, low_stock_threshold=5):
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
			{"label": "Xem Stock Balance", "route": ["query-report", "Stock Balance"]},
			{"label": "Mở Omni Dashboard", "route": ["omni-dashboard"]},
		],
	}


def _get_return_requests_status():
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
		"actions": [{"label": "Mở Return Request", "route": ["List", "Return Request"]}],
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


def _get_shipper_cod_limits():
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
			{"label": "Mở COD Remittance", "route": ["List", "COD Remittance"]},
			{"label": "Báo cáo COD theo Shipper", "route": ["query-report", "COD Remittance by Shipper"]},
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
		actions.append({"label": "Kanban Đơn online", "route": ["List", "Sales Order", "Kanban", "Đơn hàng online"]})

	if caps["warehouse"]:
		pp_cnt = frappe.db.count("Purchase Plan", {"status": "Chờ duyệt"})
		tp_cnt = frappe.db.count("Transfer Plan", {"docstatus": 0})
		lines.append(f"- **Kho & Mua hàng:** {pp_cnt} Kế hoạch mua hàng (AI) chờ duyệt · {tp_cnt} Phiếu chuyển kho đang Nháp.")
		data.update({"pending_purchase_plans": pp_cnt, "draft_transfer_plans": tp_cnt})
		actions.append({"label": "Kế hoạch mua hàng (AI)", "route": ["List", "Purchase Plan"]})

	if caps["manager"]:
		cod = _get_cod_pending_remittance()["data"]
		lines.append(
			f"- **Đối soát COD:** {cod['total_orders']} đơn COD đã giao chưa nộp tiền ({_vnd(cod['total_amount'])})."
		)
		data["cod_pending_orders"] = cod["total_orders"]
		data["cod_pending_amount"] = cod["total_amount"]
		actions.append({"label": "Mở COD Remittance", "route": ["List", "COD Remittance"]})

	low_res = _get_top_selling_and_low_stock(days=7, low_stock_threshold=5)["data"]["low_stock"]
	lines.append(f"- **Cảnh báo tồn kho:** Có {len(low_res)} SKU đang ở mức tồn khả dụng ≤ 5.")
	data["low_stock_alerts"] = len(low_res)
	actions.append({"label": "Mở Omni Dashboard", "route": ["omni-dashboard"]})

	return {"data": data, "summary": "\n".join(lines), "actions": actions}


def _get_today_sales_summary():
	return _get_sales_analytics(store="", period="today")


TOOL_HANDLERS = {
	"get_online_order_summary": lambda args, roles=None: _get_online_order_summary(),
	"lookup_sales_order": lambda args, roles=None: _lookup_sales_order((args or {}).get("order_name", "")),
	"check_item_stock": lambda args, roles=None: _check_item_stock((args or {}).get("query", "")),
	"get_pos_shift_status": lambda args, roles=None: _get_pos_shift_status(),
	"get_purchase_plans_status": lambda args, roles=None: _get_purchase_plans_status(),
	"get_transfer_plans_status": lambda args, roles=None: _get_transfer_plans_status(),
	"get_cod_pending_remittance": lambda args, roles=None: _get_cod_pending_remittance(),
	"get_today_sales_summary": lambda args, roles=None: _get_today_sales_summary(),
	"get_sales_analytics": lambda args, roles=None: _get_sales_analytics(
		store=(args or {}).get("store", ""),
		period=(args or {}).get("period", "today"),
	),
	"get_top_selling_and_low_stock": lambda args, roles=None: _get_top_selling_and_low_stock(
		store=(args or {}).get("store", ""),
		days=(args or {}).get("days", 7),
		low_stock_threshold=(args or {}).get("low_stock_threshold", 5),
	),
	"get_return_requests_status": lambda args, roles=None: _get_return_requests_status(),
	"get_active_promotions": lambda args, roles=None: _get_active_promotions(),
	"get_shipper_cod_limits": lambda args, roles=None: _get_shipper_cod_limits(),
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
