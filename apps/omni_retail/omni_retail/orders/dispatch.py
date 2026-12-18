"""Điều phối đơn hàng về chi nhánh POS (Order Routing) và Phân giao Shipper (Shipper Dispatch)."""

import math
import re
import unicodedata

import frappe
from frappe.utils import cint, flt

from omni_retail.constants import (
	CANCELLED,
	DELIVERY_HOME,
	DISPATCH_ASSIGNED,
	DISPATCH_NOT_REQUIRED,
	DISPATCH_WAITING,
	DONE,
	PAY_TRANSFER,
	PENDING,
	PROCESSING,
	READY_PICKUP,
	READY_SHIP,
	RETURNED,
	ROLE_SHIPPER,
	ROLE_STORE_MANAGER,
	SHIPPING,
)
from omni_retail.orders import service, state_machine

MANUAL_ROUTING_REASON = "Cần xử lý thủ công - Thiếu tồn chi nhánh"

CITY_ALIASES = {
	"hcm": "ho chi minh",
	"tphcm": "ho chi minh",
	"tp hcm": "ho chi minh",
	"tp ho chi minh": "ho chi minh",
	"sai gon": "ho chi minh",
	"ho chi minh": "ho chi minh",
	"hn": "ha noi",
	"tp ha noi": "ha noi",
	"ha noi": "ha noi",
	"dn": "da nang",
	"tp da nang": "da nang",
	"da nang": "da nang",
	"hp": "hai phong",
	"hai phong": "hai phong",
	"can tho": "can tho",
	"hue": "hue",
	"thua thien hue": "hue",
	"nha trang": "nha trang",
	"khanh hoa": "nha trang",
	"vung tau": "vung tau",
	"ba ria vung tau": "vung tau",
	"bien hoa": "bien hoa",
	"dong nai": "bien hoa",
	"binh duong": "binh duong",
	"thu dau mot": "binh duong",
}

DEFAULT_CITY_COORDS = {
	"ho chi minh": (10.7731, 106.7030),
	"da nang": (16.0604, 108.2213),
	"ha noi": (21.0368, 105.7826),
	"hai phong": (20.8449, 106.6881),
	"can tho": (10.0452, 105.7469),
	"hue": (16.4637, 107.5909),
	"nha trang": (12.2388, 109.1967),
	"vung tau": (10.3460, 107.0843),
	"bien hoa": (10.9574, 106.8427),
	"binh duong": (10.9804, 106.6519),
}

DEFAULT_DISTRICT_COORDS = {
	# TP. Hồ Chí Minh
	("ho chi minh", "1"): (10.7731, 106.7030),
	("ho chi minh", "district 1"): (10.7731, 106.7030),
	("ho chi minh", "2"): (10.7872, 106.7498),
	("ho chi minh", "district 2"): (10.7872, 106.7498),
	("ho chi minh", "3"): (10.7844, 106.6844),
	("ho chi minh", "district 3"): (10.7844, 106.6844),
	("ho chi minh", "4"): (10.7578, 106.7013),
	("ho chi minh", "district 4"): (10.7578, 106.7013),
	("ho chi minh", "5"): (10.7540, 106.6634),
	("ho chi minh", "district 5"): (10.7540, 106.6634),
	("ho chi minh", "7"): (10.7340, 106.7218),
	("ho chi minh", "district 7"): (10.7340, 106.7218),
	("ho chi minh", "10"): (10.7746, 106.6679),
	("ho chi minh", "district 10"): (10.7746, 106.6679),
	("ho chi minh", "binh thanh"): (10.8106, 106.7091),
	("ho chi minh", "tan binh"): (10.8015, 106.6526),
	("ho chi minh", "phu nhuan"): (10.7992, 106.6803),
	("ho chi minh", "go vap"): (10.8387, 106.6653),
	("ho chi minh", "thu duc"): (10.8507, 106.7719),
	# Đà Nẵng
	("da nang", "hai chau"): (16.0604, 108.2213),
	("da nang", "thanh khe"): (16.0634, 108.1886),
	("da nang", "son tra"): (16.0867, 108.2481),
	("da nang", "ngu hanh son"): (16.0044, 108.2498),
	("da nang", "lien chieu"): (16.0886, 108.1494),
	("da nang", "cam le"): (16.0048, 108.2039),
	# Hà Nội
	("ha noi", "cau giay"): (21.0368, 105.7826),
	("ha noi", "hoan kiem"): (21.0288, 105.8525),
	("ha noi", "ba dinh"): (21.0341, 105.8195),
	("ha noi", "dong da"): (21.0181, 105.8273),
	("ha noi", "hai ba trung"): (21.0076, 105.8559),
	("ha noi", "thanh xuan"): (20.9937, 105.8114),
	("ha noi", "tay ho"): (21.0686, 105.8226),
	("ha noi", "nam tu liem"): (21.0118, 105.7541),
	("ha noi", "long bien"): (21.0459, 105.8939),
	("ha noi", "ha dong"): (20.9628, 105.7689),
}


def _norm(text):
	s = unicodedata.normalize("NFD", str(text or "").lower())
	s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
	s = s.replace("đ", "d")
	s = re.sub(r"[^a-z0-9\s]", " ", s)
	return re.sub(r"\s+", " ", s).strip()


def _norm_city(text):
	n = _norm(text)
	if not n:
		return ""
	for alias, canonical in CITY_ALIASES.items():
		if alias == n or alias in n:
			return canonical
	return n


def _norm_district(text):
	n = _norm(text)
	n = re.sub(r"^(quan|huyen|thi xa|q)\s+", "", n).strip()
	return n


