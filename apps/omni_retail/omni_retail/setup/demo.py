"""Dữ liệu demo: điểm bán, NCC, sản phẩm thời trang có biến thể, tồn theo lô, lịch sử bán 18 tháng,
khuyến mãi, tài khoản cho từng actor. Idempotent: chạy lại sẽ bỏ qua phần đã có.

Chạy: bench --site <site> execute omni_retail.setup.demo.seed
Chỉ cập nhật ảnh sản phẩm: bench --site <site> execute omni_retail.setup.demo.update_demo_product_images
"""

import math
import random
import unicodedata
from pathlib import Path
from xml.etree import ElementTree

import frappe
from frappe.utils import add_days, flt, get_datetime, getdate, nowdate, nowtime

from omni_retail.constants import (
	DONE,
	DELIVERY_HOME,
	DELIVERY_PICKUP,
	PAY_COD,
	PAY_TRANSFER,
	PENDING,
	PROCESSING,
	READY_PICKUP,
	READY_SHIP,
	ROLE_SALES_STAFF,
	ROLE_SHIPPER,
	ROLE_STORE_MANAGER,
	ROLE_WAREHOUSE_MANAGER,
)
from omni_retail.setup import masters
from omni_retail.setup.install import ROLE_PROFILES

PASSWORD = "ClothShop@2026"
HISTORY_WEEKS = 78
HISTORY_TAG = "DEMO-HISTORY"
DEMO_USER_SPECS = (
	("quanly@clothshop.local", "Trần Minh Quản", ROLE_PROFILES[ROLE_STORE_MANAGER], False),
	("kho@clothshop.local", "Lê Thị Kho", ROLE_PROFILES[ROLE_WAREHOUSE_MANAGER], False),
	("banhang@clothshop.local", "Phạm Thu Bán", ROLE_PROFILES[ROLE_SALES_STAFF], False),
	("shipper@clothshop.local", "Võ Văn Giao", [ROLE_SHIPPER], True),
	("khach@clothshop.local", "Nguyễn Văn An", ["Customer"], True),
)

STORES = [
	("ClothShop Quận 1", "12 Lê Lợi, P. Bến Nghé, Quận 1, TP. Hồ Chí Minh", "028 3822 0001"),
	("ClothShop Cầu Giấy", "88 Xuân Thủy, Q. Cầu Giấy, Hà Nội", "024 3766 0002"),
	("ClothShop Hải Châu", "45 Nguyễn Văn Linh, Q. Hải Châu, Đà Nẵng", "0236 365 0003"),
]

SUPPLIERS = {
	"Xưởng may An Phát": ("donhang@anphat.example", 7),
	"Dệt kim Hòa Bình": ("sales@hoabinhknit.example", 14),
	"Denim Sài Gòn": ("order@denimsg.example", 10),
}

GROUPS = ["Áo thun", "Áo sơ mi", "Áo khoác", "Áo len", "Quần dài", "Quần short", "Váy đầm"]

# (mã, tên, dòng SP, giá bán, giá vốn, NCC, màu, sức bán cơ sở/tuần/SKU, tồn mỗi SKU tại kho trung tâm)
PRODUCTS = [
	("ATN01", "Áo thun cotton basic", "Áo thun", 199000, 85000, "Xưởng may An Phát", ["Đen", "Trắng"], 5.0, 70),
	("ATN02", "Áo thun oversize in hình", "Áo thun", 259000, 110000, "Xưởng may An Phát", ["Đen", "Be"], 3.5, 60),
	("APL01", "Áo polo pique", "Áo thun", 329000, 150000, "Xưởng may An Phát", ["Xanh navy", "Trắng"], 3.0, 45),
	("ASM01", "Áo sơ mi oxford dài tay", "Áo sơ mi", 399000, 180000, "Xưởng may An Phát", ["Trắng", "Xanh navy"], 3.0, 40),
	("ASM02", "Áo sơ mi linen ngắn tay", "Áo sơ mi", 359000, 160000, "Xưởng may An Phát", ["Be", "Trắng"], 2.5, 40),
	("AKH01", "Áo khoác bomber", "Áo khoác", 699000, 330000, "Dệt kim Hòa Bình", ["Đen", "Xanh navy"], 2.5, 10),
	("AKH02", "Áo khoác phao lông vũ", "Áo khoác", 1190000, 590000, "Dệt kim Hòa Bình", ["Đen", "Đỏ"], 2.0, 6),
	("AKH03", "Áo khoác gió chống nước", "Áo khoác", 549000, 250000, "Dệt kim Hòa Bình", ["Xám", "Xanh navy"], 2.2, 14),
	("ALN01", "Áo len cổ tròn", "Áo len", 459000, 210000, "Dệt kim Hòa Bình", ["Be", "Xám"], 2.5, 8),
	("ALN02", "Áo len cổ lọ", "Áo len", 499000, 230000, "Dệt kim Hòa Bình", ["Đen", "Đỏ"], 2.0, 9),
	("QJN01", "Quần jeans slim fit", "Quần dài", 549000, 260000, "Denim Sài Gòn", ["Xanh navy", "Đen"], 3.2, 35),
	("QKK01", "Quần kaki ống đứng", "Quần dài", 459000, 210000, "Denim Sài Gòn", ["Be", "Xám"], 2.6, 30),
	("QSH01", "Quần short kaki", "Quần short", 289000, 125000, "Denim Sài Gòn", ["Be", "Xanh navy"], 3.0, 65),
	("QSH02", "Quần short thể thao", "Quần short", 229000, 95000, "Xưởng may An Phát", ["Đen", "Xám"], 3.2, 60),
	("VAY01", "Váy đầm suông công sở", "Váy đầm", 599000, 270000, "Denim Sài Gòn", ["Đen", "Be"], 2.2, 28),
	("VAY02", "Váy hoa nhí dáng xòe", "Váy đầm", 529000, 240000, "Denim Sài Gòn", ["Đỏ", "Trắng"], 2.4, 30),
]
SIZES = ["S", "M", "L", "XL"]
SIZE_SHARE = {"S": 0.7, "M": 1.3, "L": 1.2, "XL": 0.8}

# hệ số mùa vụ theo tháng (1..12) cho từng dòng sản phẩm
SEASON = {
	"Áo khoác": [2.2, 1.5, 0.7, 0.3, 0.15, 0.1, 0.1, 0.15, 0.4, 1.0, 2.0, 2.8],
	"Áo len": [2.0, 1.4, 0.6, 0.25, 0.1, 0.1, 0.1, 0.15, 0.4, 1.1, 2.1, 2.6],
	"Áo thun": [0.6, 0.7, 1.0, 1.3, 1.7, 1.9, 1.8, 1.5, 1.1, 0.8, 0.6, 0.5],
	"Quần short": [0.4, 0.5, 0.9, 1.4, 1.9, 2.1, 2.0, 1.6, 1.0, 0.6, 0.4, 0.35],
	"Váy đầm": [1.1, 1.0, 1.5, 1.3, 1.4, 1.4, 1.2, 1.0, 0.9, 0.9, 0.9, 1.2],
	"Áo sơ mi": [1.2, 0.9, 0.9, 1.0, 1.0, 1.0, 1.0, 1.5, 1.4, 1.0, 1.0, 1.1],
	"Quần dài": [1.3, 0.9, 0.9, 0.9, 0.8, 0.8, 0.8, 1.3, 1.3, 1.1, 1.2, 1.3],
}


def log(msg):
	print(f"[demo] {msg}", flush=True)


def seed():
	frappe.flags.mute_emails = True
	random.seed(20261114)
	make_users()
	stores = make_stores()
	make_suppliers()
	make_item_groups()
	skus = make_items()
	frappe.db.commit()
	make_stock(skus, stores)
	frappe.db.commit()
	publish_website_items(skus)
	make_customers()
	frappe.db.commit()
	make_promotions()
	frappe.db.commit()
	make_history(skus)
	frappe.db.commit()
	make_sample_orders(skus, stores)
	frappe.db.commit()
	make_first_plan()
	frappe.clear_cache()
	log("Hoàn tất dữ liệu demo.")


