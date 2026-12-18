"""Kiến thức nghiệp vụ, kịch bản hướng dẫn nhanh và system prompt theo vai trò cho Desk Assistant.

Module này thuần Python (không import frappe) để unit test chạy độc lập không cần site.
"""

import re
import unicodedata

from omni_retail.constants import (
	ROLE_SALES_STAFF,
	ROLE_STORE_MANAGER,
	ROLE_WAREHOUSE_MANAGER,
	STAFF_ROLES,
)


def _strip_accents(text):
	text = unicodedata.normalize("NFD", str(text or "").lower())
	text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
	return text.replace("đ", "d")


def user_capabilities(roles):
	"""Xác định nhóm nghiệp vụ mà người dùng Desk được phép thao tác."""
	role_set = set(roles or ())
	is_admin = "System Manager" in role_set or "Administrator" in role_set
	is_manager = is_admin or ROLE_STORE_MANAGER in role_set
	is_sales = is_manager or ROLE_SALES_STAFF in role_set
	is_warehouse = is_admin or ROLE_WAREHOUSE_MANAGER in role_set
	return {
		"is_staff": bool(role_set.intersection(STAFF_ROLES)) or "Administrator" in role_set,
		"admin": is_admin,
		"manager": is_manager,
		"sales": is_sales,
		"warehouse": is_warehouse,
	}


def role_summary_labels(roles):
	"""Nhãn vai trò hiển thị gọn trên header widget."""
	role_set = set(roles or ())
	labels = []
	for role in (ROLE_STORE_MANAGER, ROLE_WAREHOUSE_MANAGER, ROLE_SALES_STAFF):
		if role in role_set:
			labels.append(role)
	if not labels and ("System Manager" in role_set or "Administrator" in role_set):
		labels.append("Quản trị hệ thống")
	return labels or ["Nhân viên nội bộ"]