def haversine_km(lat1, lon1, lat2, lon2):
	"""Khoảng cách đường chim bay (km) giữa 2 tọa độ GPS."""
	r = 6371.0
	p1, p2 = math.radians(flt(lat1)), math.radians(flt(lat2))
	dp = math.radians(flt(lat2) - flt(lat1))
	dl = math.radians(flt(lon2) - flt(lon1))
	a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
	return round(2 * r * math.asin(math.sqrt(min(1.0, a))), 2)


def rank_stores(stores, order_items, customer_location, warehouse_stock, store_loads):
	"""Hàm thuần Python xếp hạng chi nhánh tối ưu:
	(1) Đủ tồn kho 100% -> (2) Gần vị trí khách nhất (cùng quận / cùng TP / Haversine) -> (3) Ít đơn tồn đọng nhất.
	"""
	loc = _location_with_default_gps(dict(customer_location or {}))
	cust_city = _norm_city(loc.get("city") or loc.get("full_address"))
	cust_addr_norm = _norm(loc.get("full_address") or "")
	cust_district = _norm_district(loc.get("district") or "")
	cust_lat = loc.get("latitude")
	cust_lon = loc.get("longitude")
	has_cust_gps = cust_lat not in (None, "", 0) and cust_lon not in (None, "", 0)

	ranked = []
	for st in stores or ():
		wh = st.get("warehouse")
		stock_map = warehouse_stock.get(wh) or {}
		item_breakdown = []
		all_sufficient = True
		any_available = False

		for it in order_items or ():
			code = it.get("item_code")
			req_qty = flt(it.get("qty"))
			is_stock = cint(it.get("is_stock_item", 1))
			avail = flt(stock_map.get(code, 0)) if is_stock else req_qty
			avail = max(0.0, avail)
			sufficient = (not is_stock) or (avail >= req_qty)
			if not sufficient:
				all_sufficient = False
			if avail > 0:
				any_available = True
			item_breakdown.append(
				{
					"item_code": code,
					"item_name": it.get("item_name") or code,
					"required_qty": req_qty,
					"available_qty": avail,
					"sufficient": sufficient,
				}
			)

		if all_sufficient:
			stock_tier = 0
			stock_status = "full"
			stock_label = "Đủ hàng 100%"
		elif any_available:
			stock_tier = 1
			stock_status = "partial"
			stock_label = "Thiếu một phần"
		else:
			stock_tier = 2
			stock_status = "empty"
			stock_label = "Hết hàng"

		st_city = _norm_city(st.get("city") or st.get("address"))
		st_district = _norm_district(st.get("district") or "")
		same_city = bool(cust_city and st_city and cust_city == st_city)
		same_district = False
		if st_district:
			if cust_district and st_district == cust_district:
				same_district = True
			elif same_city and (
				f"quan {st_district}" in cust_addr_norm
				or f"q {st_district}" in cust_addr_norm
				or (len(st_district) > 2 and st_district in cust_addr_norm)
			):
				same_district = True

		if same_city and same_district:
			geo_tier = 0
			geo_label = f"Cùng khu vực {st.get('district') or st.get('city')}"
		elif same_city:
			geo_tier = 1
			geo_label = f"Cùng {st.get('city') or 'thành phố'}"
		else:
			geo_tier = 2
			geo_label = st.get("city") or "Khác khu vực"

		distance_km = None
		if has_cust_gps and st.get("latitude") not in (None, "", 0) and st.get("longitude") not in (None, "", 0):
			distance_km = haversine_km(cust_lat, cust_lon, st.get("latitude"), st.get("longitude"))

		active_orders = cint(store_loads.get(st.get("name"), 0))

		reason_parts = [stock_label, geo_label]
		if distance_km is not None:
			reason_parts.append(f"Cách ~{distance_km} km")
		reason_parts.append(f"Đang xử lý: {active_orders} đơn")

		ranked.append(
			{
				"store_name": st.get("name"),
				"display_name": st.get("store_name") or st.get("name"),
				"warehouse": wh,
				"city": st.get("city") or "",
				"district": st.get("district") or "",
				"address": st.get("address") or "",
				"stock_status": stock_status,
				"stock_label": stock_label,
				"geo_label": geo_label,
				"distance_km": distance_km,
				"active_orders": active_orders,
				"items": item_breakdown,
				"routing_reason": " · ".join(reason_parts),
				"_sort_key": (
					stock_tier,
					geo_tier,
					distance_km if distance_km is not None else 999999.0,
					active_orders,
					st.get("name") or "",
				),
			}
		)

	ranked.sort(key=lambda r: r["_sort_key"])
	for idx, row in enumerate(ranked):
		row.pop("_sort_key", None)
		row["is_recommended"] = idx == 0 and row["stock_status"] == "full"
	return ranked


def _require_dispatcher():
	roles = set(frappe.get_roles())
	if frappe.session.user != "Administrator" and not roles.intersection({ROLE_STORE_MANAGER, "System Manager"}):
		frappe.throw("Chỉ Quản lý điểm bán lẻ hoặc System Manager mới có quyền điều phối đơn hàng.", frappe.PermissionError)


def _extract_customer_location(so):
	addr_name = so.get("shipping_address_name") or so.get("customer_address")
	if not addr_name or not frappe.db.exists("Address", addr_name):
		return _location_with_default_gps(
			{"city": "", "district": "", "full_address": so.get("address_display") or ""}
		)
	address_meta = frappe.get_meta("Address")
	fields = ["address_line1", "address_line2", "city", "county", "state"]
	fields.extend(field for field in ("latitude", "longitude") if address_meta.has_field(field))
	addr = frappe.db.get_value(
		"Address",
		addr_name,
		fields,
		as_dict=True,
	)
	full = ", ".join(x.strip() for x in (addr.address_line1, addr.address_line2, addr.county, addr.city, addr.state) if x and x.strip())
	return _location_with_default_gps({
		"city": addr.city or addr.state or "",
		"district": addr.county or "",
		"full_address": full,
		"latitude": addr.get("latitude"),
		"longitude": addr.get("longitude"),
	})