# ----------------------------------------------------------------------------
def make_user(email, full_name, roles, website_only=False):
	user_name = frappe.db.get_value("User", {"email": email}, "name")
	user_type = "Website User" if website_only else "System User"
	if user_name:
		user = frappe.get_doc("User", user_name)
	else:
		first, _, last = full_name.partition(" ")
		user = frappe.get_doc(
			{
				"doctype": "User", "email": email, "first_name": first, "last_name": last, "language": "vi",
				"send_welcome_email": 0, "enabled": 1, "new_password": PASSWORD, "user_type": user_type,
			}
		)
		user.flags.no_welcome_mail = True
		user.insert(ignore_permissions=True)
	_set_user_roles(user, roles, user_type)
	return email


def _set_user_roles(user, roles, user_type=None):
	roles = list(dict.fromkeys(roles))
	missing_roles = [role for role in roles if not frappe.db.exists("Role", role)]
	if missing_roles:
		frappe.throw("Không tìm thấy Role cần gán: " + ", ".join(missing_roles))

	user.role_profile_name = None
	if user_type:
		user.user_type = user_type
	user.set("roles", [{"role": role} for role in roles])
	user.save(ignore_permissions=True)


def make_users():
	for email, full_name, roles, website_only in DEMO_USER_SPECS:
		make_user(email, full_name, roles, website_only=website_only)
	log("Đã tạo tài khoản demo.")


def _restrict_custom_user_permissions():
	changed_roles = set()
	permissions = frappe.get_all(
		"Custom DocPerm",
		filters={"parent": "User"},
		fields=["name", "role", "read", "write"],
	)
	for permission in permissions:
		if permission.role == "System Manager" or not (permission.read or permission.write):
			continue
		frappe.db.set_value(
			"Custom DocPerm",
			permission.name,
			{"read": 0, "write": 0},
			update_modified=False,
		)
		changed_roles.add(permission.role)
	return sorted(changed_roles)


def sync_demo_roles():
	"""Replace demo-user roles with their canonical assignments and restrict User DocPerm."""
	from omni_retail.setup.install import ensure_permissions, ensure_roles, ensure_role_profiles

	admin_name = frappe.db.get_value("User", {"email": "admin@clothshop.local"}, "name")
	if not admin_name:
		frappe.throw("Không tìm thấy user admin@clothshop.local; không thể đồng bộ quyền demo.")

	ensure_roles()
	ensure_role_profiles()
	ensure_permissions()
	_set_user_roles(frappe.get_doc("User", admin_name), ["System Manager"], "System User")
	make_users()
	roles_removed_from_user_permissions = _restrict_custom_user_permissions()
	frappe.db.commit()
	frappe.clear_cache()
	result = {
		email: roles
		for email, _, roles, _ in DEMO_USER_SPECS
	}
	result["admin@clothshop.local"] = ["System Manager"]
	log(f"Đã đồng bộ Role demo và DocPerm User: {result}")
	if roles_removed_from_user_permissions:
		log(
			"Đã gỡ quyền read/write trên DocType User khỏi Custom DocPerm của Role: "
			+ ", ".join(roles_removed_from_user_permissions)
		)
	return {
		"users": result,
		"custom_user_docperm_roles_restricted": roles_removed_from_user_permissions,
	}


def make_stores():
	out = []
	for i, (name, address, phone) in enumerate(STORES):
		if not frappe.db.exists("Retail Store", name):
			frappe.get_doc(
				{
					"doctype": "Retail Store", "store_name": name, "address": address, "phone": phone,
					"manager": "quanly@clothshop.local" if i == 0 else None, "allow_pickup": 1, "is_active": 1,
				}
			).insert(ignore_permissions=True)
		store = frappe.get_doc("Retail Store", name)
		if i == 0 and store.pos_profile:
			prof = frappe.get_doc("POS Profile", store.pos_profile)
			users = [u.user for u in prof.applicable_for_users]
			for u in ("quanly@clothshop.local", "banhang@clothshop.local"):
				if u not in users:
					prof.append("applicable_for_users", {"user": u, "default": 1})
			prof.save(ignore_permissions=True)
		out.append(store)
	log(f"Đã tạo {len(out)} điểm bán lẻ.")
	return out


def make_suppliers():
	group = frappe.db.get_value("Supplier Group", {"is_group": 0, "name": "Local"}, "name") or frappe.db.get_value(
		"Supplier Group", {"is_group": 0}, "name"
	)
	for name, (email, _lead) in SUPPLIERS.items():
		if frappe.db.exists("Supplier", name):
			continue
		frappe.get_doc(
			{
				"doctype": "Supplier", "supplier_name": name, "supplier_group": group, "supplier_type": "Company",
				"country": "Vietnam", "omni_order_email": email,
			}
		).insert(ignore_permissions=True)


def make_item_groups():
	root = frappe.db.get_value("Item Group", {"is_group": 1, "parent_item_group": ["in", ["", None]]}, "name")
	if not frappe.db.exists("Item Group", "Thời trang"):
		frappe.get_doc(
			{"doctype": "Item Group", "item_group_name": "Thời trang", "parent_item_group": root, "is_group": 1}
		).insert(ignore_permissions=True)
	for g in GROUPS:
		if not frappe.db.exists("Item Group", g):
			frappe.get_doc(
				{"doctype": "Item Group", "item_group_name": g, "parent_item_group": "Thời trang", "is_group": 0}
			).insert(ignore_permissions=True)


def _price(item_code, price_list, rate):
	if not frappe.db.exists("Item Price", {"item_code": item_code, "price_list": price_list}):
		frappe.get_doc(
			{"doctype": "Item Price", "item_code": item_code, "price_list": price_list, "price_list_rate": rate}
		).insert(ignore_permissions=True)


def make_items():
	"""Trả về list dict SKU: code, template, group, sell, cost, supplier, size, color, base, central_qty."""
	from erpnext.controllers.item_variant import create_variant

	central = frappe.db.get_single_value("Omni Retail Settings", "central_warehouse")
	c = masters.company()
	selling = masters.selling_price_list()
	buying = frappe.db.get_value("Price List", {"buying": 1, "enabled": 1}, "name")
	skus = []
	for code, name, group, sell, cost, supplier, colors, base, central_qty in PRODUCTS:
		lead = SUPPLIERS[supplier][1]
		common = {
			"item_group": group, "stock_uom": "Nos", "is_stock_item": 1, "is_purchase_item": 1, "is_sales_item": 1,
			"has_batch_no": 1, "create_new_batch": 1, "batch_number_series": "LO-.YY.MM.-.#####",
			"lead_time_days": lead, "min_order_qty": 10, "valuation_rate": cost, "standard_rate": sell,
		}
		if not frappe.db.exists("Item", code):
			frappe.get_doc(
				{
					"doctype": "Item", "item_code": code, "item_name": name, "has_variants": 1,
					"variant_based_on": "Item Attribute", "description": name,
					"attributes": [{"attribute": "Kích cỡ"}, {"attribute": "Màu"}],
					"item_defaults": [{"company": c, "default_warehouse": central, "default_supplier": supplier}],
					**{k: v for k, v in common.items() if k != "standard_rate"},
				}
			).insert(ignore_permissions=True)
		for color in colors:
			for size in SIZES:
				existing = frappe.db.sql(
					"""select i.name from `tabItem` i
					join `tabItem Variant Attribute` a on a.parent = i.name and a.attribute = 'Kích cỡ' and a.attribute_value = %s
					join `tabItem Variant Attribute` b on b.parent = i.name and b.attribute = 'Màu' and b.attribute_value = %s
					where i.variant_of = %s""",
					(size, color, code),
				)
				if existing:
					vcode = existing[0][0]
				else:
					variant = create_variant(code, {"Kích cỡ": size, "Màu": color})
					variant.update(common)
					variant.item_name = f"{name} - {color} - {size}"
					variant.description = variant.item_name
					variant.set("item_defaults", [{"company": c, "default_warehouse": central, "default_supplier": supplier}])
					variant.insert(ignore_permissions=True)
					vcode = variant.name
				_price(vcode, selling, sell)
				_price(vcode, buying, cost)
				skus.append(
					dict(code=vcode, template=code, group=group, sell=sell, cost=cost, supplier=supplier,
						size=size, color=color, base=base, central_qty=central_qty, name=f"{name} - {color} - {size}")
				)
	log(f"Đã tạo {len(PRODUCTS)} sản phẩm mẫu, {len(skus)} biến thể (SKU).")
	return skus