# Mỗi guide có: id, title, short_label, scope ("sales" | "warehouse" | "manager" | "any"),
# keywords, reply (markdown), actions (danh sách nút điều hướng Desk), live_tool (tùy chọn).
GUIDES = {
	"pos_selling": {
		"id": "pos_selling",
		"title": "Quy trình bán hàng tại quầy (POS)",
		"short_label": "Bán hàng tại quầy (POS)",
		"scope": "sales",
		"keywords": ["pos", "ban tai quay", "mo ca", "dong ca", "tinh tien", "ban hang tai quay", "ban le"],
		"live_tool": "get_pos_shift_status",
		"reply": (
			"### Quy trình bán hàng tại quầy (POS)\n"
			"1. **Mở ca POS:** Vào `POS Opening Entry` → tạo phiếu mới, chọn hồ sơ POS của chi nhánh và nhập số dư tiền mặt đầu ca → bấm **Submit**.\n"
			"2. **Bán hàng & thanh toán:** Mở màn hình **Bán tại quầy (POS)** (`/app/point-of-sale`), chọn sản phẩm (biến thể màu/size), chọn khách hàng, áp dụng chương trình khuyến mãi hoặc mã coupon (nếu có) → chọn phương thức thanh toán và hoàn tất (`POS Invoice`).\n"
			"3. **Đóng ca POS cuối ngày:** Tạo `POS Closing Entry`, chọn ca đang mở để hệ thống tổng hợp doanh thu tiền mặt/chuyển khoản → đối chiếu và bấm **Submit**."
		),
		"actions": [
			{"label": "Mở màn hình POS", "route": ["point-of-sale"]},
			{"label": "Mở ca POS", "route": ["List", "POS Opening Entry"]},
			{"label": "Đóng ca POS", "route": ["List", "POS Closing Entry"]},
		],
	},
	"online_order_processing": {
		"id": "online_order_processing",
		"title": "Xử lý vòng đời đơn hàng Online",
		"short_label": "Xử lý đơn hàng online",
		"scope": "sales",
		"keywords": [
			"don online",
			"xu ly don",
			"xac nhan don",
			"cho xac nhan",
			"kanban",
			"click & collect",
			"nhan tai diem ban",
			"giao that bai",
			"tra hang",
		],
		"live_tool": "get_online_order_summary",
		"reply": (
			"### Quy trình xử lý đơn hàng Online\n"
			"Mọi đơn online (`Sales Order` có `omni_is_online = 1`) đi theo máy trạng thái chặt chẽ:\n"
			"1. **Xác nhận đơn:** Mở danh sách đơn `Chờ xác nhận` → kiểm tra hàng & thanh toán → chuyển sang **Đang xử lý**.\n"
			"2. **Chuẩn bị giao / nhận:**\n"
			"   - Nếu khách chọn **Giao tại nhà**: chuyển sang **Sẵn sàng giao hàng** (sau đó Shipper sẽ nhận đơn tại `/shipper` để giao).\n"
			"   - Nếu khách chọn **Nhận tại điểm bán**: chuyển sang **Sẵn sàng nhận tại điểm bán**. Khi khách tới lấy tại quầy, nhân viên xác nhận **Thành công**.\n"
			"3. **Xử lý ngoại lệ:**\n"
			"   - Đơn **Giao thất bại**: nhân viên có thể cho giao lại (`Sẵn sàng giao hàng`) hoặc hủy đơn.\n"
			"   - Đơn đã **Thành công**: hỗ trợ chuyển **Đã trả hàng** nếu trong hạn đổi trả.\n"
			"4. **Mẹo theo dõi nhanh:** Chuyển chế độ xem Kanban Board **`Đơn hàng online`** trên `Sales Order`."
		),
		"actions": [
			{
				"label": "Đơn chờ xác nhận",
				"route": ["List", "Sales Order", "List"],
				"filters": {"omni_is_online": 1, "omni_status": "Chờ xác nhận", "docstatus": 1},
			},
			{
				"label": "Đơn đang xử lý",
				"route": ["List", "Sales Order", "List"],
				"filters": {"omni_is_online": 1, "omni_status": "Đang xử lý", "docstatus": 1},
			},
			{"label": "Kanban Đơn online", "route": ["List", "Sales Order", "Kanban", "Đơn hàng online"]},
		],
	},
	"boris_return": {
		"id": "boris_return",
		"title": "Xử lý trả hàng tại quầy (BORIS) & Hoàn tiền",
		"short_label": "Trả hàng BORIS",
		"scope": "sales",
		"keywords": ["boris", "tra hang", "hoan tien", "return request", "doi tra", "credit note"],
		"live_tool": "get_return_requests_status",
		"reply": (
			"### Quy trình xử lý trả hàng tại quầy (BORIS)\n"
			"Áp dụng cho đơn online đã giao `Thành công` trong hạn đổi trả (mặc định **7 ngày**):\n"
			"1. **Quản lý duyệt yêu cầu (`Return Request`):** Mở phiếu ở trạng thái `Chờ duyệt` → kiểm tra lý do & chi nhánh nhận hàng → bấm **Duyệt yêu cầu** (chuyển sang `Chờ nhận hàng hoàn`).\n"
			"2. **Nhân viên quầy nhận hàng hoàn:** Khi khách mang hàng ra chi nhánh, kiểm tra sản phẩm và bấm **Xác nhận đã nhận hàng**. Hệ thống tự động sinh **Delivery Note Return** (cộng tồn vào kho chi nhánh) và **Credit Note** (giảm doanh thu).\n"
			"3. **Quản lý xác nhận hoàn tiền:** Bấm **Xác nhận hoàn tiền** để tự động tạo **Payment Entry (Pay)** tiền mặt hoặc mã VietQR, hoàn tất quy trình (`Đã hoàn tiền`)."
		),
		"actions": [
			{"label": "Danh sách Return Request", "route": ["List", "Return Request"]},
			{
				"label": "Phiếu chờ duyệt",
				"route": ["List", "Return Request", "List"],
				"filters": {"status": "Chờ duyệt"},
			},
		],
	},
	"cod_remittance": {
		"id": "cod_remittance",
		"title": "Đối soát & nộp tiền thu hộ COD",
		"short_label": "Đối soát tiền COD",
		"scope": "manager",
		"keywords": ["cod", "doi soat", "nop tien", "thu ho", "shipper nop tien", "remittance"],
		"live_tool": "get_cod_pending_remittance",
		"reply": (
			"### Quy trình đối soát tiền COD (`COD Remittance`)\n"
			"1. Vào **COD Remittance** → bấm **Tạo mới**.\n"
			"2. Chọn **Shipper** cần đối soát và ngày đối soát.\n"
			"3. Chọn các đơn COD online đã giao **Thành công** của shipper đó.\n"
			"4. Kiểm tra số tiền dự kiến (`expected_amount`) vs thực thu (`actual_amount`) và bấm **Submit**.\n"
			"5. Hệ thống sẽ **tự động sinh `Payment Entry`** (phiếu thu tiền mặt) cho từng `Sales Invoice` và đánh dấu `omni_cod_remitted = 1` để tránh đối soát trùng."
		),
		"actions": [
			{"label": "Mở COD Remittance", "route": ["List", "COD Remittance"]},
			{"label": "Tạo phiếu COD mới", "route": ["Form", "COD Remittance", "new-cod-remittance-1"]},
		],
	},
	"purchase_plan": {
		"id": "purchase_plan",
		"title": "Lập kế hoạch mua hàng (AI) & đặt hàng NCC",
		"short_label": "Mua hàng & tạo PO (AI)",
		"scope": "warehouse",
		"keywords": [
			"mua hang",
			"nhap hang",
			"ke hoach mua",
			"purchase plan",
			"purchase order",
			"tao po",
			"dat hang ncc",
			"nha cung cap",
			"du bao",
		],
		"live_tool": "get_purchase_plans_status",
		"reply": (
			"### Quy trình mua hàng bằng Kế hoạch mua hàng AI (`Purchase Plan`)\n"
			"1. Vào Workspace **Kho & Mua hàng** → mở **Kế hoạch mua hàng (AI)** (`Purchase Plan`).\n"
			"2. Xem số lượng đề xuất từ thống kê 78 tuần + hệ số điều chỉnh AI, rà soát cột **Số lượng duyệt mua** (`approved_qty`) và **Nhà cung cấp** cho từng SKU.\n"
			"3. Bấm **Duyệt & Tạo PO**: hệ thống tự động gom các SKU theo từng nhà cung cấp và tạo các `Purchase Order` nháp (trạng thái chuyển sang `Đã tạo PO`).\n"
			"4. Bấm **Gửi nhà cung cấp**: hệ thống tự động **Submit** các PO và gửi email kèm file PDF đơn đặt hàng tới nhà cung cấp.\n"
			"5. Khi hàng về kho: mở `Purchase Order` tương ứng → bấm **Tạo → Purchase Receipt** (Phiếu nhập kho) và **Submit** để cộng tồn kho."
		),
		"actions": [
			{"label": "Kế hoạch mua hàng AI", "url": "/#replenishment"},
			{"label": "Đơn đặt hàng (PO)", "route": ["List", "Purchase Order"]},
			{"label": "Phiếu nhập kho", "route": ["List", "Purchase Receipt"]},
		],
	},
	"transfer_plan": {
		"id": "transfer_plan",
		"title": "Điều chuyển hàng từ Kho trung tâm về Chi nhánh",
		"short_label": "Điều chuyển kho chi nhánh",
		"scope": "warehouse",
		"keywords": [
			"chuyen kho",
			"dieu chuyen",
			"transfer plan",
			"bo sung hang",
			"ve chi nhanh",
			"kho trung tam",
		],
		"live_tool": "get_transfer_plans_status",
		"reply": (
			"### Quy trình điều chuyển hàng về chi nhánh (`Transfer Plan`)\n"
			"1. Vào Workspace **Kho & Mua hàng** → mở **Yêu cầu chuyển hàng** (`Transfer Plan`).\n"
			"2. Chạy chức năng tạo đề xuất chuyển hàng tự động: hệ thống tính tốc độ bán của từng chi nhánh theo `coverage_days` và đối chiếu tồn tại **Kho trung tâm** để gợi ý số lượng chuyển từng SKU.\n"
			"3. Kiểm tra/điều chỉnh số lượng cần chuyển cho từng chi nhánh rồi bấm **Submit**.\n"
			"4. Hệ thống tự động tạo và ghi sổ **`Stock Entry` (`Material Transfer`)** xuất từ Kho trung tâm và nhập vào kho từng chi nhánh."
		),
		"actions": [
			{"label": "Yêu cầu chuyển hàng", "route": ["List", "Transfer Plan"]},
			{"label": "Phiếu xuất/chuyển kho", "route": ["List", "Stock Entry"]},
		],
	},
	"stock_check": {
		"id": "stock_check",
		"title": "Kiểm tra tồn kho & nhập/xuất kho",
		"short_label": "Kiểm tra tồn kho",
		"scope": "any",
		"keywords": ["ton kho", "kiem tra kho", "so luong ton", "batch", "lo hang", "stock balance", "nhap kho", "xuat kho"],
		"reply": (
			"### Cách kiểm tra tồn kho & thao tác kho\n"
			"- **Xem tồn kho theo chi nhánh:** Mở báo cáo **Stock Balance** (`/app/query-report/Stock Balance`) và lọc theo Kho (`Kho trung tâm`, `Quận 1`, `Cầu Giấy`, `Hải Châu`) hoặc Mã sản phẩm.\n"
			"- **Tra cứu nhanh ngay tại đây:** Bạn có thể nhắn trực tiếp *\"Kiểm tra tồn kho áo thun\"* hoặc *\"Tồn kho mã <SKU>\"*, mình sẽ tra cứu trực tiếp số lượng thực tế tại từng kho giúp bạn.\n"
			"- **Nhập hàng từ NCC:** Tạo `Purchase Receipt` từ `Purchase Order`.\n"
			"- **Chuyển hàng nội bộ:** Dùng `Transfer Plan` hoặc `Stock Entry` (`Material Transfer`)."
		),
		"actions": [
			{"label": "Báo cáo Tồn kho", "route": ["query-report", "Stock Balance"]},
			{"label": "Danh sách Sản phẩm", "route": ["List", "Item"]},
			{"label": "Phiếu nhập/xuất kho", "route": ["List", "Stock Entry"]},
		],
	},
	"promotions": {
		"id": "promotions",
		"title": "Quản lý chương trình khuyến mãi & mã coupon",
		"short_label": "Khuyến mãi & Coupon",
		"scope": "manager",
		"keywords": ["khuyen mai", "coupon", "giam gia", "voucher", "pricing rule"],
		"reply": (
			"### Thiết lập khuyến mãi & mã giảm giá\n"
			"1. **Chương trình khuyến mãi tự động (`Pricing Rule`):** Tạo quy tắc giảm giá theo % hoặc số tiền cho nhóm sản phẩm / sản phẩm cụ thể và chọn khoảng thời gian áp dụng. Áp dụng được cho cả Webshop và POS.\n"
			"2. **Mã giảm giá (`Coupon Code`):** Tạo mã coupon gắn với `Pricing Rule`, cấu hình giới hạn lượt sử dụng và thời hạn.\n"
			"3. Nhân viên bán hàng có thể nhập mã coupon trực tiếp trên màn hình POS hoặc khách hàng nhập tại trang `/checkout`."
		),
		"actions": [
			{"label": "Chương trình khuyến mãi", "route": ["List", "Pricing Rule"]},
			{"label": "Mã coupon", "route": ["List", "Coupon Code"]},
		],
	},
	"dashboard": {
		"id": "dashboard",
		"title": "Xem Bảng điều hành tổng hợp (Omni Dashboard)",
		"short_label": "Báo cáo Omni Dashboard",
		"scope": "manager",
		"keywords": ["dashboard", "bao cao", "doanh thu", "bang dieu hanh", "thong ke"],
		"live_tool": "get_today_sales_summary",
		"reply": (
			"### Bảng điều hành tổng hợp (`Omni Dashboard`)\n"
			"Truy cập `/app/omni-dashboard` để theo dõi:\n"
			"- Doanh thu **hôm nay**, **tuần này** và biểu đồ **7 ngày gần nhất** tách theo kênh **Web** vs **POS**.\n"
			"- So sánh doanh thu giữa các chi nhánh bán lẻ (**Quận 1**, **Cầu Giấy**, **Hải Châu**).\n"
			"- Top sản phẩm bán chạy và các đơn hàng online cần xử lý ngay (`Chờ xác nhận`, `Giao thất bại`)."
		),
		"actions": [
			{"label": "Mở Omni Dashboard", "route": ["omni-dashboard"]},
		],
	},
	"omni_settings": {
		"id": "omni_settings",
		"title": "Cấu hình hệ thống & API Key (Omni Retail Settings)",
		"short_label": "Cấu hình API Key",
		"scope": "admin",
		"keywords": [
			"api key",
			"apikey",
			"openrouter",
			"payos",
			"vietqr",
			"webhook",
			"omni retail settings",
			"cau hinh",
			"cai dat",
		],
		"reply": (
			"### Cấu hình hệ thống & API Key (`Omni Retail Settings`)\n"
			"Truy cập [Omni Retail Settings](/app/omni-retail-settings) (`/app/omni-retail-settings`) để thiết lập:\n"
			"- **AI dự báo & Trợ lý:** `OpenRouter API Key`, `Model`, `API base URL`.\n"
			"- **payOS:** `payOS Client ID`, `payOS API Key`, `payOS Checksum Key`.\n"
			"- **VietQR & Webhook:** Mã ngân hàng, số tài khoản, `Webhook API Key`."
		),
		"actions": [
			{"label": "Mở cấu hình API Key", "route": ["Form", "Omni Retail Settings"]},
		],
	},
}