def _location_with_default_gps(location):
	"""Use Address GPS when present; otherwise resolve by district/city mapping."""
	if location.get("latitude") not in (None, "", 0) and location.get("longitude") not in (None, "", 0):
		return location

	full_norm = _norm(location.get("full_address") or "")
	city = _norm_city(location.get("city") or location.get("full_address"))
	district = _norm_district(location.get("district") or "")

	# Thử khớp quận từ full_address nếu Address chưa điền trường county/district riêng
	if not district and full_norm:
		for c_key, d_key in DEFAULT_DISTRICT_COORDS:
			if city and c_key != city:
				continue
			if (
				f"quan {d_key}" in full_norm
				or f"q {d_key}" in full_norm
				or f"district {d_key}" in full_norm
				or (len(d_key) > 2 and d_key in full_norm)
			):
				district = d_key
				if not city:
					city = c_key
				break

	coordinates = None
	if city and district:
		coordinates = DEFAULT_DISTRICT_COORDS.get((city, district))
	if not coordinates and district:
		matches = [coords for (_c, d_key), coords in DEFAULT_DISTRICT_COORDS.items() if d_key == district]
		if len(matches) == 1:
			coordinates = matches[0]
	if not coordinates and city:
		coordinates = DEFAULT_CITY_COORDS.get(city)

	if coordinates:
		location["latitude"], location["longitude"] = coordinates
	return location


@frappe.whitelist()
def suggest_store_for_order(sales_order_name):
	"""Gợi ý & xếp hạng chi nhánh POS tối ưu cho đơn hàng online."""
	_require_dispatcher()
	if not frappe.db.exists("Sales Order", sales_order_name):
		frappe.throw("Không tìm thấy đơn hàng.")
	so = frappe.get_doc("Sales Order", sales_order_name)

	stores = frappe.get_all(
		"Retail Store",
		filters={"is_active": 1},
		fields=["name", "store_name", "warehouse", "city", "district", "address", "latitude", "longitude"],
		order_by="store_name asc",
	)
	whs = [s.warehouse for s in stores if s.warehouse]
	item_codes = list({row.item_code for row in so.items})

	warehouse_stock = {}
	if whs and item_codes:
		bins = frappe.get_all(
			"Bin",
			filters={"warehouse": ["in", whs], "item_code": ["in", item_codes]},
			fields=["warehouse", "item_code", "actual_qty", "reserved_qty"],
			limit_page_length=2000,
		)
		for b in bins:
			avail = max(0.0, flt(b.actual_qty) - flt(b.reserved_qty))
			warehouse_stock.setdefault(b.warehouse, {})[b.item_code] = avail

	# Đếm tải đơn đang xử lý tại từng chi nhánh
	load_rows = frappe.db.sql(
		"""
		SELECT omni_assigned_store AS store, COUNT(*) AS cnt
		FROM `tabSales Order`
		WHERE docstatus = 1 AND omni_is_online = 1
			AND omni_assigned_store IS NOT NULL AND omni_assigned_store != ''
			AND omni_status IN (%s, %s)
		GROUP BY omni_assigned_store
		""",
		(PROCESSING, READY_SHIP),
		as_dict=True,
	)
	store_loads = {r.store: cint(r.cnt) for r in load_rows}

	order_items = [
		{
			"item_code": row.item_code,
			"item_name": row.item_name,
			"qty": flt(row.stock_qty or row.qty),
			"is_stock_item": cint(frappe.get_cached_value("Item", row.item_code, "is_stock_item")),
		}
		for row in so.items
	]
	cust_loc = _extract_customer_location(so)
	ranked = rank_stores(stores, order_items, cust_loc, warehouse_stock, store_loads)
	return {
		"sales_order": so.name,
		"current_store": so.get("omni_assigned_store") or so.get("omni_pickup_store"),
		"customer_address": cust_loc["full_address"],
		"stores": ranked,
	}