def make_stock(skus, stores):
	"""Nhập kho theo lô từ từng NCC (2 đợt để thấy FIFO), rồi chuyển một phần ra các điểm bán."""
	central = frappe.db.get_single_value("Omni Retail Settings", "central_warehouse")
	if frappe.db.exists("Purchase Receipt", {"remarks": ["like", "DEMO-STOCK%"], "docstatus": 1}):
		log("Tồn kho demo đã có, bỏ qua.")
		return
	c = masters.company()
	for supplier in SUPPLIERS:
		lines = [s for s in skus if s["supplier"] == supplier]
		# đợt 1 (cũ): 40% số lượng, đợt 2 (mới): 60% + phần chuyển cho cửa hàng
		for tag, days_ago, share in (("DEMO-STOCK-1", 45, 0.4), ("DEMO-STOCK-2", 12, 0.6)):
			per_store = 6
			pr = frappe.get_doc(
				{
					"doctype": "Purchase Receipt", "supplier": supplier, "company": c, "set_posting_time": 1,
					"posting_date": add_days(nowdate(), -days_ago), "set_warehouse": central, "remarks": tag,
					"items": [
						{
							"item_code": s["code"],
							"qty": math.ceil(s["central_qty"] * share) + (per_store * len(stores) if tag.endswith("2") else 0),
							"rate": s["cost"], "warehouse": central,
						}
						for s in lines
					],
				}
			)
			pr.insert(ignore_permissions=True)
			pr.submit()
		frappe.db.commit()
		log(f"Đã nhập kho 2 lô từ {supplier}.")

	for store in stores:
		se = frappe.get_doc(
			{
				"doctype": "Stock Entry", "stock_entry_type": "Material Transfer", "company": c,
				"from_warehouse": central, "to_warehouse": store.warehouse, "remarks": "DEMO-STOCK chuyển hàng ra điểm bán",
				"items": [
					{"item_code": s["code"], "qty": 6, "s_warehouse": central, "t_warehouse": store.warehouse}
					for s in skus
				],
			}
		)
		se.insert(ignore_permissions=True)
		se.submit()
		frappe.db.commit()
		log(f"Đã chuyển hàng ra {store.name}.")


def publish_website_items(skus):
	from webshop.webshop.doctype.website_item.website_item import make_website_item

	central = frappe.db.get_single_value("Omni Retail Settings", "central_warehouse")
	codes = [p[0] for p in PRODUCTS] + [s["code"] for s in skus]
	n = 0
	for code in codes:
		if frappe.db.exists("Website Item", {"item_code": code}):
			continue
		make_website_item(frappe.get_doc("Item", code), save=True)
		n += 1
	frappe.db.sql("update `tabWebsite Item` set website_warehouse = %s where ifnull(website_warehouse, '') = ''", central)
	log(f"Đã đưa {n} sản phẩm lên Webshop.")


_PRODUCT_IMAGE_SPECS = {
	"ao-thun": (
		"AO THUN",
		"#d8a878",
		"M137 102 L160 92 Q180 115 200 92 L223 102 L277 143 L248 193 L221 178 L220 327 L140 327 L139 178 L112 193 L83 143 Z",
		"",
	),
	"ao-so-mi": (
		"AO SO MI",
		"#8ea9ba",
		"M137 102 L160 92 L180 118 L200 92 L223 102 L277 143 L248 193 L221 178 L220 327 L140 327 L139 178 L112 193 L83 143 Z",
		'<path d="M160 92 L180 132 L200 92 M180 132 V310" fill="none" stroke="#f7f2e9" stroke-width="8"/>'
		'<circle cx="180" cy="170" r="3" fill="#243746"/><circle cx="180" cy="204" r="3" fill="#243746"/>',
	),
	"ao-khoac": (
		"AO KHOAC",
		"#71877f",
		"M137 102 L160 92 L180 118 L200 92 L223 102 L277 143 L248 193 L221 178 L220 327 L140 327 L139 178 L112 193 L83 143 Z",
		'<path d="M180 118 V327 M150 235 H168 M192 235 H210" fill="none" stroke="#f7f2e9" stroke-width="7"/>',
	),
	"ao-len": (
		"AO LEN",
		"#a77e83",
		"M137 102 L160 92 Q180 115 200 92 L223 102 L277 143 L248 193 L221 178 L220 327 L140 327 L139 178 L112 193 L83 143 Z",
		'<path d="M154 100 Q180 130 206 100 M141 300 H219" fill="none" stroke="#f7f2e9" stroke-width="8"/>',
	),
	"quan-jean": (
		"QUAN JEAN",
		"#607d9a",
		"M124 108 H236 L226 202 L218 333 H182 L178 224 L171 333 H135 L134 202 Z",
		'<path d="M124 139 H236 M180 139 V218 M146 154 V188 M214 154 V188" fill="none" stroke="#dce4e8" stroke-width="6"/>',
	),
	"quan-dai": (
		"QUAN DAI",
		"#b59a72",
		"M124 108 H236 L226 202 L218 333 H182 L178 224 L171 333 H135 L134 202 Z",
		'<path d="M124 139 H236 M180 139 V218 M146 154 V188 M214 154 V188" fill="none" stroke="#f7f2e9" stroke-width="6"/>',
	),
	"quan-short": (
		"QUAN SHORT",
		"#b98b64",
		"M125 108 H235 L224 250 H184 L178 212 L171 250 H132 Z",
		'<path d="M125 140 H235 M180 140 V211" fill="none" stroke="#f7f2e9" stroke-width="6"/>',
	),
	"vay-dam": (
		"VAY DAM",
		"#bd8290",
		"M152 103 H208 L225 162 L273 324 H87 L135 162 Z",
		'<path d="M152 103 Q180 138 208 103 M135 162 H225" fill="none" stroke="#f7f2e9" stroke-width="7"/>',
	),
}


def _product_image_category(item):
	text = f"{item.item_name or ''} {item.item_group or ''}".casefold()
	if "váy" in text or "đầm" in text:
		return "vay-dam"
	if "jean" in text:
		return "quan-jean"
	if "short" in text:
		return "quan-short"
	if "sơ mi" in text:
		return "ao-so-mi"
	if "khoác" in text:
		return "ao-khoac"
	if "len" in text:
		return "ao-len"
	if "thun" in text or "polo" in text:
		return "ao-thun"
	if "quần dài" in text:
		return "quan-dai"
	return None


def _product_placeholder_svg(label, color, garment_path, details):
	return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 360 460" role="img">
