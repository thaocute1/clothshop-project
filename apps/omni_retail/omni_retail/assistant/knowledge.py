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


def portal_action(section_key, roles=None, label=None):
	"""Trả về action button ưu tiên đường dẫn Portal mới phù hợp đúng quyền của vai trò."""
	caps = user_capabilities(roles or [])
	is_mgr = bool(caps.get("manager") or caps.get("admin"))
	is_wh = bool(caps.get("warehouse"))
	is_sales = bool(caps.get("sales"))

	if section_key == "dashboard":
		if is_mgr:
			return {"label": label or "Mở Dashboard Quản trị", "url": "/boss#dashboard"}
		if is_wh:
			return {"label": label or "Mở Dashboard Kho vận", "url": "/warehouse-hub#overview"}
		if is_sales:
			return {"label": label or "Mở Dashboard Bán hàng", "url": "/sales-dashboard"}
		return {"label": label or "Mở Dashboard", "url": "/app/omni-dashboard"}

	if section_key == "finance":
		if is_mgr:
			return {"label": label or "Mở Tài chính", "url": "/boss#finance"}
		return {"label": label or "Mở Dashboard", "url": "/sales-dashboard" if is_sales else "/warehouse-hub#overview"}

	if section_key == "branches":
		if is_mgr:
			return {"label": label or "So sánh Chi nhánh", "url": "/boss#branches"}
		return {"label": label or "Mở Dashboard Bán hàng", "url": "/sales-dashboard"}

	if section_key == "sales":
		if is_mgr:
			return {"label": label or "Quản lý Kinh doanh", "url": "/boss#sales"}
		return {"label": label or "Dashboard Bán hàng", "url": "/sales-dashboard"}

	if section_key == "products":
		if is_mgr:
			return {"label": label or "Danh sách Sản phẩm", "url": "/boss#products"}
		return {"label": label or "Danh sách Sản phẩm", "route": ["List", "Item"]}

	if section_key == "inventory":
		if is_mgr:
			return {"label": label or "Mở Kho vận & Tồn kho", "url": "/boss#inventory"}
		if is_wh:
			return {"label": label or "Tổng quan Kho", "url": "/warehouse-hub#overview"}
		return {"label": label or "Báo cáo Stock Balance", "route": ["query-report", "Stock Balance"]}

	if section_key == "replenishment":
		if is_mgr:
			return {"label": label or "Kế hoạch mua hàng AI", "url": "/boss#replenishment"}
		if is_wh:
			return {"label": label or "Nhập hàng & Kế hoạch AI", "url": "/warehouse-hub#step-1"}
		return {"label": label or "Kế hoạch mua hàng AI", "route": ["List", "Purchase Plan"]}

	if section_key == "transfer":
		if is_mgr:
			return {"label": label or "Yêu cầu chuyển hàng", "url": "/boss#stock-entry"}
		if is_wh:
			return {"label": label or "Điều chuyển kho chi nhánh", "url": "/warehouse-hub#step-3"}
		return {"label": label or "Yêu cầu chuyển hàng", "route": ["List", "Transfer Plan"]}

	if section_key == "suppliers":
		if is_mgr:
			return {"label": label or "Nhà cung cấp & Công nợ", "url": "/boss#suppliers"}
		if is_wh:
			return {"label": label or "Nhập hàng NCC", "url": "/warehouse-hub#step-1"}
		return {"label": label or "Nhà cung cấp", "route": ["List", "Supplier"]}

	if section_key == "delivery":
		if is_mgr:
			return {"label": label or "Giao hàng & Đối soát COD", "url": "/boss#delivery"}
		return {"label": label or "Mở COD Remittance", "route": ["List", "COD Remittance"]}

	if section_key == "reports":
		if is_mgr:
			return {"label": label or "Báo cáo tổng hợp", "url": "/boss#reports"}
		return {"label": label or "Báo cáo Stock Balance", "route": ["query-report", "Stock Balance"]}

	if section_key == "system":
		if caps.get("admin"):
			return {"label": label or "Cấu hình hệ thống", "url": "/boss#system"}
		return {"label": label or "Mở Omni Retail Settings", "route": ["Form", "Omni Retail Settings"]}

	if section_key == "pos":
		return {"label": label or "Mở POS bán hàng", "url": "/pos-hub#quick_pos"}
	if section_key == "bopis":
		return {"label": label or "Bàn giao tại quầy (BOPIS)", "url": "/pos-hub#bopis"}
	if section_key == "boris":
		return {"label": label or "Đổi trả tại quầy (BORIS)", "url": "/pos-hub#boris"}
	if section_key == "close_shift":
		return {"label": label or "Chốt ca POS", "url": "/pos-hub#close-shift"}

	return {"label": label or "Mở Dashboard Quản trị", "url": "/boss#dashboard"}