@frappe.whitelist()
def assign_order_to_store(sales_order_name, store_name, auto_reserve=1, routing_reason=None, auto_dispatch_shipper=1):
	"""Điều phối đơn hàng về một chi nhánh POS cụ thể, đổi kho xuất, chuyển sang Đang xử lý và tự động điều phối Shipper thuộc POS đó."""
	_require_dispatcher()
	if not frappe.db.exists("Sales Order", sales_order_name):
		frappe.throw("Không tìm thấy đơn hàng.")
	if not frappe.db.exists("Retail Store", store_name):
		frappe.throw("Không tìm thấy chi nhánh.")

	so = frappe.get_doc("Sales Order", sales_order_name)
	if so.docstatus != 1 or not cint(so.get("omni_is_online")):
		frappe.throw("Chỉ điều phối được đơn hàng online đã xác nhận ghi nhận.")
	if so.omni_status in (DONE, CANCELLED, RETURNED, SHIPPING):
		frappe.throw(f"Không thể đổi chi nhánh khi đơn đang ở trạng thái «{so.omni_status}».")

	store = frappe.get_doc("Retail Store", store_name)
	if not store.warehouse:
		frappe.throw(f"Chi nhánh {store.store_name} chưa cấu hình kho.")

	# Tính lý do điều phối nếu chưa truyền vào
	if not routing_reason:
		suggestion = suggest_store_for_order(sales_order_name)
		matched = next((s for s in suggestion["stores"] if s["store_name"] == store.name), None)
		routing_reason = (matched or {}).get("routing_reason") or f"Điều phối thủ công về {store.store_name}"

	# Cập nhật kho xuất trên Sales Order & từng dòng Sales Order Item
	frappe.db.set_value(
		"Sales Order",
		so.name,
		{
			"omni_assigned_store": store.name,
			"omni_routing_reason": routing_reason,
			"set_warehouse": store.warehouse,
		},
		update_modified=False,
	)
	for row in so.items:
		frappe.db.set_value("Sales Order Item", row.name, "warehouse", store.warehouse, update_modified=False)

	# Nếu đơn có bật reserve_stock, đồng bộ kho trên Stock Reservation Entry đang mở sang kho chi nhánh mới
	if cint(auto_reserve) and cint(so.get("reserve_stock")) and frappe.db.exists("DocType", "Stock Reservation Entry"):
		sres = frappe.get_all(
			"Stock Reservation Entry",
			filters={"voucher_type": "Sales Order", "voucher_no": so.name, "docstatus": 1, "status": ["!=", "Cancelled"]},
			fields=["name", "warehouse"],
		)
		moved_other_wh = any(s.warehouse != store.warehouse for s in sres)
		if sres and moved_other_wh:
			recreated = False
			prev_msg_len = len(getattr(frappe.local, "message_log", []) or [])
			try:
				so.reload()
				so.cancel_stock_reservation_entries()
				so.reload()
				so.create_stock_reservation_entries()
				recreated = True
			except Exception:
				recreated = False
			finally:
				# Ẩn các toast nội bộ màu đỏ/xanh của ERPNext ("Các mục dự trữ tồn kho đã bị hủy/tạo") khi chuyển kho
				if hasattr(frappe.local, "message_log") and isinstance(frappe.local.message_log, list):
					frappe.local.message_log = frappe.local.message_log[:prev_msg_len]
			if not recreated:
				for sre_row in sres:
					frappe.db.set_value("Stock Reservation Entry", sre_row.name, "warehouse", store.warehouse, update_modified=False)

	# Chuyển sang Đang xử lý nếu đang ở Chờ xác nhận
	if so.omni_status == PENDING:
		state_machine.transition(
			so.name,
			PROCESSING,
			actor=frappe.session.user,
			reason=f"Điều phối về chi nhánh {store.store_name}: {routing_reason}",
		)
	else:
		service.add_log(
			so.name,
			so.omni_status,
			so.omni_status,
			f"Điều phối về chi nhánh {store.store_name} (Kho: {store.warehouse}) — {routing_reason}",
		)

	shipper_dispatch = None
	if so.omni_delivery_method == DELIVERY_HOME:
		if cint(auto_dispatch_shipper):
			shipper_dispatch = auto_dispatch_shipper_for_order(so.name, system_auto=True)
		else:
			frappe.db.set_value(
				"Sales Order",
				so.name,
				{
					"omni_shipper_dispatch_status": DISPATCH_WAITING,
					"omni_shipper_dispatch_note": f"Đơn đã gán về {store.store_name} — chờ quản lý điều phối Shipper thủ công.",
				},
				update_modified=False,
			)
	else:
		frappe.db.set_value(
			"Sales Order",
			so.name,
			{
				"omni_shipper_dispatch_status": DISPATCH_NOT_REQUIRED,
				"omni_shipper_dispatch_note": "Đơn nhận tại điểm bán — không cần điều phối Shipper.",
			},
			update_modified=False,
		)

	return {
		"sales_order": so.name,
		"assigned_store": store.name,
		"warehouse": store.warehouse,
		"routing_reason": routing_reason,
		"shipper_dispatch": shipper_dispatch,
	}


def select_best_shipper_for_store(shippers):
	"""Hàm thuần Python xếp hạng & chọn Shipper tối ưu trong cùng một chi nhánh POS.

	Tiêu chí đủ điều kiện:
	- Tài khoản User đang bật (`user_enabled == 1`)
	- Hồ sơ POS Shipper đang hoạt động (`is_active == 1`)
	- Có khả năng nhận đơn (`can_accept_orders == 1`)
	- Không bị khóa nhận đơn do hạn mức/quá hạn COD (`not cod_blocked`)
	- Chưa vượt giới hạn đơn đang giao (`max_active_orders == 0` hoặc `active_deliveries < max_active_orders`)

	Thứ tự ưu tiên giữa các Shipper đủ điều kiện:
	(1) Ít đơn đang giao nhất -> (2) Độ ưu tiên cấu hình (nhỏ hơn ưu tiên hơn) -> (3) Còn nhiều sức chứa hơn -> (4) Tên A-Z.
	"""
	evaluated = []
	for raw in shippers or ():
		s = dict(raw)
		user_enabled = cint(s.get("user_enabled", 1))
		is_active = cint(s.get("is_active", 1))
		can_accept = cint(s.get("can_accept_orders", 1))
		max_orders = cint(s.get("max_active_orders", 0))
		active_deliveries = cint(s.get("active_deliveries", 0))
		priority = cint(s.get("priority", 10))
		cod_blocked = bool(s.get("cod_blocked", False))
		cod_reasons = list(s.get("cod_block_reasons") or [])

		reasons = []
		if not user_enabled:
			reasons.append("Tài khoản đang bị khóa")
		if not is_active:
			reasons.append("Ngừng hoạt động")
		if not can_accept:
			reasons.append("Tạm ngưng nhận đơn")
		if cod_blocked:
			reasons.append("; ".join(cod_reasons) if cod_reasons else "Bị khóa do hạn mức/quá hạn COD")
		if max_orders > 0 and active_deliveries >= max_orders:
			reasons.append(f"Đã đạt giới hạn đơn ({active_deliveries}/{max_orders})")

		is_eligible = len(reasons) == 0
		remaining = (max_orders - active_deliveries) if max_orders > 0 else 999999

		s["is_active"] = is_active
		s["can_accept_orders"] = can_accept
		s["max_active_orders"] = max_orders
		s["active_deliveries"] = active_deliveries
		s["priority"] = priority
		s["cod_blocked"] = cod_blocked
		s["cod_block_reasons"] = cod_reasons
		s["is_eligible"] = is_eligible
		s["ineligible_reason"] = "; ".join(reasons)
		s["is_recommended"] = False
		s["_sort_key"] = (
			0 if is_eligible else 1,
			active_deliveries,
			priority,
			-remaining,
			(s.get("full_name") or s.get("user") or "").lower(),
		)
		evaluated.append(s)

	evaluated.sort(key=lambda x: x["_sort_key"])
	best = None
	for row in evaluated:
		row.pop("_sort_key", None)
		if row["is_eligible"] and best is None:
			row["is_recommended"] = True
			best = row
	return best, evaluated


