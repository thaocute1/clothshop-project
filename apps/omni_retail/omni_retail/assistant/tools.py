"""Các tool tra cứu dữ liệu thật trong ERPNext (read-only, có kiểm tra quyền theo vai trò) cho Desk Assistant."""

import frappe
from frappe.utils import cint, flt, fmt_money, nowdate

from omni_retail.assistant.knowledge import can_access_scope, user_capabilities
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
				"name": "get_today_sales_summary",
				"description": "Xem nhanh doanh thu hôm nay tách theo kênh POS và Web (đơn online hoàn thành) cùng số hóa đơn.",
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


def _get_today_sales_summary():
	today = nowdate()
	pos_row = frappe.db.sql(
		"""
		SELECT COUNT(*) AS cnt, COALESCE(SUM(base_grand_total), 0) AS total
		FROM `tabPOS Invoice`
		WHERE docstatus = 1 AND posting_date = %(today)s
		""",
		{"today": today},
		as_dict=True,
	)[0]
	web_row = frappe.db.sql(
		"""
		SELECT COUNT(*) AS cnt, COALESCE(SUM(si.base_grand_total), 0) AS total
		FROM `tabSales Invoice` si
		INNER JOIN `tabSales Order` so ON so.omni_sales_invoice = si.name
		WHERE si.docstatus = 1 AND so.docstatus = 1
			AND so.omni_is_online = 1 AND so.omni_status = %(done)s
			AND si.posting_date = %(today)s
		""",
		{"today": today, "done": DONE},
		as_dict=True,
	)[0]
	pos_total = flt(pos_row.total)
	web_total = flt(web_row.total)
	grand = pos_total + web_total

	summary = (
		f"**Doanh thu hôm nay ({today}):** **{_vnd(grand)}**\n"
		f"- Kênh **POS tại quầy:** {_vnd(pos_total)} ({cint(pos_row.cnt)} hóa đơn)\n"
		f"- Kênh **Web online (đã hoàn thành):** {_vnd(web_total)} ({cint(web_row.cnt)} đơn)"
	)
	return {
		"data": {
			"date": today,
			"total_revenue": grand,
			"pos_revenue": pos_total,
			"pos_count": cint(pos_row.cnt),
			"web_revenue": web_total,
			"web_count": cint(web_row.cnt),
		},
		"summary": summary,
		"actions": [{"label": "Mở Omni Dashboard", "route": ["omni-dashboard"]}],
	}


TOOL_HANDLERS = {
	"get_online_order_summary": lambda args: _get_online_order_summary(),
	"lookup_sales_order": lambda args: _lookup_sales_order((args or {}).get("order_name", "")),
	"check_item_stock": lambda args: _check_item_stock((args or {}).get("query", "")),
	"get_pos_shift_status": lambda args: _get_pos_shift_status(),
	"get_purchase_plans_status": lambda args: _get_purchase_plans_status(),
	"get_transfer_plans_status": lambda args: _get_transfer_plans_status(),
	"get_cod_pending_remittance": lambda args: _get_cod_pending_remittance(),
	"get_today_sales_summary": lambda args: _get_today_sales_summary(),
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
		return handler(arguments or {})
	except Exception as exc:
		frappe.log_error(title=f"omni_retail assistant tool error: {tool_name}")
		return {
			"data": {"error": f"Lỗi khi tra cứu dữ liệu: {str(exc)[:200]}"},
			"summary": f"Không thể tra cứu dữ liệu lúc này ({str(exc)[:120]}).",
			"actions": [],
		}