<rect width="360" height="460" rx="24" fill="#f3f0e9"/>
<circle cx="180" cy="204" r="142" fill="#e7e8e2"/>
<path d="{garment_path}" fill="{color}" stroke="#34464c" stroke-width="6" stroke-linejoin="round"/>
{details}
<text x="180" y="390" fill="#243746" font-family="Arial, sans-serif" font-size="18" font-weight="700" letter-spacing="2" text-anchor="middle">CLOTHSHOP</text>
<text x="180" y="421" fill="#65737a" font-family="Arial, sans-serif" font-size="14" font-weight="600" letter-spacing="1" text-anchor="middle">{label}</text>
</svg>
"""


def _ensure_product_placeholder_files():
	files_dir = Path(frappe.get_site_path("public", "files"))
	files_dir.mkdir(parents=True, exist_ok=True)
	images = {}
	created = 0
	for category, (label, color, garment_path, details) in _PRODUCT_IMAGE_SPECS.items():
		filename = f"omni-demo-product-{category}.svg"
		image_path = files_dir / filename
		content = (
			image_path.read_bytes()
			if image_path.is_file() and image_path.stat().st_size <= 32768
			else b""
		)
		try:
			root = ElementTree.fromstring(content)
		except ElementTree.ParseError:
			root = None
		if root is None or root.tag != "{http://www.w3.org/2000/svg}svg":
			image_path.write_text(
				_product_placeholder_svg(label, color, garment_path, details),
				encoding="utf-8",
			)
			created += 1
		images[category] = f"/files/{filename}"
	return images, created


def update_demo_product_images():
	"""Ensure category-specific images are set for all demo Items and Website Items."""
	previous_user = frappe.session.user
	frappe.set_user("Administrator")
	try:
		template_codes = [product[0] for product in PRODUCTS]
		templates = frappe.get_all(
			"Item",
			filters={"name": ["in", template_codes]},
			fields=["name", "item_name", "item_group", "variant_of"],
			limit_page_length=1000,
		)
		missing_templates = sorted(set(template_codes) - {item.name for item in templates})
		if missing_templates:
			frappe.throw("Thiếu sản phẩm mẫu: " + ", ".join(missing_templates))

		variants = frappe.get_all(
			"Item",
			filters={"variant_of": ["in", template_codes]},
			fields=["name", "item_name", "item_group", "variant_of"],
			order_by="name",
			limit_page_length=2000,
		)
		expected_item_count = len(template_codes) + sum(
			len(product[6]) for product in PRODUCTS
		) * len(SIZES)
		items = templates + variants
		if len(items) != expected_item_count:
			frappe.throw(
				f"Cần {expected_item_count} Item demo (mẫu và biến thể), hiện có {len(items)}; "
				"hãy chạy seed sản phẩm trước."
			)

		images, assets_created = _ensure_product_placeholder_files()
		from webshop.webshop.doctype.website_item.website_item import make_website_item

		website_items_created = 0
		for item in items:
			category = _product_image_category(item)
			if not category:
				frappe.throw(f"Không xác định được loại ảnh cho sản phẩm {item.name}.")
			image_url = images[category]
			frappe.db.set_value("Item", item.name, "image", image_url, update_modified=False)

			website_item = frappe.db.get_value("Website Item", {"item_code": item.name}, "name")
			if not website_item:
				make_website_item(frappe.get_doc("Item", item.name), save=True)
				website_item = frappe.db.get_value("Website Item", {"item_code": item.name}, "name")
				website_items_created += 1
			if not website_item:
				frappe.throw(f"Không tạo được Website Item cho sản phẩm {item.name}.")
			frappe.db.set_value(
				"Website Item", website_item, "website_image", image_url, update_modified=False
			)

		frappe.db.commit()
		frappe.clear_cache()
		result = {
			"items_updated": len(items),
			"website_items_updated": len(items),
			"website_items_created": website_items_created,
			"placeholder_files_created": assets_created,
		}
		log(f"Đã cập nhật ảnh sản phẩm demo: {result}")
		return result
	finally:
		frappe.set_user(previous_user)


def make_customers():
	group = frappe.db.get_value("Customer Group", {"name": "Individual"}, "name") or frappe.db.get_value(
		"Customer Group", {"is_group": 0}, "name"
	)
	territory = frappe.db.get_value("Territory", {"name": "Vietnam"}, "name") or frappe.db.get_value(
		"Territory", {"is_group": 0}, "name"
	)
	masters.walk_in_customer()
	for name in ("Khách online",):
		if not frappe.db.exists("Customer", name):
			frappe.get_doc(
				{"doctype": "Customer", "customer_name": name, "customer_type": "Individual",
					"customer_group": group, "territory": territory}
			).insert(ignore_permissions=True)

	email, cname = "khach@clothshop.local", "Nguyễn Văn An"
	if not frappe.db.exists("Customer", cname):
		frappe.get_doc(
			{"doctype": "Customer", "customer_name": cname, "customer_type": "Individual", "customer_group": group,
				"territory": territory, "loyalty_program": "Thành viên ClothShop"}
		).insert(ignore_permissions=True)
	# Frappe tự tạo Contact khi tạo User -> chỉ cần gắn Contact đó với Customer
	contact_name = frappe.db.get_value("Contact", {"user": email}, "name") or frappe.db.get_value(
		"Contact", {"email_id": email}, "name"
	)
	if contact_name:
		contact = frappe.get_doc("Contact", contact_name)
	else:
		contact = frappe.get_doc(
			{"doctype": "Contact", "first_name": "Nguyễn Văn", "last_name": "An", "user": email,
				"email_ids": [{"email_id": email, "is_primary": 1}]}
		)
	contact.user = email
	if not any(l.link_doctype == "Customer" and l.link_name == cname for l in contact.links):
		contact.append("links", {"link_doctype": "Customer", "link_name": cname})
	if not contact.phone_nos:
		contact.append("phone_nos", {"phone": "0901234567", "is_primary_mobile_no": 1, "is_primary_phone": 1})
	contact.save(ignore_permissions=True)
	if not frappe.db.exists("Dynamic Link", {"parenttype": "Address", "link_doctype": "Customer", "link_name": cname}):
		frappe.get_doc(
			{
				"doctype": "Address", "address_title": cname, "address_type": "Shipping",
				"address_line1": "25 Nguyễn Thị Minh Khai", "city": "Quận 3, TP. Hồ Chí Minh", "country": "Vietnam",
				"phone": "0901234567", "email_id": email, "is_primary_address": 1, "is_shipping_address": 1,
				"links": [{"link_doctype": "Customer", "link_name": cname}],
			}
		).insert(ignore_permissions=True)


def make_promotions():
	c = masters.company()
	today = getdate()

	def attempt(label, fn):
		try:
			fn()
			frappe.db.commit()
			log(f"Khuyến mãi: {label}")
		except Exception as e:
			frappe.db.rollback()
			log(f"KHÔNG tạo được khuyến mãi «{label}»: {e}")

	def winter_sale():
		name = "Ưu đãi mùa đông - Áo khoác giảm 10%"
		if frappe.db.exists("Promotional Scheme", name):
			return
		frappe.get_doc(
			{
				"doctype": "Promotional Scheme", "__newname": name, "apply_on": "Item Group",
				"item_groups": [{"item_group": "Áo khoác"}], "selling": 1, "applicable_for": "",
				"valid_from": add_days(today, -7), "valid_upto": add_days(today, 30), "company": c,
				"price_discount_slabs": [
					{"rule_description": "Giảm 10% áo khoác", "min_qty": 1, "rate_or_discount": "Discount Percentage",
						"discount_percentage": 10}
				],
			}
		).insert(ignore_permissions=True)

	def buy2get1():
		name = "Áo thun - Mua 2 tặng 1"
		if frappe.db.exists("Promotional Scheme", name):
			return
		frappe.get_doc(
			{
				"doctype": "Promotional Scheme", "__newname": name, "apply_on": "Item Group",
				"item_groups": [{"item_group": "Áo thun"}], "selling": 1,
				"valid_from": add_days(today, -7), "valid_upto": add_days(today, 60), "company": c,
				"product_discount_slabs": [
					{"rule_description": "Mua 2 áo thun tặng 1 cùng loại", "min_qty": 2, "same_item": 1, "free_qty": 1}
				],
			}
		).insert(ignore_permissions=True)

	def coupon():
		title = "Coupon CHAOMUNG giảm 50.000đ"
		pr = frappe.db.get_value("Pricing Rule", {"title": title}, "name")
		if not pr:
			pr = (
				frappe.get_doc(
					{
						"doctype": "Pricing Rule", "title": title, "apply_on": "Transaction", "selling": 1,
						"price_or_product_discount": "Price", "coupon_code_based": 1, "min_amt": 500000,
						"rate_or_discount": "Discount Amount", "discount_amount": 50000, "apply_discount_on": "Grand Total",
						"valid_from": add_days(today, -7), "valid_upto": add_days(today, 90), "company": c,
						"currency": frappe.get_cached_value("Company", c, "default_currency"),
					}
				)
				.insert(ignore_permissions=True)
				.name
			)
		if not frappe.db.exists("Coupon Code", {"coupon_code": "CHAOMUNG"}):
			frappe.get_doc(
				{
					"doctype": "Coupon Code", "coupon_name": "Chào mừng khách mới", "coupon_type": "Promotional",
					"coupon_code": "CHAOMUNG", "pricing_rule": pr, "maximum_use": 1000,
					"valid_from": add_days(today, -7), "valid_upto": add_days(today, 90),
				}
			).insert(ignore_permissions=True)

	attempt("Ưu đãi mùa đông áo khoác -10%", winter_sale)
	attempt("Áo thun mua 2 tặng 1", buy2get1)
	attempt("Coupon CHAOMUNG -50.000đ cho đơn từ 500.000đ", coupon)


def _demand_multiplier(group, day):
	"""Mùa vụ theo tháng (nội suy) × sự kiện × xu hướng tăng trưởng."""
	season = SEASON[group]
	m = day.month - 1
	frac = (day.day - 1) / 30.0
	mult = season[m] * (1 - frac) + season[(m + 1) % 12] * frac
	md = (day.month, day.day)
	if (11, 8) <= md <= (11, 14):
		mult *= 1.5  # 11.11
	if (11, 23) <= md <= (11, 30):
		mult *= 1.6  # Black Friday
	if (12, 18) <= md <= (12, 31):
		mult *= 1.25  # Noel
	if (1, 5) <= md <= (2, 5):
		mult *= 1.4  # trước Tết
	return mult


def make_history(skus):
	"""Mỗi tuần một hóa đơn bán hàng tổng hợp (không trừ kho) để làm dữ liệu lịch sử cho AI."""
	if frappe.db.exists("Sales Invoice", {"remarks": ["like", f"{HISTORY_TAG}%"], "docstatus": 1}):
		log("Lịch sử bán hàng demo đã có, bỏ qua.")
		return
	c = masters.company()
	comp = frappe.get_cached_doc("Company", c)
	today = getdate()
	customer = masters.walk_in_customer()
	selling = masters.selling_price_list()
	log(f"Đang tạo {HISTORY_WEEKS} tuần lịch sử bán hàng (mất vài phút)...")
	for w in range(HISTORY_WEEKS, 0, -1):
		day = add_days(today, -7 * w + 3)  # giữa tuần
		growth = 1.0 + 0.18 * (HISTORY_WEEKS - w) / 52.0
		items = []
		for s in skus:
			mean = s["base"] * SIZE_SHARE[s["size"]] * _demand_multiplier(s["group"], getdate(day)) * growth
			qty = int(round(max(0.0, random.gauss(mean, 0.35 * mean + 0.4))))
			if qty <= 0:
				continue
			items.append(
				{"item_code": s["code"], "qty": qty, "rate": s["sell"], "price_list_rate": s["sell"],
					"income_account": comp.default_income_account, "cost_center": comp.cost_center}
			)
		if not items:
			continue
		si = frappe.get_doc(
			{
				"doctype": "Sales Invoice", "customer": customer, "company": c, "set_posting_time": 1,
				"posting_date": day, "due_date": day, "update_stock": 0, "ignore_pricing_rule": 1,
				"selling_price_list": selling, "remarks": f"{HISTORY_TAG} tuần {day}", "items": items,
			}
		)
		si.flags.ignore_permissions = True
		si.insert()
		si.submit()
		if w % 6 == 0:
			frappe.db.commit()
			log(f"  ... còn {w} tuần")
	frappe.db.commit()
	# coi như đã thu tiền: ghi nhận một bút toán thu gộp cho gọn sổ công nợ
	try:
		from erpnext.accounts.doctype.payment_entry.payment_entry import get_payment_entry

		names = frappe.get_all(
			"Sales Invoice", filters={"remarks": ["like", f"{HISTORY_TAG}%"], "docstatus": 1, "outstanding_amount": [">", 0]},
			pluck="name", order_by="posting_date",
		)
		for name in names:
			pe = get_payment_entry("Sales Invoice", name)
			pe.posting_date = frappe.db.get_value("Sales Invoice", name, "posting_date")
			pe.reference_no = name
			pe.reference_date = pe.posting_date
			pe.insert(ignore_permissions=True)
			pe.submit()
		frappe.db.commit()
	except Exception as e:
		frappe.db.rollback()
		log(f"Không ghi nhận được thanh toán cho hóa đơn lịch sử: {e}")
	log("Đã tạo xong lịch sử bán hàng.")


def make_sample_orders(skus, stores):
	"""Vài đơn online ở các trạng thái khác nhau để demo ngay."""
	from omni_retail.orders import service

	if frappe.db.exists("Sales Order", {"omni_is_online": 1}):
		return
	c = masters.company()
	customer = "Nguyễn Văn An"
	address = frappe.db.get_value(
		"Dynamic Link", {"parenttype": "Address", "link_doctype": "Customer", "link_name": customer}, "parent"
	)
	by_group = {}
	for s in skus:
		if s["size"] == "M":
			by_group.setdefault(s["group"], s)

	def order(lines, method, pay, store=None):
		so = frappe.get_doc(
			{
				"doctype": "Sales Order", "customer": customer, "company": c, "order_type": "Shopping Cart",
				"transaction_date": nowdate(), "delivery_date": add_days(nowdate(), 3),
				"customer_address": address, "shipping_address_name": address,
				"omni_is_online": 1, "omni_delivery_method": method, "omni_payment_method": pay,
				"omni_pickup_store": store,
				"items": [{"item_code": by_group[g]["code"], "qty": q, "delivery_date": add_days(nowdate(), 3)} for g, q in lines],
			}
		)
		so.insert(ignore_permissions=True)
		so.submit()
		return so.name

	try:
		order([("Áo thun", 2), ("Quần short", 1)], DELIVERY_HOME, PAY_COD)  # chờ xác nhận
		n2 = order([("Áo sơ mi", 1), ("Quần dài", 1)], DELIVERY_HOME, PAY_TRANSFER)
		service.transition(n2, PROCESSING, "Đã gọi xác nhận với khách")
		n3 = order([("Váy đầm", 1)], DELIVERY_HOME, PAY_COD)
		service.transition(n3, PROCESSING)
		service.transition(n3, READY_SHIP, "Đã đóng gói")
		n4 = order([("Áo thun", 1), ("Quần dài", 1)], DELIVERY_PICKUP, PAY_COD, stores[0].name)
		service.transition(n4, PROCESSING)
		service.transition(n4, READY_PICKUP, "Hàng đã để tại quầy")
		frappe.db.commit()
		log("Đã tạo 4 đơn online mẫu.")
	except Exception as e:
		frappe.db.rollback()
		log(f"Không tạo được đơn online mẫu: {e}")


def make_first_plan():
	"""Chạy dự báo một lần để có sẵn Kế hoạch mua hàng chờ duyệt (dùng AI nếu đã cấu hình API key)."""
	if frappe.db.count("Purchase Plan"):
		return
	try:
		from omni_retail.forecasting import planner

		name = planner.run(triggered_by="Dữ liệu demo")
		log(f"Đã lập kế hoạch mua hàng đầu tiên: {name}")
	except Exception as e:
		log(f"Không lập được kế hoạch mua hàng: {e}")


def _plain_vietnamese(value):
	value = (value or "").replace("đ", "d").replace("Đ", "D")
	return "".join(
		char
		for char in unicodedata.normalize("NFKD", value).casefold()
		if not unicodedata.combining(char)
	)


def _demo_item_names_and_images():
	product_names = {product[0]: product[1] for product in PRODUCTS}
	template_codes = list(product_names)
	templates = frappe.get_all(
		"Item",
		filters={"name": ["in", template_codes]},
		fields=["name", "item_name", "item_group", "variant_of", "image"],
		limit_page_length=1000,
	)
	variants = frappe.get_all(
		"Item",
		filters={"variant_of": ["in", template_codes]},
		fields=["name", "item_name", "item_group", "variant_of", "image"],
		order_by="name",
		limit_page_length=2000,
	)
	items = templates + variants
	if not any(item.name == "AKH01-L-NVY" for item in items):
		frappe.throw("Không tìm thấy Item AKH01-L-NVY.")

	attributes_by_item = {}
	for row in frappe.get_all(
		"Item Variant Attribute",
		filters={"parent": ["in", [item.name for item in variants]]},
		fields=["parent", "attribute", "attribute_value"],
		limit_page_length=5000,
	):
		attributes_by_item.setdefault(row.parent, {})[row.attribute] = row.attribute_value

	def expected_item_name(item):
		template = item.variant_of or item.name
		base_name = product_names.get(template)
		if not base_name or not item.variant_of:
			return base_name
		attributes = attributes_by_item.get(item.name, {})
		size = attributes.get("Kích cỡ")
		color = attributes.get("Màu")
		if not size or not color:
			return None
		return f"{base_name} - {color} - {size}"

	missing_images = []
	for item in items:
		if item.image:
			continue
		category = _product_image_category(item)
		if not category:
			frappe.throw(f"Không xác định được loại ảnh cho sản phẩm {item.name}.")
		missing_images.append((item, category))
	images = _ensure_product_placeholder_files()[0] if missing_images else {}

	renamed = []
	item_images_added = []
	website_images_added = []
	for item in items:
		changes = {}
		expected = expected_item_name(item)
		if (
			expected
			and item.item_name != expected
			and _plain_vietnamese(item.item_name) == _plain_vietnamese(expected)
		):
			changes["item_name"] = expected
			description = frappe.db.get_value("Item", item.name, "description")
			if description and _plain_vietnamese(description) == _plain_vietnamese(item.item_name):
				changes["description"] = expected

		image_url = item.image
		if not image_url:
			category = _product_image_category(item)
			image_url = images[category]
			changes["image"] = image_url
			item_images_added.append(item.name)
		if changes:
			frappe.db.set_value("Item", item.name, changes, update_modified=False)
			if "item_name" in changes:
				renamed.append(item.name)

		website_item = frappe.db.get_value("Website Item", {"item_code": item.name}, "name")
		if not website_item:
			from webshop.webshop.doctype.website_item.website_item import make_website_item

			make_website_item(frappe.get_doc("Item", item.name), save=True)
			website_item = frappe.db.get_value("Website Item", {"item_code": item.name}, "name")
		if not website_item:
			frappe.throw(f"Không tạo được Website Item cho {item.name}.")
		if not frappe.db.get_value("Website Item", website_item, "website_image") and image_url:
			frappe.db.set_value(
				"Website Item", website_item, "website_image", image_url, update_modified=False
			)
			website_images_added.append(item.name)

	return {
		"renamed": renamed,
		"item_images_added": item_images_added,
		"website_images_added": website_images_added,
	}


def _demo_stock_rows(item_code):
	return frappe.get_all(
		"Bin",
		filters={"item_code": item_code},
		fields=["warehouse", "actual_qty", "reserved_qty"],
		order_by="warehouse",
		limit_page_length=1000,
	)


def _ensure_demo_pos_opening_entry(user, store):
	open_entries = frappe.get_all(
		"POS Opening Entry",
		filters={"user": user, "docstatus": 1, "status": "Open"},
		fields=["name", "pos_profile"],
		order_by="creation asc",
		limit_page_length=10,
	)
	if len(open_entries) > 1:
		frappe.throw(f"{user} đang có nhiều ca POS mở; hãy xử lý các ca này trước.")
	if open_entries:
		opening = frappe.get_doc("POS Opening Entry", open_entries[0].name)
		if opening.pos_profile != store.pos_profile:
			frappe.throw(
				f"Ca POS đang mở {opening.name} dùng POS Profile {opening.pos_profile}, "
				f"khác với cửa hàng {store.name}."
			)
		return opening

	profile = frappe.get_doc("POS Profile", store.pos_profile)
	if not profile.payments:
		frappe.throw(f"POS Profile {profile.name} chưa cấu hình phương thức thanh toán.")
	opening = frappe.get_doc(
		{
			"doctype": "POS Opening Entry",
			"period_start_date": get_datetime(f"{nowdate()} 00:00:00"),
			"posting_date": nowdate(),
			"set_posting_date": 1,
			"company": profile.company,
			"pos_profile": profile.name,
			"user": user,
			"balance_details": [
				{"mode_of_payment": row.mode_of_payment, "opening_amount": 0}
				for row in profile.payments
			],
		}
	)
	opening.insert(ignore_permissions=True)
	opening.submit()
	return opening


def _create_or_get_demo_online_order(store, item_code, rate, today, marker, user):
	from omni_retail.orders import service

	order_name = frappe.db.get_value("Sales Order", {"po_no": marker}, "name")
	if order_name:
		order = frappe.get_doc("Sales Order", order_name)
		if order.docstatus != 1:
			frappe.throw(f"Đơn demo {order.name} đang chưa submit.")
	else:
		company = masters.company()
		selling_price_list = masters.selling_price_list()
		order = frappe.get_doc(
			{
				"doctype": "Sales Order",
				"customer": "Nguyễn Văn An",
				"company": company,
				"order_type": "Shopping Cart",
				"transaction_date": today,
				"delivery_date": today,
				"selling_price_list": selling_price_list,
				"currency": frappe.get_cached_value("Company", company, "default_currency"),
				"conversion_rate": 1,
				"ignore_pricing_rule": 1,
				"set_warehouse": store.warehouse,
				"po_no": marker,
				"omni_is_online": 1,
				"omni_status": PENDING,
				"omni_delivery_method": DELIVERY_PICKUP,
				"omni_payment_method": PAY_COD,
				"omni_pickup_store": store.name,
				"items": [
					{
						"item_code": item_code,
						"qty": 1,
						"rate": rate,
						"price_list_rate": rate,
						"warehouse": store.warehouse,
						"delivery_date": today,
					}
				],
			}
		)
		order.flags.ignore_permissions = True
		order.insert(ignore_permissions=True)
		order.submit()

	previous_user = frappe.session.user
	frappe.set_user(user)
	try:
		if order.omni_status == PENDING:
			service.transition(order.name, PROCESSING, "Đơn Webshop demo trong ngày")
		if frappe.db.get_value("Sales Order", order.name, "omni_status") == PROCESSING:
			service.transition(order.name, READY_PICKUP, "Hàng demo đã sẵn sàng tại cửa hàng")
		if frappe.db.get_value("Sales Order", order.name, "omni_status") == READY_PICKUP:
			service.transition(order.name, DONE, "Hoàn tất đơn Webshop demo")
	finally:
		frappe.set_user(previous_user)

	order.reload()
	if order.omni_status != DONE or not order.omni_sales_invoice:
		frappe.throw(f"Không hoàn tất được đơn Webshop demo {order.name}.")
	invoice = frappe.get_doc("Sales Invoice", order.omni_sales_invoice)
	if invoice.docstatus != 1 or getdate(invoice.posting_date) != getdate(today):
		frappe.throw(f"Hóa đơn {invoice.name} chưa được ghi nhận trong ngày {today}.")
	return order.name, invoice.name


def complete_demo_data_today():
	"""Ensure today's demo sales, POS close, product media, and a draft transfer plan."""
	previous_user = frappe.session.user
	previous_mute_emails = getattr(frappe.flags, "mute_emails", False)
	frappe.set_user("Administrator")
	frappe.flags.mute_emails = True
	today = nowdate()
	item_code = "AKH01-L-NVY"
	cashier = "banhang@clothshop.local"
	marker_date = today.replace("-", "")
	online_marker = f"OMNI-DEMO-TODAY-WEB-{marker_date}"
	pos_marker = f"OMNI-DEMO-TODAY-POS-{marker_date}"

	try:
		if not frappe.db.get_value("User", cashier, "enabled"):
			frappe.throw(f"Tài khoản {cashier} chưa được bật.")
		store = frappe.get_doc("Retail Store", "ClothShop Quận 1")
		pos_store = store
		open_pos_entries = frappe.get_all(
			"POS Opening Entry",
			filters={"user": cashier, "docstatus": 1, "status": "Open"},
			fields=["pos_profile"],
			order_by="creation desc",
			limit_page_length=2,
		)
		if open_pos_entries:
			store_name = frappe.db.get_value("Retail Store", {"pos_profile": open_pos_entries[0].pos_profile}, "name")
			if not store_name:
				frappe.throw(f"No Retail Store is linked to open POS Profile {open_pos_entries[0].pos_profile}.")
			pos_store = frappe.get_doc("Retail Store", store_name)
		item_result = _demo_item_names_and_images()
		stock_before = _demo_stock_rows(item_code)
		store_qty_before = next(
			(flt(row.actual_qty) for row in stock_before if row.warehouse == store.warehouse), 0
		)
		if store_qty_before < 2:
			frappe.throw(
				f"Tồn {item_code} tại {store.warehouse} cần ít nhất 2 để tạo giao dịch POS và Webshop; "
				f"hiện có {store_qty_before:g}."
			)

		central_warehouse = frappe.db.get_single_value("Omni Retail Settings", "central_warehouse")
		central_bin = next(
			(row for row in stock_before if row.warehouse == central_warehouse),
			None,
		)
		central_available = (
			flt(central_bin.actual_qty) - flt(central_bin.reserved_qty) if central_bin else 0
		)
		if central_available < 1:
			frappe.throw(
				f"Kho trung tâm {central_warehouse} không đủ tồn khả dụng để lập Transfer Plan cho {item_code}."
			)

		price_list = masters.selling_price_list()
		rate = flt(
			frappe.db.get_value(
				"Item Price", {"item_code": item_code, "price_list": price_list}, "price_list_rate"
			)
		)
		if rate <= 0:
			frappe.throw(f"Không tìm thấy giá bán hợp lệ cho {item_code} trong {price_list}.")

		pos_invoice_name = frappe.db.get_value("POS Invoice", {"po_no": pos_marker}, "name")
		if pos_invoice_name:
			pos_invoice = frappe.get_doc("POS Invoice", pos_invoice_name)
			if pos_invoice.docstatus != 1 or pos_invoice.owner != cashier:
				frappe.throw(f"Hóa đơn POS demo {pos_invoice.name} chưa submit hoặc sai thu ngân.")
		else:
			opening = _ensure_demo_pos_opening_entry(cashier, pos_store)
			from omni_retail.demo.seed import _make_pos_invoice

			frappe.set_user(cashier)
			try:
				pos_invoice_name = _make_pos_invoice(
					pos_store,
					today,
					pos_marker,
					[item_code],
					{item_code: rate},
					0,
					invoice_lines=[(item_code, 1)],
					posting_time=nowtime(),
				)
			finally:
				frappe.set_user("Administrator")
			pos_invoice = frappe.get_doc("POS Invoice", pos_invoice_name)

		closing_name = None
		for closing_row in frappe.get_all(
			"POS Closing Entry",
			filters={"pos_profile": pos_invoice.pos_profile, "docstatus": 1},
			fields=["name"],
			order_by="creation desc",
			limit_page_length=100,
		):
			closing_entry = frappe.get_doc("POS Closing Entry", closing_row.name)
			if any(row.pos_invoice == pos_invoice.name for row in closing_entry.pos_transactions):
				closing_name = closing_entry.name
				break
		if not closing_name:
			opening_entries = frappe.get_all(
				"POS Opening Entry",
				filters={
					"user": cashier,
					"pos_profile": pos_invoice.pos_profile,
					"docstatus": 1,
					"status": "Open",
				},
				fields=["name"],
				order_by="creation desc",
				limit_page_length=10,
			)
			if len(opening_entries) != 1:
				frappe.throw(
					f"Cần đúng một ca POS đang mở của {cashier} để đóng hóa đơn {pos_invoice.name}; "
					f"tìm thấy {len(opening_entries)}."
				)
			opening = frappe.get_doc("POS Opening Entry", opening_entries[0].name)
			from erpnext.accounts.doctype.pos_closing_entry.pos_closing_entry import (
				make_closing_entry_from_opening,
			)

			closing = make_closing_entry_from_opening(opening)
			if not any(row.pos_invoice == pos_invoice.name for row in closing.pos_transactions):
				frappe.throw(f"Ca POS {opening.name} không bao gồm hóa đơn {pos_invoice.name}.")
			closing.flags.ignore_permissions = True
			closing.insert(ignore_permissions=True)
			closing.submit()
			closing_name = closing.name

		transfer_pos_invoice, transfer_closing = _ensure_demo_pos_sale_and_close(
			store, cashier, "AKH02-M-DO", today
		)
		online_order, online_invoice = _create_or_get_demo_online_order(
			store, item_code, rate, today, online_marker, cashier
		)
		shipper_order, routing_order = _ensure_demo_dispatch_orders(
			store, cashier, today, central_warehouse, item_code, rate
		)
		stock_entry = _ensure_demo_low_stock_for_transfer(store, central_warehouse, "AKH02-M-DO", today)

		plan = _ensure_demo_transfer_plan(today)

		frappe.db.commit()
		frappe.clear_cache()
		result = {
			"date": today,
			"item": frappe.db.get_value("Item", item_code, ["item_name", "image"], as_dict=True),
			"item_updates": item_result,
			"stock_before": [dict(row) for row in stock_before],
			"stock_after": [dict(row) for row in _demo_stock_rows(item_code)],
			"online_sales_order": online_order,
			"online_sales_invoice": online_invoice,
			"pos_invoice": pos_invoice.name,
			"pos_invoice_owner": pos_invoice.owner,
			"pos_closing_entry": closing_name,
			"transfer_pos_invoice": transfer_pos_invoice,
			"transfer_pos_closing_entry": transfer_closing,
			"transfer_stock_entry": stock_entry,
			"shipper_ready_order": shipper_order,
			"routing_pending_order": routing_order,
			"transfer_plan": plan.name,
			"transfer_plan_docstatus": plan.docstatus,
			"transfer_plan_items": [
				{
					"item_code": row.item_code,
					"from_warehouse": row.from_warehouse,
					"to_warehouse": row.to_warehouse,
					"transfer_qty": row.transfer_qty,
				}
				for row in plan.items
			],
		}
		log(f"Đã hoàn tất dữ liệu demo trong ngày: {result}")
		return result
	except Exception:
		frappe.db.rollback()
		raise
	finally:
		frappe.set_user(previous_user)
		frappe.flags.mute_emails = previous_mute_emails