def _get_pos_shippers_with_load(store_name=None, include_inactive=True):
	"""Truy vấn danh sách POS Shipper (theo chi nhánh nếu truyền store_name) kèm tải đơn & trạng thái COD."""
	from omni_retail.orders.api import get_shipper_cod_status

	if not frappe.db.exists("DocType", "POS Shipper"):
		return None, []

	conds = ["u.name NOT IN ('Administrator', 'Guest')"]
	params = []
	if store_name:
		conds.append("ps.retail_store = %s")
		params.append(store_name)
	if not include_inactive:
		conds.append("ps.is_active = 1 AND u.enabled = 1")

	rows = frappe.db.sql(
		f"""
		SELECT
			ps.name,
			ps.shipper_user AS user,
			COALESCE(NULLIF(u.full_name, ''), ps.shipper_name, ps.shipper_user) AS full_name,
			COALESCE(NULLIF(u.mobile_no, ''), ps.phone, '') AS mobile_no,
			u.enabled AS user_enabled,
			ps.retail_store,
			ps.pos_profile,
			ps.warehouse,
			ps.is_active,
			ps.can_accept_orders,
			ps.max_active_orders,
			ps.priority,
			ps.vehicle_plate,
			ps.notes
		FROM `tabPOS Shipper` ps
		INNER JOIN `tabUser` u ON u.name = ps.shipper_user
		WHERE {' AND '.join(conds)}
		ORDER BY ps.retail_store ASC, ps.priority ASC, full_name ASC
		""",
		tuple(params),
		as_dict=True,
	)

	if not rows:
		return None, []

	shipper_users = [r.user for r in rows]
	loads = frappe.db.sql(
		"""
		SELECT omni_shipper AS shipper, COUNT(*) AS cnt
		FROM `tabSales Order`
		WHERE docstatus = 1 AND omni_is_online = 1 AND omni_status = %s
			AND omni_shipper IN %s
		GROUP BY omni_shipper
		""",
		(SHIPPING, tuple(shipper_users)),
		as_dict=True,
	)
	load_map = {r.shipper: cint(r.cnt) for r in loads}

	enriched = []
	for r in rows:
		cod_status = get_shipper_cod_status(r.user)
		enriched.append(
			{
				"name": r.name,
				"user": r.user,
				"full_name": r.full_name or r.user,
				"mobile_no": r.mobile_no or "",
				"user_enabled": cint(r.user_enabled),
				"retail_store": r.retail_store,
				"pos_profile": r.pos_profile or "",
				"warehouse": r.warehouse or "",
				"is_active": cint(r.is_active),
				"can_accept_orders": cint(r.can_accept_orders),
				"max_active_orders": cint(r.max_active_orders),
				"priority": cint(r.priority),
				"vehicle_plate": r.vehicle_plate or "",
				"notes": r.notes or "",
				"active_deliveries": load_map.get(r.user, 0),
				"held_cod": flt(cod_status.get("held_cod")),
				"cod_blocked": bool(cod_status.get("pickup_blocked")),
				"cod_block_reasons": cod_status.get("block_reasons") or [],
			}
		)

	return select_best_shipper_for_store(enriched)


def _mark_waiting_shipper(so_name, current_status, reason):
	frappe.db.set_value(
		"Sales Order",
		so_name,
		{
			"omni_shipper_dispatch_status": DISPATCH_WAITING,
			"omni_shipper_dispatch_note": reason,
		},
		update_modified=False,
	)
	service.add_log(
		so_name,
		current_status,
		current_status,
		f"Chờ điều phối Shipper thủ công: {reason}",
		actor_name="Hệ thống",
	)


