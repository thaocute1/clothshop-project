"""Điều phối đơn hàng về chi nhánh POS (Order Routing) và Phân giao Shipper (Shipper Dispatch)."""

import math
import re
import unicodedata

import frappe
from frappe.utils import cint, flt

from omni_retail.constants import (
	CANCELLED,
	DELIVERY_HOME,
	DONE,
	PENDING,
	PROCESSING,
	READY_SHIP,
	RETURNED,
	ROLE_SHIPPER,
	ROLE_STORE_MANAGER,
	SHIPPING,
)
from omni_retail.orders import service, state_machine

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
	cust_city = _norm_city(customer_location.get("city") or customer_location.get("full_address"))
	cust_addr_norm = _norm(customer_location.get("full_address") or "")
	cust_district = _norm_district(customer_location.get("district") or "")
	cust_lat = customer_location.get("latitude")
	cust_lon = customer_location.get("longitude")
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
	"""Use Address GPS when present; otherwise approximate by the city center."""
	if location.get("latitude") not in (None, "", 0) and location.get("longitude") not in (None, "", 0):
		return location
	city = _norm_city(location.get("city") or location.get("full_address"))
	defaults = {
		"ho chi minh": (10.7731, 106.7030),
		"da nang": (16.0604, 108.2213),
		"ha noi": (21.0368, 105.7826),
	}
	coordinates = defaults.get(city)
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
def assign_order_to_store(sales_order_name, store_name, auto_reserve=1, routing_reason=None):
	"""Điều phối đơn hàng về một chi nhánh POS cụ thể, đổi kho xuất & chuyển sang Đang xử lý."""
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

	# Nếu đơn có bật reserve_stock, cập nhật kho trên các Stock Reservation Entry đang mở (nếu có)
	if cint(auto_reserve) and cint(so.get("reserve_stock")) and frappe.db.exists("DocType", "Stock Reservation Entry"):
		sres = frappe.get_all(
			"Stock Reservation Entry",
			filters={"voucher_type": "Sales Order", "voucher_no": so.name, "docstatus": 1, "status": ["!=", "Cancelled"]},
			pluck="name",
		)
		for sre_name in sres:
			frappe.db.set_value("Stock Reservation Entry", sre_name, "warehouse", store.warehouse, update_modified=False)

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

	return {
		"sales_order": so.name,
		"assigned_store": store.name,
		"warehouse": store.warehouse,
		"routing_reason": routing_reason,
	}


@frappe.whitelist()
def list_shippers_with_load():
	"""Liệt kê tất cả Shipper đang hoạt động kèm số đơn đang giao để gợi ý người rảnh nhất."""
	_require_dispatcher()
	shipper_users = frappe.db.sql(
		"""
		SELECT DISTINCT u.name, u.full_name, u.mobile_no
		FROM `tabUser` u
		INNER JOIN `tabHas Role` hr ON hr.parent = u.name AND hr.parenttype = 'User'
		WHERE u.enabled = 1 AND hr.role = %s AND u.name NOT IN ('Administrator', 'Guest')
		ORDER BY u.full_name ASC
		""",
		(ROLE_SHIPPER,),
		as_dict=True,
	)
	loads = frappe.db.sql(
		"""
		SELECT omni_shipper AS shipper, COUNT(*) AS cnt
		FROM `tabSales Order`
		WHERE docstatus = 1 AND omni_is_online = 1 AND omni_status = %s
			AND omni_shipper IS NOT NULL AND omni_shipper != ''
		GROUP BY omni_shipper
		""",
		(SHIPPING,),
		as_dict=True,
	)
	load_map = {r.shipper: cint(r.cnt) for r in loads}
	out = [
		{
			"user": u.name,
			"full_name": u.full_name or u.name,
			"mobile_no": u.mobile_no or "",
			"active_deliveries": load_map.get(u.name, 0),
		}
		for u in shipper_users
	]
	out.sort(key=lambda x: (x["active_deliveries"], x["full_name"]))
	if out:
		out[0]["is_recommended"] = True
	return out