def can_access_scope(scope, caps):
	if scope == "any":
		return caps["is_staff"]
	if scope == "warehouse_or_manager":
		return bool(caps.get("warehouse") or caps.get("manager") or caps.get("admin"))
	return bool(caps.get(scope))


def available_guides(roles):
	caps = user_capabilities(roles)
	return [
		{
			"id": g["id"],
			"title": g["title"],
			"short_label": g["short_label"],
		}
		for g in GUIDES.values()
		if can_access_scope(g["scope"], caps)
	]


def get_quick_prompts(roles, route=""):
	"""Trả về 4 gợi ý nhanh theo trang Desk hiện tại và vai trò của người dùng."""
	caps = user_capabilities(roles)
	route_norm = str(route or "").lower()
	prompts = []

	def add_guide(guide_id):
		g = GUIDES.get(guide_id)
		if g and can_access_scope(g["scope"], caps):
			if not any(p.get("guide_id") == guide_id for p in prompts):
				prompts.append({"label": g["short_label"], "guide_id": guide_id})

	def add_prompt(label, message, scope="any"):
		if can_access_scope(scope, caps):
			if not any(p.get("label") == label for p in prompts):
				prompts.append({"label": label, "message": message})

	# Ngữ cảnh theo trang hiện tại
	if "point-of-sale" in route_norm or "pos" in route_norm:
		add_guide("pos_selling")
		add_prompt("Kiểm tra ca POS đang mở", "Kiểm tra ca POS đang mở của tôi", "sales")
		add_prompt("Doanh thu hôm nay", "Cho tôi xem doanh thu hôm nay", "any")
	elif "sales-order" in route_norm:
		add_guide("online_order_processing")
		add_prompt("Đơn chờ xác nhận", "Hiện có bao nhiêu đơn online đang chờ xác nhận?", "sales")
		add_guide("cod_remittance")
	elif "purchase-plan" in route_norm or "purchase-order" in route_norm or "purchase-receipt" in route_norm:
		add_guide("purchase_plan")
		add_prompt("Kế hoạch mua hàng chờ duyệt", "Có kế hoạch mua hàng nào đang chờ duyệt không?", "warehouse")
		add_guide("transfer_plan")
	elif "transfer-plan" in route_norm or "stock-entry" in route_norm or "stock" in route_norm:
		add_guide("transfer_plan")
		add_guide("stock_check")
		add_guide("purchase_plan")
	elif "cod-remittance" in route_norm:
		add_guide("cod_remittance")
		add_prompt("Đơn COD chưa đối soát", "Có bao nhiêu đơn COD đã giao nhưng chưa đối soát?", "manager")
	elif "boss" in route_norm:
		add_prompt("So sánh doanh thu tháng", "So sánh doanh thu tháng này với tháng trước.", "manager")
		add_prompt("Chi nhánh doanh thu thấp nhất", "Chi nhánh nào đang có doanh thu thấp nhất?", "manager")
		add_prompt("Sản phẩm cần nhập tuần này", "Sản phẩm nào cần nhập thêm trong tuần này?", "warehouse_or_manager")
		add_prompt("Công nợ nhà cung cấp", "Nhà cung cấp nào đang có công nợ cao?", "warehouse_or_manager")
		add_prompt("Tồn tăng nhưng doanh thu giảm?", "Tại sao tồn kho tăng nhưng doanh thu giảm?", "manager")
		add_prompt("Sản phẩm bán chạy", "Top sản phẩm bán chạy 30 ngày gần nhất?", "sales")
	elif "omni-dashboard" in route_norm:
		add_prompt("Tóm tắt tình hình hôm nay", "Tóm tắt doanh thu hôm nay và các đơn online cần xử lý", "any")
		add_guide("online_order_processing")
		add_guide("purchase_plan")

	# Bổ sung các gợi ý mặc định theo vai trò cho đủ 4 nút
	if caps["sales"]:
		add_guide("pos_selling")
		add_guide("online_order_processing")
	if caps["warehouse"]:
		add_guide("purchase_plan")
		add_guide("transfer_plan")
	if caps["manager"]:
		add_guide("cod_remittance")
	add_guide("stock_check")
	add_guide("dashboard")

	return prompts[:6 if "boss" in route_norm else 4]