@frappe.whitelist()
def auto_dispatch_shipper_for_order(sales_order_name, system_auto=True):
	"""Tự động điều phối đơn cho Shipper phù hợp nhất thuộc chi nhánh POS đã gán.

	Nếu không có Shipper khả dụng (chưa cấu hình, ngừng hoạt động, tạm ngưng nhận đơn,
	vượt giới hạn đơn hoặc bị khóa COD), đưa đơn vào hàng chờ điều phối thủ công.
	"""
	if not system_auto:
		_require_dispatcher()
	if not frappe.db.exists("Sales Order", sales_order_name):
		frappe.throw("Không tìm thấy đơn hàng.")

	so = frappe.get_doc("Sales Order", sales_order_name)
	if so.docstatus != 1 or not cint(so.get("omni_is_online")):
		frappe.throw("Chỉ điều phối được đơn hàng online đã xác nhận.")

	if so.omni_delivery_method != DELIVERY_HOME:
		frappe.db.set_value(
			"Sales Order",
			so.name,
			{
				"omni_shipper_dispatch_status": DISPATCH_NOT_REQUIRED,
				"omni_shipper_dispatch_note": "Đơn nhận tại điểm bán — không cần điều phối Shipper.",
			},
			update_modified=False,
		)
		return {"dispatched": False, "status": DISPATCH_NOT_REQUIRED, "reason": "Đơn nhận tại điểm bán."}

	if so.omni_status in (DONE, CANCELLED, RETURNED):
		return {"dispatched": False, "status": so.get("omni_shipper_dispatch_status"), "reason": f"Đơn đang ở trạng thái {so.omni_status}."}

	if so.omni_status == SHIPPING and so.get("omni_shipper"):
		return {
			"dispatched": True,
			"status": DISPATCH_ASSIGNED,
			"shipper": so.omni_shipper,
			"shipper_name": frappe.utils.get_fullname(so.omni_shipper),
			"omni_status": so.omni_status,
		}

	store_name = so.get("omni_assigned_store")
	if not store_name:
		reason = "Đơn chưa được phân về chi nhánh POS nào."
		_mark_waiting_shipper(so.name, so.omni_status, reason)
		return {"dispatched": False, "status": DISPATCH_WAITING, "reason": reason}

	if so.omni_payment_method == PAY_TRANSFER and not cint(so.omni_payment_confirmed):
		reason = f"Đơn chuyển khoản chưa xác nhận thanh toán tại {store_name} — chờ xác nhận tiền trước khi bàn giao Shipper."
		_mark_waiting_shipper(so.name, so.omni_status, reason)
		return {"dispatched": False, "status": DISPATCH_WAITING, "reason": reason}

	best, candidates = _get_pos_shippers_with_load(store_name=store_name, include_inactive=True)
	if not best:
		if not candidates:
			reason = f"Chi nhánh {store_name} chưa có tài khoản Shipper nào được cấu hình."
		else:
			summary_reasons = "; ".join(
				f"{c['full_name']} ({c['ineligible_reason']})" for c in candidates[:3]
			)
			reason = f"Không có Shipper khả dụng tại {store_name}: {summary_reasons}."
		_mark_waiting_shipper(so.name, so.omni_status, reason)
		return {"dispatched": False, "status": DISPATCH_WAITING, "reason": reason}

	cap_text = (
		f"{best['active_deliveries']}/{best['max_active_orders']} đơn"
		if best["max_active_orders"] > 0
		else f"{best['active_deliveries']} đơn đang giao"
	)
	dispatch_note = f"Tự động điều phối cho {best['full_name']} (POS {store_name} · tải trước giao: {cap_text})"

	try:
		result = assign_shipper_to_order(
			so.name,
			best["user"],
			dispatch_immediately=1,
			system_auto=True,
			dispatch_note=dispatch_note,
		)
	except frappe.ValidationError as exc:
		reason = f"Không thể tự động bàn giao Shipper tại {store_name}: {exc}"
		_mark_waiting_shipper(so.name, so.omni_status, reason)
		return {"dispatched": False, "status": DISPATCH_WAITING, "reason": reason}

	return {
		"dispatched": True,
		"status": DISPATCH_ASSIGNED,
		"shipper": result["omni_shipper"],
		"shipper_name": result["shipper_name"],
		"omni_status": result["omni_status"],
		"note": dispatch_note,
	}


@frappe.whitelist()
def list_shippers_with_load(store_name=None, sales_order_name=None, include_inactive=1):
	"""Liệt kê Shipper thuộc chi nhánh POS (hoặc toàn bộ POS Shipper) kèm tải đơn, giới hạn và trạng thái COD."""
	_require_dispatcher()
	if sales_order_name and not store_name and frappe.db.exists("Sales Order", sales_order_name):
		store_name = frappe.db.get_value("Sales Order", sales_order_name, "omni_assigned_store")

	_, ranked = _get_pos_shippers_with_load(store_name=store_name, include_inactive=bool(cint(include_inactive)))
	return ranked


@frappe.whitelist()
def get_pos_shipper_overview(store_name=None):
	"""Tổng quan Shipper theo từng chi nhánh POS cho màn hình điều hành."""
	_require_dispatcher()
	_, shippers = _get_pos_shippers_with_load(store_name=store_name or None, include_inactive=True)
	stores = frappe.get_all(
		"Retail Store",
		filters={"is_active": 1},
		fields=["name", "store_name", "warehouse", "pos_profile"],
		order_by="store_name asc",
	)
	return {"stores": stores, "shippers": shippers}


@frappe.whitelist()
def update_pos_shipper_status(shipper_user, is_active=None, can_accept_orders=None, max_active_orders=None, retail_store=None):
	"""Cập nhật nhanh trạng thái hoạt động, khả năng nhận đơn, giới hạn đơn hoặc chi nhánh của Shipper."""
	_require_dispatcher()
	if not shipper_user or not frappe.db.exists("POS Shipper", shipper_user):
		frappe.throw("Không tìm thấy hồ sơ POS Shipper.")
	doc = frappe.get_doc("POS Shipper", shipper_user)
	if is_active is not None:
		doc.is_active = cint(is_active)
	if can_accept_orders is not None:
		doc.can_accept_orders = cint(can_accept_orders)
	if max_active_orders is not None:
		doc.max_active_orders = cint(max_active_orders)
	if retail_store:
		doc.retail_store = retail_store
	doc.save(ignore_permissions=True)
	return doc.as_dict()