def _ensure_demo_pos_sale_and_close(store, cashier, item_code, today):
	marker = f"OMNI-DEMO-TRANSFER-POS-{today.replace('-', '')}"
	invoice_name = frappe.db.get_value("POS Invoice", {"po_no": marker}, "name")
	if invoice_name:
		invoice = frappe.get_doc("POS Invoice", invoice_name)
		if invoice.docstatus != 1 or invoice.owner != cashier:
			frappe.throw(f"POS demo {invoice.name} is not submitted under {cashier}.")
	else:
		store_qty = flt(frappe.db.get_value("Bin", {"item_code": item_code, "warehouse": store.warehouse}, "actual_qty"))
		if store_qty < 1:
			frappe.throw(f"Not enough stock for demo POS sale: {item_code} at {store.warehouse}.")
		price_list = masters.selling_price_list()
		rate = flt(frappe.db.get_value("Item Price", {"item_code": item_code, "price_list": price_list}, "price_list_rate"))
		if rate <= 0:
			frappe.throw(f"No valid selling price for {item_code} in {price_list}.")
		opening = _ensure_demo_pos_opening_entry(cashier, store)
		from omni_retail.demo.seed import _make_pos_invoice

		previous_user = frappe.session.user
		frappe.set_user(cashier)
		try:
			invoice_name = _make_pos_invoice(
				store, today, marker, [item_code], {item_code: rate}, 0,
				invoice_lines=[(item_code, 1)], posting_time=nowtime(),
			)
		finally:
			frappe.set_user(previous_user)
		invoice = frappe.get_doc("POS Invoice", invoice_name)

	closing_name = None
	for row in frappe.get_all(
		"POS Closing Entry", filters={"pos_profile": invoice.pos_profile, "docstatus": 1},
		fields=["name"], order_by="creation desc", limit_page_length=100,
	):
		closing = frappe.get_doc("POS Closing Entry", row.name)
		if any(line.pos_invoice == invoice.name for line in closing.pos_transactions):
			closing_name = closing.name
			break
	if not closing_name:
		openings = frappe.get_all(
			"POS Opening Entry",
			filters={"user": cashier, "pos_profile": invoice.pos_profile, "docstatus": 1, "status": "Open"},
			fields=["name"], order_by="creation desc", limit_page_length=2,
		)
		if len(openings) != 1:
			frappe.throw(f"Expected one open POS shift for {cashier}, found {len(openings)}.")
		from erpnext.accounts.doctype.pos_closing_entry.pos_closing_entry import make_closing_entry_from_opening

		closing = make_closing_entry_from_opening(frappe.get_doc("POS Opening Entry", openings[0].name))
		if not any(line.pos_invoice == invoice.name for line in closing.pos_transactions):
			frappe.throw(f"POS shift does not contain demo invoice {invoice.name}.")
		closing.insert(ignore_permissions=True)
		closing.submit()
		closing_name = closing.name
	return invoice.name, closing_name