def match_guide(message, roles):
	"""Khớp nhanh câu hỏi ngắn với một kịch bản hướng dẫn có sẵn (dùng cho chế độ fallback/hybrid)."""
	text = _strip_accents(message).strip()
	if not text:
		return None
	caps = user_capabilities(roles)
	best_guide = None
	best_score = 0
	for guide in GUIDES.values():
		if not can_access_scope(guide["scope"], caps):
			continue
		score = 0
		for kw in guide["keywords"]:
			if kw in text:
				score += len(kw)
		if score > best_score:
			best_score = score
			best_guide = guide
	return best_guide if best_score >= 3 else None


def extract_route_doc(route):
	"""Trích xuất (doctype, docname) nếu người dùng đang mở một Form cụ thể trên Desk."""
	raw = str(route or "").strip().strip("/")
	if not raw:
		return None, None
	parts = [p for p in raw.split("/") if p]
	if len(parts) >= 3 and parts[0].lower() == "form":
		return parts[1], "/".join(parts[2:])
	return None, None


def _detect_store_keyword(text):
	if any(k in text for k in ("quan 1", "q1", "q.1", "tp.hcm", "hcm", "sai gon")):
		return "Quận 1"
	if any(k in text for k in ("hai chau", "da nang")):
		return "Hải Châu"
	if any(k in text for k in ("cau giay", "ha noi")):
		return "Cầu Giấy"
	return ""