@frappe.whitelist()
def assign_shipper_to_order(sales_order_name, shipper_user, dispatch_immediately=1, system_auto=False, dispatch_note=None):
	"""Phân giao đơn hàng cho Shipper thuộc đúng chi nhánh POS (đẩy lên màn hình /shipper của người đó)."""
	if not system_auto:
		_require_dispatcher()
	if not frappe.db.exists("Sales Order", sales_order_name):
		frappe.throw("Không tìm thấy đơn hàng.")
	if not shipper_user or not frappe.db.exists("User", {"name": shipper_user, "enabled": 1}):
		frappe.throw("Tài khoản Shipper không tồn tại hoặc đang bị khóa.")
	if ROLE_SHIPPER not in frappe.get_roles(shipper_user):
		frappe.throw(f"Tài khoản {shipper_user} không có vai trò Shipper.")

	so = frappe.get_doc("Sales Order", sales_order_name)
	if so.docstatus != 1 or not cint(so.get("omni_is_online")):
		frappe.throw("Chỉ phân giao được đơn hàng online.")
	if so.omni_delivery_method != DELIVERY_HOME:
		frappe.throw("Chỉ phân giao Shipper cho đơn Giao tại nhà.")
	if so.omni_status in (DONE, CANCELLED, RETURNED):
		frappe.throw(f"Không thể phân giao Shipper khi đơn ở trạng thái «{so.omni_status}».")

	from omni_retail.omni_retail.doctype.pos_shipper.pos_shipper import get_shipper_profile
	from omni_retail.orders.api import get_shipper_cod_status

	shipper_name = frappe.utils.get_fullname(shipper_user)
	profile = get_shipper_profile(shipper_user)

	if so.get("omni_assigned_store"):
		if not profile or not profile.get("retail_store"):
			frappe.throw(f"Tài khoản {shipper_name} chưa được gán vào chi nhánh POS nào (POS Shipper).")
		if profile.retail_store != so.omni_assigned_store:
			frappe.throw(
				f"Shipper {shipper_name} thuộc chi nhánh {profile.retail_store}, "
				f"không thuộc chi nhánh {so.omni_assigned_store} của đơn hàng."
			)
	elif profile and profile.get("retail_store"):
		# Nếu đơn chưa có chi nhánh nhưng shipper có chi nhánh cố định, giữ nguyên yêu cầu chia chi nhánh trước để tránh lệch kho
		frappe.throw("Vui lòng chia đơn hàng về chi nhánh POS trước khi phân giao Shipper.")

	if profile:
		if not cint(profile.is_active):
			frappe.throw(f"Shipper {shipper_name} đang ngừng hoạt động.")
		if not cint(profile.can_accept_orders):
			frappe.throw(f"Shipper {shipper_name} đang tạm ngưng nhận đơn.")
		max_orders = cint(profile.max_active_orders)
		if max_orders > 0 and so.get("omni_shipper") != shipper_user:
			active_cnt = frappe.db.count(
				"Sales Order",
				{
					"docstatus": 1,
					"omni_is_online": 1,
					"omni_status": SHIPPING,
					"omni_shipper": shipper_user,
				},
			)
			if active_cnt >= max_orders:
				frappe.throw(
					f"Shipper {shipper_name} đã đạt giới hạn tối đa {max_orders} đơn đang giao ({active_cnt}/{max_orders})."
				)

	cod_status = get_shipper_cod_status(shipper_user)
	if cod_status.get("pickup_blocked"):
		reasons = "; ".join(cod_status.get("block_reasons") or [])
		frappe.throw(f"Shipper {shipper_name} đang bị khóa nhận đơn mới: {reasons}.")

	previous_shipper = so.get("omni_shipper")
	previous_shipper_name = frappe.utils.get_fullname(previous_shipper) if previous_shipper else None

	# Đưa đơn tuần tự theo state_machine tới READY_SHIP
	if so.omni_status == PENDING:
		state_machine.transition(
			so.name,
			PROCESSING,
			actor="Hệ thống" if system_auto else frappe.session.user,
			reason=f"Chuẩn bị bàn giao Shipper {shipper_name}",
			system=bool(system_auto),
		)
		so.reload()
	if so.omni_status == PROCESSING:
		state_machine.transition(
			so.name,
			READY_SHIP,
			actor="Hệ thống" if system_auto else frappe.session.user,
			reason=f"Sẵn sàng bàn giao cho Shipper {shipper_name} (POS {so.get('omni_assigned_store') or ''})".strip(),
			system=True,
		)
		so.reload()

	if dispatch_note:
		handover_note = dispatch_note
	elif system_auto:
		handover_note = f"Hệ thống tự động bàn giao cho Shipper {shipper_name} (POS {so.get('omni_assigned_store') or ''})"
	elif previous_shipper and previous_shipper != shipper_user:
		handover_note = (
			f"Quản lý ({frappe.utils.get_fullname(frappe.session.user)}) chuyển bàn giao đơn "
			f"từ {previous_shipper_name} sang {shipper_name}"
		)
	else:
		handover_note = f"Quản lý ({frappe.utils.get_fullname(frappe.session.user)}) bàn giao thủ công cho Shipper {shipper_name}"

	if cint(dispatch_immediately) and so.omni_status == READY_SHIP:
		# Chuyển thẳng sang Đang giao hàng và gán cho shipper_user -> hiện ngay tab "Đang giao" của shipper
		state_machine.transition(
			so.name,
			SHIPPING,
			actor=shipper_user,
			reason=handover_note,
			system=True,
		)
	else:
		frappe.db.set_value("Sales Order", so.name, "omni_shipper", shipper_user, update_modified=False)
		service.add_log(
			so.name,
			so.omni_status,
			so.omni_status,
			handover_note,
			actor_name="Hệ thống" if system_auto else None,
		)

	frappe.db.set_value(
		"Sales Order",
		so.name,
		{
			"omni_shipper_dispatch_status": DISPATCH_ASSIGNED,
			"omni_shipper_dispatch_note": handover_note,
		},
		update_modified=False,
	)

	so.reload()
	return {
		"sales_order": so.name,
		"omni_shipper": so.omni_shipper,
		"shipper_name": shipper_name,
		"omni_status": so.omni_status,
		"omni_assigned_store": so.get("omni_assigned_store"),
		"omni_shipper_dispatch_status": so.get("omni_shipper_dispatch_status"),
		"omni_shipper_dispatch_note": so.get("omni_shipper_dispatch_note"),
	}