def _ensure_demo_dispatch_orders(store, cashier, today, central_warehouse, item_code, rate):
	from omni_retail.orders import state_machine

	marker_date = today.replace("-", "")
	results = {}
	for suffix, target_status in (("SHIPPER", READY_SHIP), ("ROUTING", PENDING)):
		marker = f"OMNI-DEMO-TODAY-{suffix}-{marker_date}"
		order_name = frappe.db.get_value("Sales Order", {"po_no": marker}, "name")
		if order_name:
			order = frappe.get_doc("Sales Order", order_name)
		else:
			address_title = f"{marker} Address"
			address_name = frappe.db.get_value("Address", {"address_title": address_title}, "name")
			if not address_name:
				address_fields = frappe.get_meta("Address")
				address_data = {
					"doctype": "Address", "address_title": address_title, "address_type": "Shipping",
					"address_line1": "10 Dong Khoi Street", "county": "District 1",
					"city": "Ho Chi Minh City", "state": "Ho Chi Minh City", "country": "Vietnam",
					"is_shipping_address": 1,
					"links": [{"link_doctype": "Customer", "link_name": "Nguyễn Văn An"}],
				}
				if address_fields.has_field("latitude"):
					address_data["latitude"] = 10.7731
				if address_fields.has_field("longitude"):
					address_data["longitude"] = 106.7030
				address_name = frappe.get_doc(address_data).insert(ignore_permissions=True).name
			order = frappe.get_doc(
				{
					"doctype": "Sales Order", "customer": "Nguyễn Văn An", "company": masters.company(),
					"order_type": "Shopping Cart", "transaction_date": today, "delivery_date": today,
					"selling_price_list": masters.selling_price_list(), "currency": frappe.get_cached_value("Company", masters.company(), "default_currency"),
					"conversion_rate": 1, "ignore_pricing_rule": 1, "set_warehouse": central_warehouse,
					"customer_address": address_name, "shipping_address_name": address_name,
					"po_no": marker, "omni_is_online": 1, "omni_delivery_method": DELIVERY_HOME,
					"omni_payment_method": PAY_COD, "omni_status": PENDING,
					"items": [{"item_code": item_code, "qty": 1, "rate": rate, "price_list_rate": rate,
						"warehouse": central_warehouse, "delivery_date": today}],
				}
			)
			order.insert(ignore_permissions=True)
			order.submit()
		if target_status == READY_SHIP and order.omni_status == PENDING:
			state_machine.transition(order.name, PROCESSING, actor=frappe.session.user, reason="Demo shipper queue")
			state_machine.transition(order.name, READY_SHIP, actor=frappe.session.user, reason="Demo order ready for shipper")
		elif target_status == PENDING and order.omni_status != PENDING:
			frappe.throw(f"Demo routing order {order.name} is not pending.")
		order.reload()
		results[suffix.lower()] = order.name
	return results["shipper"], results["routing"]