def _detect_period_keyword(text):
	if any(k in text for k in ("30 ngay", "thang nay", "1 thang")):
		return "30_days"
	if any(k in text for k in ("7 ngay", "tuan nay", "1 tuan")):
		return "7_days"
	return "today"


def detect_fallback_tool(message, roles, route=""):
	"""Khi không có LLM, nhận diện ý định tra cứu dữ liệu thật đơn giản để gọi tool trực tiếp."""
	text = _strip_accents(message).strip()
	caps = user_capabilities(roles)

	# Tìm mã đơn hàng kiểu SAL-ORD-2026-00001 hoặc lấy từ Form đang mở
	so_match = re.search(r"\b(sal-ord-\d{4}-\d+)\b", text, re.I)
	if so_match and caps["sales"]:
		return "lookup_sales_order", {"order_name": so_match.group(1).upper()}
	if caps["sales"] and any(k in text for k in ("don nay", "trang thai don nay", "xu ly don nay")):
		doctype, docname = extract_route_doc(route)
		if doctype and doctype.lower() == "sales order" and docname:
			return "lookup_sales_order", {"order_name": docname}

	# Hỏi việc cần làm / tóm tắt vận hành hôm nay
	if caps["is_staff"] and any(
		k in text for k in ("can lam gi", "viec can xu ly", "tong hop hom nay", "tinh hinh van hanh", "canh bao")
	):
		return "get_daily_briefing", {}

	# Hỏi sản phẩm bán chạy / sắp hết hàng
	if caps["is_staff"] and any(k in text for k in ("ban chay", "sap het", "dut size", "thieu hang", "top san pham")):
		store = _detect_store_keyword(text)
		return "get_top_selling_and_low_stock", {"store": store} if store else {}

	# Hỏi tồn kho sản phẩm cụ thể
	stock_match = re.search(r"(?:ton kho|con hang|so luong)\s+(?:cua\s+|ma\s+|san pham\s+)?([a-z0-9\-\s]{2,40})", text)
	if stock_match and caps["is_staff"]:
		query = stock_match.group(1).strip(" ?.!,")
		if query and query not in ("kho", "chi nhanh", "the nao", "o dau", "thap", "tang"):
			return "check_item_stock", {"query": query}

	# Hỏi shipper giữ tiền / chạm trần COD
	if any(k in text for k in ("tran cod", "qua han", "giu tien", "han muc cod", "shipper nao")):
		return ("get_shipper_cod_limits", {}) if caps["manager"] else (None, {})

	if any(k in text for k in ("chua doi soat", "cod chua nop", "tien cod", "don cod")):
		return ("get_cod_pending_remittance", {}) if caps["manager"] else (None, {})
	if any(k in text for k in ("tai sao ton kho", "ton kho tang", "doanh thu giam", "bi cham", "don cham", "don hang dang bi cham")):
		return ("get_delayed_orders_and_diagnostics", {}) if caps["manager"] else (None, {})
	if any(k in text for k in ("nha cung cap", "cong no cao", "cong no ncc", "phai tra ncc")):
		return ("get_supplier_payables_summary", {}) if (caps["manager"] or caps["warehouse"]) else (None, {})
	if any(k in text for k in ("nhap them", "can nhap", "de xuat nhap", "nhap hang tuan")):
		return ("get_replenishment_alerts", {}) if (caps["manager"] or caps["warehouse"]) else (None, {})
	if any(k in text for k in ("chi nhanh nao", "doanh thu thap nhat", "doanh thu cao nhat", "hieu qua cua hang", "so sanh chi nhanh")):
		return ("get_branch_performance", {}) if caps["manager"] else (None, {})
	if any(k in text for k in ("so sanh doanh thu", "thang nay voi thang truoc", "doanh thu thang nay", "loi nhuan")):
		return ("get_revenue_comparison", {}) if caps["manager"] else (("get_today_sales_summary", {}) if caps["is_staff"] else (None, {}))
	if caps["sales"] and any(k in text for k in ("ban chay", "top san pham")):
		return "get_top_selling_products", {}
	if caps["is_staff"] and any(k in text for k in ("ton kho thap", "sap het", "het hang", "ton lau")):
		return "get_low_stock_and_slow_moving", {}
	if any(k in text for k in ("tra hang", "hoan tien", "boris", "return request")):
		return ("get_return_requests_status", {}) if caps["sales"] else (None, {})
	if any(k in text for k in ("khuyen mai", "coupon", "giam gia", "uu dai", "ma giam")):
		return ("get_active_promotions", {}) if caps["sales"] else (None, {})
	if caps["sales"] and any(k in text for k in ("bao nhieu don", "don cho xac nhan", "don online nao", "tinh trang don")):
		return "get_online_order_summary", {}
	if caps["sales"] and any(k in text for k in ("ca pos", "da mo ca", "pos dang mo")):
		return "get_pos_shift_status", {}
	if caps["warehouse"] and any(k in text for k in ("ke hoach mua", "purchase plan", "po nhap", "cho duyet")):
		return "get_purchase_plans_status", {}
	if caps["warehouse"] and any(k in text for k in ("yeu cau chuyen", "transfer plan", "phieu chuyen")):
		return "get_transfer_plans_status", {}
	if caps["is_staff"] and any(
		k in text for k in ("doanh thu", "ban duoc bao nhieu", "tinh hinh hom nay", "tinh hinh kinh doanh")
	):
		args = {"period": _detect_period_keyword(text)}
		store = _detect_store_keyword(text)
		if store:
			args["store"] = store
		return "get_sales_analytics", args
	return None, {}