def resolve_guide_actions(guide, roles=None):
	"""Chuyển danh sách actions của guide (hỗ trợ key `portal`) thành action chuẩn theo vai trò."""
	out = []
	for act in (guide or {}).get("actions") or ():
		if "portal" in act:
			out.append(portal_action(act["portal"], roles=roles, label=act.get("label")))
		else:
			out.append(dict(act))
	return out


# Mỗi guide có: id, title, short_label, scope ("sales" | "warehouse" | "manager" | "any"),
# keywords, reply (markdown), actions (danh sách nút điều hướng Portal mới / fallback Desk), live_tool (tùy chọn).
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
			"1. **Bán hàng & thanh toán:** Mở màn hình **POS bán hàng** (`/pos-hub#quick_pos`), chọn sản phẩm (biến thể màu/size), chọn khách hàng, áp dụng chương trình khuyến mãi hoặc mã coupon (nếu có) → chọn phương thức thanh toán và hoàn tất (`POS Invoice`).\n"
			"2. **Mở ca POS (nếu chưa có ca mở):** Tạo phiếu `POS Opening Entry` (`/app/pos-opening-entry`), chọn hồ sơ POS của chi nhánh, nhập số dư tiền mặt đầu ca → bấm **Submit**.\n"
			"3. **Chốt / Đóng ca POS cuối ngày:** Mở tab **Chốt ca POS** (`/pos-hub#close-shift`) để tổng hợp doanh thu tiền mặt/chuyển khoản và xác nhận đóng ca."
		),
		"actions": [
			{"portal": "pos", "label": "Mở POS bán hàng"},
			{"portal": "close_shift", "label": "Chốt ca POS"},
			{"label": "Mở ca POS (ERP)", "route": ["List", "POS Opening Entry"]},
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
			"1. **Theo dõi & xác nhận đơn:** Quản lý theo dõi tại **Kinh doanh** (`/boss#sales`), nhân viên bán hàng xem tại **Dashboard Bán hàng** (`/sales-dashboard`) → chuyển đơn `Chờ xác nhận` sang **Đang xử lý**.\n"
			"2. **Chuẩn bị giao / nhận:**\n"
			"   - Nếu khách chọn **Giao tại nhà**: chuyển sang **Sẵn sàng giao hàng** (sau đó Shipper sẽ nhận đơn tại `/shipper` để giao).\n"
			"   - Nếu khách chọn **Nhận tại điểm bán (BOPIS)**: chuyển sang **Sẵn sàng nhận tại điểm bán**. Khi khách tới lấy tại quầy, nhân viên bàn giao tại `/pos-hub#bopis` để xác nhận **Thành công**.\n"
			"3. **Xử lý ngoại lệ:**\n"
			"   - Đơn **Giao thất bại**: nhân viên có thể cho giao lại (`Sẵn sàng giao hàng`) hoặc hủy đơn.\n"
			"   - Đơn đã **Thành công**: hỗ trợ đổi trả BORIS tại `/pos-hub#boris` nếu trong hạn đổi trả.\n"
			"4. **Xem dạng Kanban (ERP):** Có thể mở nhanh Kanban Board **`Đơn hàng online`** trên `Sales Order` khi cần lọc sâu."
		),
		"actions": [
			{"portal": "sales", "label": "Quản lý đơn hàng"},
			{"portal": "bopis", "label": "Bàn giao BOPIS"},
			{"label": "Kanban Đơn online (ERP)", "route": ["List", "Sales Order", "Kanban", "Đơn hàng online"]},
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
			"Áp dụng cho đơn online đã giao `Thành công` trong hạn đổi trả (mặc định **7 ngày**), thao tác trực tiếp tại **Đổi trả BORIS** (`/pos-hub#boris`):\n"
			"1. **Quản lý duyệt yêu cầu (`Return Request`):** Mở phiếu ở trạng thái `Chờ duyệt` → kiểm tra lý do & chi nhánh nhận hàng → bấm **Duyệt yêu cầu** (chuyển sang `Chờ nhận hàng hoàn`).\n"
			"2. **Nhân viên quầy nhận hàng hoàn:** Khi khách mang hàng ra chi nhánh, kiểm tra sản phẩm và bấm **Xác nhận đã nhận hàng** tại `/pos-hub#boris`. Hệ thống tự động sinh **Delivery Note Return** (cộng tồn vào kho chi nhánh) và **Credit Note** (giảm doanh thu).\n"
			"3. **Quản lý xác nhận hoàn tiền:** Bấm **Xác nhận hoàn tiền** để tự động tạo **Payment Entry (Pay)** tiền mặt hoặc mã VietQR, hoàn tất quy trình (`Đã hoàn tiền`)."
		),
		"actions": [
			{"portal": "boris", "label": "Mở Đổi trả BORIS"},
			{"label": "Danh sách Return Request (ERP)", "route": ["List", "Return Request"]},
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
			"1. Mở mục **Giao hàng & COD** tại `/boss#delivery` để xem tổng tiền COD từng shipper đang giữ, cảnh báo chạm trần/quá hạn và đối soát.\n"
			"2. Nếu cần lập chứng từ chi tiết trên ERPNext, vào `COD Remittance` (`/app/cod-remittance`) → bấm **Tạo mới**.\n"
			"3. Chọn **Shipper**, ngày đối soát và các đơn COD online đã giao **Thành công** của shipper đó.\n"
			"4. Kiểm tra số tiền dự kiến (`expected_amount`) vs thực thu (`actual_amount`) và bấm **Submit**.\n"
			"5. Hệ thống sẽ **tự động sinh `Payment Entry`** (phiếu thu tiền mặt) cho từng `Sales Invoice` và đánh dấu `omni_cod_remitted = 1` để tránh đối soát trùng."
		),
		"actions": [
			{"portal": "delivery", "label": "Giao hàng & Đối soát COD"},
			{"label": "Tạo phiếu COD (ERP)", "route": ["Form", "COD Remittance", "new-cod-remittance-1"]},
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
			"1. Mở **Kế hoạch mua hàng AI** tại `/boss#replenishment` (Quản lý/Admin) hoặc **1. Nhập hàng** tại `/warehouse-hub#step-1` (Quản lý kho).\n"
			"2. Xem số lượng đề xuất từ thống kê 78 tuần + hệ số điều chỉnh AI, rà soát cột **Số lượng duyệt mua** (`approved_qty`) và **Nhà cung cấp** cho từng SKU.\n"
			"3. Bấm **Duyệt & Tạo PO**: hệ thống tự động gom các SKU theo từng nhà cung cấp và tạo các `Purchase Order` nháp (trạng thái chuyển sang `Đã tạo PO`).\n"
			"4. Bấm **Gửi nhà cung cấp**: hệ thống tự động **Submit** các PO và gửi email kèm file PDF đơn đặt hàng tới nhà cung cấp.\n"
			"5. Khi hàng về kho: tạo **Purchase Receipt** (Phiếu nhập kho) từ PO tương ứng và **Submit** để cộng tồn kho."
		),
		"actions": [
			{"portal": "replenishment", "label": "Kế hoạch mua hàng AI"},
			{"label": "Đơn đặt hàng PO (ERP)", "route": ["List", "Purchase Order"]},
			{"label": "Phiếu nhập kho (ERP)", "route": ["List", "Purchase Receipt"]},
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
			"1. Mở **Yêu cầu chuyển hàng** tại `/boss#stock-entry` (Quản lý/Admin) hoặc **2. Điều chuyển** tại `/warehouse-hub#step-3` (Quản lý kho).\n"
			"2. Chạy chức năng tạo đề xuất chuyển hàng tự động: hệ thống tính tốc độ bán của từng chi nhánh theo `coverage_days` và đối chiếu tồn tại **Kho trung tâm** để gợi ý số lượng chuyển từng SKU.\n"
			"3. Kiểm tra/điều chỉnh số lượng cần chuyển cho từng chi nhánh rồi bấm **Submit**.\n"
			"4. Hệ thống tự động tạo và ghi sổ **`Stock Entry` (`Material Transfer`)** xuất từ Kho trung tâm và nhập vào kho từng chi nhánh."
		),
		"actions": [
			{"portal": "transfer", "label": "Điều chuyển kho chi nhánh"},
			{"label": "Phiếu chuyển kho (ERP)", "route": ["List", "Stock Entry"]},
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
			"- **Xem tồn kho theo chi nhánh:** Mở **Kho vận** tại `/boss#inventory` (Quản lý/Admin) hoặc **Tổng quan Kho** tại `/warehouse-hub#overview` (Quản lý kho). Khi cần xem sổ tồn kho chi tiết trên ERPNext, dùng báo cáo **Stock Balance** (`/app/query-report/Stock Balance`).\n"
			"- **Tra cứu nhanh ngay tại đây:** Bạn có thể nhắn trực tiếp *\"Kiểm tra tồn kho áo thun\"* hoặc *\"Tồn kho mã <SKU>\"*, mình sẽ tra cứu trực tiếp số lượng thực tế tại từng kho giúp bạn.\n"
			"- **Nhập hàng từ NCC:** Thao tác tại `/warehouse-hub#step-1` hoặc tạo `Purchase Receipt` từ `Purchase Order`.\n"
			"- **Chuyển hàng nội bộ:** Dùng `/boss#stock-entry` hoặc `/warehouse-hub#step-3`."
		),
		"actions": [
			{"portal": "inventory"},
			{"portal": "products"},
			{"label": "Báo cáo Stock Balance (ERP)", "route": ["query-report", "Stock Balance"]},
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
			"*(Chức năng này hiện thao tác trên màn hình quản trị ERPNext)*\n"
			"1. **Chương trình khuyến mãi tự động (`Pricing Rule`):** Tạo tại `/app/pricing-rule` theo % hoặc số tiền cho nhóm sản phẩm / sản phẩm cụ thể và chọn khoảng thời gian áp dụng. Áp dụng được cho cả Webshop và POS.\n"
			"2. **Mã giảm giá (`Coupon Code`):** Tạo tại `/app/coupon-code` gắn với `Pricing Rule`, cấu hình giới hạn lượt sử dụng và thời hạn.\n"
			"3. Nhân viên bán hàng có thể nhập mã coupon trực tiếp trên màn hình POS (`/pos-hub#quick_pos`) hoặc khách hàng nhập tại trang `/checkout`."
		),
		"actions": [
			{"label": "Chương trình khuyến mãi (ERP)", "route": ["List", "Pricing Rule"]},
			{"label": "Mã coupon (ERP)", "route": ["List", "Coupon Code"]},
		],
	},
	"dashboard": {
		"id": "dashboard",
		"title": "Xem Dashboard Quản trị tổng hợp",
		"short_label": "Dashboard Quản trị",
		"scope": "manager",
		"keywords": ["dashboard", "bao cao", "doanh thu", "bang dieu hanh", "thong ke"],
		"live_tool": "get_today_sales_summary",
		"reply": (
			"### Dashboard Quản trị MODAURA\n"
			"Truy cập `/boss#dashboard` để theo dõi tổng quan vận hành:\n"
			"- Doanh thu **hôm nay**, **tuần này**, **tháng này** tách theo kênh **Web** vs **POS**.\n"
			"- So sánh hiệu quả từng chi nhánh (**Quận 1**, **Cầu Giấy**, **Hải Châu**) tại `/boss#branches` và tài chính/lợi nhuận tại `/boss#finance`.\n"
			"- Top sản phẩm bán chạy (`/boss#products`), cảnh báo tồn kho (`/boss#inventory`) và xuất báo cáo tại `/boss#reports`."
		),
		"actions": [
			{"portal": "dashboard", "label": "Mở Dashboard Quản trị"},
			{"portal": "branches", "label": "So sánh Chi nhánh"},
			{"portal": "reports", "label": "Báo cáo tổng hợp"},
		],
	},
	"omni_settings": {
		"id": "omni_settings",
		"title": "Cấu hình hệ thống & API Key (Omni Retail Settings)",
		"short_label": "Cấu hình hệ thống & API",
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
			"### Cấu hình hệ thống & API Key\n"
			"- **Cấu hình vận hành nhanh (giao diện mới):** Mở `/boss#system` để bật/tắt PayOS QR, AI dự báo nhập, nhắc nộp COD, hạn giữ đơn BOPIS, hạn đổi trả BORIS, hạn mức giữ COD và xem nhật ký hoạt động.\n"
			"- **Cấu hình API Key chi tiết (ERPNext):** Truy cập [Omni Retail Settings](/app/omni-retail-settings) (`/app/omni-retail-settings`) để nhập `OpenRouter API Key`, `Model`, `payOS Client ID / API Key / Checksum Key`, `VietQR` và `Webhook API Key`."
		),
		"actions": [
			{"portal": "system", "label": "Cấu hình hệ thống"},
			{"label": "Cấu hình API Key (ERP)", "route": ["Form", "Omni Retail Settings"]},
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
		"- Mọi câu hỏi về số liệu (doanh thu theo chi nhánh/ngày, sản phẩm bán chạy/sắp hết, đề xuất nhập, nhà cung cấp, công nợ, trả hàng BORIS, khuyến mãi, đơn chậm, COD) **BẮT BUỘC gọi tool thực tế** và nêu rõ **thời điểm lấy dữ liệu** đúng theo trường `as_of` (tuyệt đối không tự bịa giờ).",
		"- **Đơn vị tiền tệ (QUAN TRỌNG):** Mọi trường số tiền trong kết quả tool đều tính trực tiếp bằng **đồng (VND)**, KHÔNG phải nghìn đồng. Tuyệt đối giữ nguyên đúng giá trị số từ tool/formatted_summary (ví dụ `3000.0` là **3.000 đ**, TUYỆT ĐỐI KHÔNG tự nhân thêm 1.000 thành 3.000.000 đ).",
		"- Tuyệt đối không bịa số liệu, không tự thực hiện giao dịch thay đổi dữ liệu và tuân thủ nghiêm ngặt phạm vi quyền hạn của vai trò hiện tại.",
		"- **Nguyên tắc dẫn đường dẫn trang nội bộ (QUAN TRỌNG):**",
		"  - **LUÔN ưu tiên đường dẫn Portal mới** tương đối (bắt đầu bằng `/boss#...`, `/pos-hub#...`, `/warehouse-hub#...`, `/store-dashboard`, `/sales-dashboard`, `/shipper`) thay cho các trang ERPNext cũ (KHÔNG dẫn `/app/omni-dashboard` hay `/app/point-of-sale`).",
		"  - **CHỈ dùng đường dẫn cũ `/app/...`** cho các màn hình chưa có trên Portal mới (như `Pricing Rule` `/app/pricing-rule`, `Coupon Code` `/app/coupon-code`, cấu hình API Key `/app/omni-retail-settings`, mở chi tiết 1 chứng từ cụ thể `/app/sales-order/<mã>`, hoặc báo cáo sổ chi tiết `/app/query-report/...`). Không tự bịa tên miền ngoài.",
		"",
		"## Bản đồ đường dẫn Portal mới (ưu tiên) & nghiệp vụ MODAURA",
	]

	if caps["manager"]:
		sections.extend(
			[
				"- **Cổng Quản trị (`/boss`):**",
				"  - Tổng quan & Doanh thu: `/boss#dashboard` | Kinh doanh & Đơn hàng: `/boss#sales` | Sản phẩm: `/boss#products`",
				"  - Kho vận & Tồn kho: `/boss#inventory` | Yêu cầu chuyển hàng: `/boss#stock-entry` | Nhà cung cấp & Công nợ: `/boss#suppliers`",
				"  - Kế hoạch mua hàng AI: `/boss#replenishment` | Giao hàng & Đối soát COD: `/boss#delivery`",
				"  - Tài chính & Lợi nhuận: `/boss#finance` | So sánh Chi nhánh: `/boss#branches` | Báo cáo tổng hợp: `/boss#reports`",
				"  - Dashboard chi nhánh: `/store-dashboard` | Dashboard bán hàng: `/sales-dashboard`",
			]
		)
	if caps["sales"]:
		sections.extend(
			[
				"- **Bán hàng tại quầy (POS — `/pos-hub`):** Bán hàng nhanh tại `/pos-hub#quick_pos`, bàn giao đơn nhận tại quầy (BOPIS) tại `/pos-hub#bopis`, đổi trả BORIS tại `/pos-hub#boris`, chốt/đóng ca POS tại `/pos-hub#close-shift`. Nếu cần mở ca trên ERPNext dùng `/app/pos-opening-entry`.",
				"- **Vòng đời đơn online (`Sales Order` với `omni_is_online = 1`):** `Chờ xác nhận` → `Đang xử lý` → `Sẵn sàng giao hàng` (Giao tại nhà, Shipper giao qua `/shipper`) hoặc `Sẵn sàng nhận tại điểm bán` (Click & Collect, bàn giao tại `/pos-hub#bopis` → `Thành công`). Quản lý theo dõi tại `/boss#sales`, nhân viên bán hàng xem tại `/sales-dashboard` (hoặc Kanban ERP `/app/sales-order/view/kanban/Đơn hàng online`).",
				"- **Trả hàng tại quầy (BORIS — `Return Request`):** Xử lý tại `/pos-hub#boris` (hoặc danh sách ERP `/app/return-request`): Quản lý duyệt (`Chờ nhận hàng hoàn`) → Nhân viên quầy nhận hàng sinh `Delivery Note Return` + `Credit Note` (`Chờ hoàn tiền`) → Quản lý xác nhận hoàn tiền sinh `Payment Entry (Pay)`.",
			]
		)
	if caps["manager"]:
		sections.extend(
			[
				"- **Đối soát COD (`COD Remittance`):** Theo dõi & đối soát tại `/boss#delivery` (hoặc tạo phiếu chi tiết tại `/app/cod-remittance`). Submit sẽ tự động tạo `Payment Entry` và đánh dấu `omni_cod_remitted = 1`.",
				"- **Khuyến mãi & Coupon (chưa có trên Portal mới — dùng `/app/...`):** Quản lý qua `Pricing Rule` (`/app/pricing-rule`) và `Coupon Code` (`/app/coupon-code`).",
			]
		)
	if caps["warehouse"]:
		wh_rep = "`/boss#replenishment` (Quản lý/Admin) hoặc `/warehouse-hub#step-1` (Kho)" if caps["manager"] else "`/warehouse-hub#step-1`"
		wh_trf = "`/boss#stock-entry` (Quản lý/Admin) hoặc `/warehouse-hub#step-3` (Kho)" if caps["manager"] else "`/warehouse-hub#step-3`"
		sections.extend(
			[
				f"- **Kế hoạch mua hàng AI (`Purchase Plan`):** Truy cập {wh_rep} để rà soát `approved_qty` → bấm **Duyệt & Tạo PO** → **Gửi nhà cung cấp** → khi hàng về tạo `Purchase Receipt` (`/app/purchase-receipt`).",
				f"- **Điều chuyển kho chi nhánh (`Transfer Plan`):** Truy cập {wh_trf} để tạo đề xuất chuyển hàng từ `Kho trung tâm` về các chi nhánh (`Quận 1`, `Cầu Giấy`, `Hải Châu`) → Submit tự tạo `Stock Entry` (`Material Transfer`).",
				"- **Tổng quan & Kiểm kê Kho:** `/warehouse-hub#overview` (tổng quan tồn kho) và `/warehouse-hub#step-4` (kiểm kê & hàng hoàn).",
			]
		)
	if caps["admin"]:
		sections.append(
			"- **Cấu hình hệ thống & API Key:** Cấu hình vận hành chung (PayOS/AI toggle, hạn BOPIS/BORIS, trần COD, người dùng) tại `/boss#system` và `/boss#users`. Riêng các **API Key** (`OpenRouter API Key`, `Model`, `payOS Client ID/API Key/Checksum`, `VietQR`, `Webhook API Key`) chưa có trên Portal mới nên cấu hình tại `/app/omni-retail-settings`."
		)
	if not caps["manager"]:
		if caps["warehouse"]:
			sections.append(
				"- **Tồn kho & Báo cáo:** Xem tổng quan kho tại `/warehouse-hub#overview`; khi cần sổ tồn kho chi tiết dùng `/app/query-report/Stock Balance` hoặc `/app/query-report/Stock Ledger`."
			)
		else:
			sections.append(
				"- **Dashboard & Tồn kho:** Xem tình hình bán hàng tại `/sales-dashboard`; khi cần sổ tồn kho chi tiết dùng `/app/query-report/Stock Balance`."
			)
	return "\n".join(sections)