@frappe.whitelist()
def get_pending_dispatch_orders():
	"""Danh sách đơn online chờ điều phối chi nhánh, chờ phân giao Shipper hoặc cần xử lý thủ công."""
	_require_dispatcher()
	rows = frappe.get_all(
		"Sales Order",
		filters={
			"docstatus": 1,
			"omni_is_online": 1,
			"omni_status": ["in", [PENDING, PROCESSING, READY_SHIP, READY_PICKUP]],
		},
		fields=[
			"name",
			"customer_name",
			"contact_mobile",
			"transaction_date",
			"grand_total",
			"omni_status",
			"omni_delivery_method",
			"omni_payment_method",
			"omni_payment_confirmed",
			"omni_pickup_store",
			"omni_assigned_store",
			"omni_routing_reason",
			"omni_shipper",
			"omni_shipper_dispatch_status",
			"omni_shipper_dispatch_note",
			"shipping_address_name",
			"customer_address",
			"address_display",
		],
		order_by="creation desc",
		limit=50,
	)
	out = []
	for r in rows:
		reason = r.get("omni_routing_reason") or ""
		needs_manual = MANUAL_ROUTING_REASON in reason or "Cần xử lý thủ công" in reason
		effective_store = r.omni_assigned_store or r.get("omni_pickup_store") or ""
		needs_store = not effective_store
		needs_shipper = r.omni_delivery_method == DELIVERY_HOME and not r.omni_shipper
		if not (needs_store or needs_shipper or needs_manual):
			continue
		addr_name = r.shipping_address_name or r.customer_address
		city = frappe.db.get_value("Address", addr_name, "city") if addr_name else ""
		waiting_shipper = bool(r.omni_assigned_store and needs_shipper)
		out.append(
			{
				"name": r.name,
				"customer_name": r.customer_name,
				"contact_mobile": r.get("contact_mobile") or "",
				"city": city or "",
				"grand_total": flt(r.grand_total),
				"omni_status": r.omni_status,
				"omni_delivery_method": r.omni_delivery_method,
				"omni_payment_method": r.omni_payment_method,
				"omni_payment_confirmed": cint(r.omni_payment_confirmed),
				"omni_pickup_store": r.get("omni_pickup_store") or "",
				"omni_assigned_store": r.omni_assigned_store or "",
				"omni_routing_reason": reason,
				"omni_shipper": frappe.utils.get_fullname(r.omni_shipper) if r.omni_shipper else "",
				"omni_shipper_dispatch_status": r.omni_shipper_dispatch_status or (DISPATCH_WAITING if waiting_shipper else ""),
				"omni_shipper_dispatch_note": r.omni_shipper_dispatch_note or "",
				"needs_store": needs_store,
				"needs_shipper": needs_shipper,
				"needs_manual": needs_manual,
				"waiting_shipper": waiting_shipper,
			}
		)
	return out


@frappe.whitelist()
def auto_route_pending_orders():
	"""Tự động chia đơn thông minh hàng loạt về chi nhánh tối ưu nhất (đủ 100% tồn kho) và tự động điều phối Shipper thuộc POS đó."""
	_require_dispatcher()
	orders = frappe.get_all(
		"Sales Order",
		filters={
			"docstatus": 1,
			"omni_is_online": 1,
			"omni_status": ["in", [PENDING, PROCESSING]],
			"omni_assigned_store": ["in", ["", None]],
		},
		pluck="name",
		order_by="creation asc",
		limit=50,
	)
	routed, dispatched_shipper, waiting_shipper, skipped = [], [], [], []
	for so_name in orders:
		suggestion = suggest_store_for_order(so_name)
		stores = suggestion.get("stores") or []
		best = stores[0] if stores else None
		if best and best.get("stock_status") == "full":
			res = assign_order_to_store(
				so_name,
				best["store_name"],
				auto_reserve=1,
				routing_reason=best["routing_reason"],
				auto_dispatch_shipper=1,
			)
			sd = res.get("shipper_dispatch") or {}
			routed.append(
				{
					"sales_order": so_name,
					"store": best["store_name"],
					"reason": best["routing_reason"],
					"shipper_dispatch": sd,
				}
			)
			if sd.get("dispatched"):
				dispatched_shipper.append(
					{
						"sales_order": so_name,
						"store": best["store_name"],
						"shipper": sd.get("shipper"),
						"shipper_name": sd.get("shipper_name"),
					}
				)
			elif sd.get("status") == DISPATCH_WAITING:
				waiting_shipper.append(
					{
						"sales_order": so_name,
						"store": best["store_name"],
						"reason": sd.get("reason"),
					}
				)
		else:
			frappe.db.set_value("Sales Order", so_name, "omni_routing_reason", MANUAL_ROUTING_REASON, update_modified=False)
			skipped.append({"sales_order": so_name, "reason": MANUAL_ROUTING_REASON})
	return {
		"routed": routed,
		"dispatched_shipper": dispatched_shipper,
		"waiting_shipper": waiting_shipper,
		"skipped": skipped,
	}