def build_system_prompt(roles, route="", user_name=""):
	"""System prompt cho OpenRouter LLM, lọc đúng phạm vi nghiệp vụ theo vai trò."""
	caps = user_capabilities(roles)
	role_text = ", ".join(role_summary_labels(roles))
	doctype, docname = extract_route_doc(route)
	route_hint = (
		f" (Đang mở chứng từ `{doctype}`: `{docname}` — nếu người dùng hỏi 'đơn này/phiếu này', hãy tra cứu `{docname}`)"
		if doctype and docname
		else ""
	)
	sections = [
		"Bạn là **Trợ lý nghiệp vụ MODAURA ERP**.",
		f"Người dùng hiện tại: {user_name or 'Nhân viên'} | Vai trò: {role_text} | Trang đang mở: `{route or '/boss'}`{route_hint}.",
		"",
		"## Nguyên tắc trả lời",
		"- Trả lời bằng **tiếng Việt**, ngắn gọn, khách quan, đúng chuẩn ERP doanh nghiệp MODAURA.",
		"- Mọi câu hỏi về số liệu (doanh thu theo chi nhánh/ngày, sản phẩm bán chạy/sắp hết, đề xuất nhập, nhà cung cấp, công nợ, trả hàng BORIS, khuyến mãi, đơn chậm, COD) **BẮT BUỘC gọi tool thực tế** và nêu rõ **thời điểm lấy dữ liệu**.",
		"- Tuyệt đối không bịa số liệu, không tự thực hiện giao dịch thay đổi dữ liệu và tuân thủ nghiêm ngặt phạm vi quyền hạn của vai trò hiện tại.",
		"- Khi dẫn đường dẫn trang nội bộ, luôn dùng đường dẫn tương đối bắt đầu bằng `/app/...` (ví dụ `/app/omni-retail-settings`), không tự bịa tên miền ngoài.",
		"",
		"## Kiến thức nghiệp vụ MODAURA (ERPNext v15 + omni_retail)",
	]

	if caps["sales"]:
		sections.extend(
			[
				"- **Bán hàng tại quầy (POS):** Mở ca `POS Opening Entry` → Bán hàng tại `/app/point-of-sale` (chọn SKU, khách, khuyến mãi/coupon, thanh toán tạo `POS Invoice`) → Đóng ca `POS Closing Entry`.",
				"- **Vòng đời đơn online (`Sales Order` với `omni_is_online = 1`):** `Chờ xác nhận` → `Đang xử lý` → `Sẵn sàng giao hàng` (Giao tại nhà, Shipper giao qua `/shipper`) hoặc `Sẵn sàng nhận tại điểm bán` (Click & Collect, nhân viên giao tại quầy → `Thành công`). Đơn `Giao thất bại` có thể cho giao lại (`Sẵn sàng giao hàng`) hoặc hủy. Xem trực quan trên Kanban Board `Đơn hàng online`.",
				"- **Trả hàng tại quầy (BORIS — `Return Request`):** Khách trả đơn online trong 7 ngày → Quản lý duyệt (`Chờ nhận hàng hoàn`) → Nhân viên quầy nhận hàng sinh `Delivery Note Return` + `Credit Note` (`Chờ hoàn tiền`) → Quản lý xác nhận hoàn tiền sinh `Payment Entry (Pay)`.",
			]
		)
	if caps["manager"]:
		sections.extend(
			[
				"- **Đối soát COD (`COD Remittance`):** Chọn Shipper → chọn các đơn COD online đã `Thành công` chưa đối soát → Submit sẽ tự động tạo `Payment Entry` và đánh dấu `omni_cod_remitted = 1`.",
				"- **Khuyến mãi & Coupon:** Quản lý qua `Pricing Rule` và `Coupon Code`.",
			]
		)
	if caps["warehouse"]:
		sections.extend(
			[
				"- **Kế hoạch mua hàng AI (`Purchase Plan`):** Rà soát số lượng đề xuất & `approved_qty` → bấm **Duyệt & Tạo PO** (tạo `Purchase Order` nháp theo từng NCC) → bấm **Gửi nhà cung cấp** (Submit PO + gửi PDF qua email) → Khi hàng về tạo `Purchase Receipt` để nhập kho.",
				"- **Điều chuyển kho chi nhánh (`Transfer Plan`):** Chạy đề xuất chuyển hàng từ `Kho trung tâm` về các chi nhánh (`Quận 1`, `Cầu Giấy`, `Hải Châu`) → kiểm tra số lượng → Submit sẽ tự tạo và ghi sổ `Stock Entry` (`Material Transfer`).",
			]
		)
	if caps["admin"]:
		sections.append(
			"- **Cấu hình hệ thống & API Key (`Omni Retail Settings`):** Truy cập `/app/omni-retail-settings` để cấu hình `OpenRouter API Key`, `Model` AI, `payOS` (`Client ID`, `API Key`, `Checksum Key`), `VietQR` và `Webhook API Key`."
		)
	if caps["manager"]:
		sections.append(
			"- **Tồn kho & Báo cáo:** Xem tồn kho từng chi nhánh tại báo cáo `Stock Balance` (`/app/query-report/Stock Balance`), xem tổng quan doanh thu Web/POS tại `Omni Dashboard` (`/app/omni-dashboard`)."
		)
	else:
		sections.append(
			"- **Tồn kho & Báo cáo:** Xem tồn kho từng chi nhánh tại báo cáo `Stock Balance` (`/app/query-report/Stock Balance`) và sổ kho tại `Stock Ledger` (`/app/query-report/Stock Ledger`)."
		)
	return "\n".join(sections)