def _ensure_demo_low_stock_for_transfer(store, central_warehouse, item_code, today):
	marker = f"OMNI-DEMO-LOW-STOCK-{today}"
	existing = frappe.db.get_value("Stock Entry", {"remarks": marker, "docstatus": 1}, "name")
	if existing:
		return existing
	qty = flt(frappe.db.get_value("Bin", {"item_code": item_code, "warehouse": store.warehouse}, "actual_qty"))
	reserved = flt(frappe.db.get_value("Bin", {"item_code": item_code, "warehouse": store.warehouse}, "reserved_qty"))
	move_qty = qty - 1
	if move_qty <= 0:
		return None
	if qty - reserved < move_qty:
		frappe.throw(f"Insufficient unreserved stock to prepare the transfer demo for {item_code}.")
	entry = frappe.get_doc(
		{
			"doctype": "Stock Entry", "stock_entry_type": "Material Transfer", "company": masters.company(),
			"posting_date": today, "remarks": marker,
			"items": [{"item_code": item_code, "qty": move_qty, "s_warehouse": store.warehouse,
				"t_warehouse": central_warehouse, "use_serial_batch_fields": 1}],
		}
	)
	entry.insert(ignore_permissions=True)
	entry.submit()
	return entry.name


def _ensure_demo_transfer_plan(today):
	for plan_name in frappe.get_all("Transfer Plan", filters={"posting_date": today, "docstatus": ["!=", 2]}, pluck="name"):
		plan = frappe.get_doc("Transfer Plan", plan_name)
		if any(row.item_code == "AKH02-M-DO" and row.transfer_qty > 0 for row in plan.items):
			return plan
	settings = frappe.get_single("Omni Retail Settings")
	previous_history_weeks = settings.history_weeks
	try:
		# Demo sample sales are intentionally concentrated in this week. Use a seven-day
		# history window for this plan only, then restore the site's production setting.
		settings.history_weeks = 1
		settings.save(ignore_permissions=True)
		from omni_retail.omni_retail.doctype.transfer_plan.transfer_plan import create_transfer_plan

		plan_name = create_transfer_plan()
	finally:
		settings.reload()
		settings.history_weeks = previous_history_weeks
		settings.save(ignore_permissions=True)
	return frappe.get_doc("Transfer Plan", plan_name)
