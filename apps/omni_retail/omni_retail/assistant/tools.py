"""Các tool tra cứu dữ liệu thật trong ERPNext (read-only, có kiểm tra quyền theo vai trò) cho Desk Assistant."""

import frappe
from frappe.utils import add_days, cint, date_diff, flt, fmt_money, getdate, now_datetime, nowdate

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
	"get_revenue_comparison": "So sánh doanh thu & lợi nhuận",
	"get_branch_performance": "Hiệu quả các chi nhánh",
	"get_top_selling_products": "Sản phẩm bán chạy",
	"get_low_stock_and_slow_moving": "Cảnh báo tồn kho & tồn lâu",
	"get_replenishment_alerts": "AI Đề xuất nhập hàng",
	"get_supplier_payables_summary": "Công nợ & Nhà cung cấp",
	"get_delayed_orders_and_diagnostics": "Đơn chậm & chẩn đoán tồn/doanh thu",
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


def _as_of():
	return now_datetime().strftime("%d/%m/%Y %H:%M")


def _get_revenue_comparison():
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
		"actions": [{"label": "Mở Dashboard Quản trị", "route": ["boss"]}],
	}


def _get_branch_performance():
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
		"actions": [{"label": "So sánh chi nhánh", "route": ["boss"]}],
	}


def _get_top_selling_products():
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
	return {"data": {"as_of": ts, "items": top}, "summary": "\n".join(lines), "actions": []}


def _get_low_stock_and_slow_moving():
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
	return {"data": {"as_of": ts, "summary": s, "low_rows": low_rows, "slow_rows": slow_rows}, "summary": "\n".join(lines), "actions": []}


def _get_replenishment_alerts():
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
	return {"data": {"as_of": ts, "summary": s, "recommendations": recs[:10]}, "summary": "\n".join(lines), "actions": []}


def _get_supplier_payables_summary():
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
	return {"data": {"as_of": ts, "summary": s, "suppliers": top_pay}, "summary": "\n".join(lines), "actions": []}


def _get_delayed_orders_and_diagnostics():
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
		"actions": [],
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
	"get_revenue_comparison": lambda args: _get_revenue_comparison(),
	"get_branch_performance": lambda args: _get_branch_performance(),
	"get_top_selling_products": lambda args: _get_top_selling_products(),
	"get_low_stock_and_slow_moving": lambda args: _get_low_stock_and_slow_moving(),
	"get_replenishment_alerts": lambda args: _get_replenishment_alerts(),
	"get_supplier_payables_summary": lambda args: _get_supplier_payables_summary(),
	"get_delayed_orders_and_diagnostics": lambda args: _get_delayed_orders_and_diagnostics(),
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