@frappe.whitelist()
def assign_shipper_to_order(sales_order_name, shipper_user, dispatch_immediately=1):
	"""Phân giao đơn hàng trực tiếp cho Shipper (đẩy lên màn hình /shipper của người đó)."""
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

	shipper_name = frappe.utils.get_fullname(shipper_user)

	# Đưa đơn tuần tự theo state_machine tới READY_SHIP
	if so.omni_status == PENDING:
		state_machine.transition(so.name, PROCESSING, actor=frappe.session.user, reason=f"Chuẩn bị phân giao Shipper {shipper_name}")
		so.reload()
	if so.omni_status == PROCESSING:
		state_machine.transition(so.name, READY_SHIP, actor=frappe.session.user, reason=f"Sẵn sàng giao cho Shipper {shipper_name}")
		so.reload()

	if cint(dispatch_immediately) and so.omni_status == READY_SHIP:
		# Chuyển thẳng sang Đang giao hàng và gán cho shipper_user -> hiện ngay tab "Đang giao" của shipper
		state_machine.transition(
			so.name,
			SHIPPING,
			actor=shipper_user,
			reason=f"Quản lý ({frappe.utils.get_fullname(frappe.session.user)}) phân giao trực tiếp cho {shipper_name}",
			system=True,
		)
	else:
		frappe.db.set_value("Sales Order", so.name, "omni_shipper", shipper_user, update_modified=False)
		service.add_log(
			so.name,
			so.omni_status,
			so.omni_status,
			f"Phân công Shipper {shipper_name} phụ trách giao đơn.",
		)

	so.reload()
	return {
		"sales_order": so.name,
		"omni_shipper": so.omni_shipper,
		"shipper_name": shipper_name,
		"omni_status": so.omni_status,
	}


@frappe.whitelist()
def get_pending_dispatch_orders():
	"""Danh sách đơn online chờ điều phối chi nhánh hoặc chờ phân giao Shipper (cho Omni Dashboard)."""
	_require_dispatcher()
	rows = frappe.get_all(
		"Sales Order",
		filters={
			"docstatus": 1,
			"omni_is_online": 1,
			"omni_status": ["in", [PENDING, PROCESSING, READY_SHIP]],
		},
		fields=[
			"name",
			"customer_name",
			"transaction_date",
			"grand_total",
			"omni_status",
			"omni_delivery_method",
			"omni_payment_method",
			"omni_payment_confirmed",
			"omni_assigned_store",
			"omni_shipper",
			"shipping_address_name",
			"customer_address",
		],
		order_by="creation desc",
		limit=30,
	)
	out = []
	for r in rows:
		needs_store = not r.omni_assigned_store
		needs_shipper = r.omni_delivery_method == DELIVERY_HOME and not r.omni_shipper
		if not (needs_store or needs_shipper):
			continue
		addr_name = r.shipping_address_name or r.customer_address
		city = frappe.db.get_value("Address", addr_name, "city") if addr_name else ""
		out.append(
			{
				"name": r.name,
				"customer_name": r.customer_name,
				"city": city or "",
				"grand_total": flt(r.grand_total),
				"omni_status": r.omni_status,
				"omni_delivery_method": r.omni_delivery_method,
				"omni_payment_method": r.omni_payment_method,
				"omni_payment_confirmed": cint(r.omni_payment_confirmed),
				"omni_assigned_store": r.omni_assigned_store or "",
				"omni_shipper": frappe.utils.get_fullname(r.omni_shipper) if r.omni_shipper else "",
				"needs_store": needs_store,
				"needs_shipper": needs_shipper,
			}
		)
	return out


@frappe.whitelist()
def auto_route_pending_orders():
	"""Tự động chia đơn thông minh hàng loạt về chi nhánh tối ưu nhất (chỉ gán khi chi nhánh đủ 100% tồn kho)."""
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
	routed, skipped = [], []
	for so_name in orders:
		suggestion = suggest_store_for_order(so_name)
		stores = suggestion.get("stores") or []
		best = stores[0] if stores else None
		if best and best.get("stock_status") == "full":
			assign_order_to_store(so_name, best["store_name"], auto_reserve=1, routing_reason=best["routing_reason"])
			routed.append({"sales_order": so_name, "store": best["store_name"], "reason": best["routing_reason"]})
		else:
			skipped.append({"sales_order": so_name, "reason": "Không có chi nhánh nào đủ 100% tồn kho"})
	return {"routed": routed, "skipped": skipped}
