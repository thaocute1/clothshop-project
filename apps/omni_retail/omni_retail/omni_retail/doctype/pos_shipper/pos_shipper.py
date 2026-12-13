import frappe
from frappe.model.document import Document
from frappe.utils import cint

from omni_retail.constants import ROLE_SHIPPER, ROLE_STORE_MANAGER


class POSShipper(Document):
	def validate(self):
		self._validate_shipper_user()
		self._validate_store()
		self._validate_capacity()
		self._sync_fetched_fields()

	def on_update(self):
		self._ensure_shipper_role()
		self._sync_user_store_permission()

	def on_trash(self):
		self._clear_user_store_permissions()

	def _validate_shipper_user(self):
		if not self.shipper_user:
			frappe.throw("Vui lòng chọn tài khoản Shipper.")
		if self.shipper_user in ("Administrator", "Guest"):
			frappe.throw("Không thể gán Administrator hoặc Guest làm Shipper chi nhánh.")
		if not frappe.db.exists("User", self.shipper_user):
			frappe.throw(f"Tài khoản {self.shipper_user} không tồn tại.")

	def _validate_store(self):
		if not self.retail_store:
			frappe.throw("Vui lòng chọn chi nhánh POS phụ trách.")
		store = frappe.db.get_value(
			"Retail Store",
			self.retail_store,
			["is_active", "pos_profile", "warehouse"],
			as_dict=True,
		)
		if not store:
			frappe.throw(f"Chi nhánh {self.retail_store} không tồn tại.")
		if not cint(store.is_active) and cint(self.is_active):
			frappe.throw(f"Chi nhánh {self.retail_store} đang ngừng hoạt động.")
		self.pos_profile = store.pos_profile
		self.warehouse = store.warehouse

	def _validate_capacity(self):
		if self.max_active_orders is None:
			default_max = cint(frappe.db.get_single_value("Omni Retail Settings", "default_shipper_max_orders"))
			self.max_active_orders = default_max if default_max > 0 else 5
		if cint(self.max_active_orders) < 0:
			frappe.throw("Giới hạn đơn tối đa không được âm.")
		if self.priority is None:
			self.priority = 10

	def _sync_fetched_fields(self):
		user_info = frappe.db.get_value("User", self.shipper_user, ["full_name", "mobile_no"], as_dict=True)
		if user_info:
			self.shipper_name = user_info.full_name or self.shipper_user
			if user_info.mobile_no:
				self.phone = user_info.mobile_no

	def _ensure_shipper_role(self):
		if not frappe.db.exists("Role", ROLE_SHIPPER):
			return
		has_role = frappe.db.exists(
			"Has Role",
			{"parent": self.shipper_user, "parenttype": "User", "role": ROLE_SHIPPER},
		)
		if not has_role:
			user = frappe.get_doc("User", self.shipper_user)
			user.append("roles", {"role": ROLE_SHIPPER})
			user.flags.ignore_permissions = True
			user.save(ignore_permissions=True)

	def _sync_user_store_permission(self):
		"""Đồng bộ User Permission trên Retail Store để ERPNext giới hạn đúng chi nhánh POS của Shipper."""
		existing = frappe.get_all(
			"User Permission",
			filters={"user": self.shipper_user, "allow": "Retail Store"},
			fields=["name", "for_value"],
		)
		has_current = False
		for perm in existing:
			if perm.for_value == self.retail_store:
				has_current = True
			else:
				frappe.delete_doc("User Permission", perm.name, ignore_permissions=True)
		if not has_current and self.retail_store:
			frappe.get_doc(
				{
					"doctype": "User Permission",
					"user": self.shipper_user,
					"allow": "Retail Store",
					"for_value": self.retail_store,
					"apply_to_all_doctypes": 1,
				}
			).insert(ignore_permissions=True)

	def _clear_user_store_permissions(self):
		existing = frappe.get_all(
			"User Permission",
			filters={"user": self.shipper_user, "allow": "Retail Store"},
			pluck="name",
		)
		for perm_name in existing:
			frappe.delete_doc("User Permission", perm_name, ignore_permissions=True)


def get_shipper_profile(user=None):
	"""Lấy hồ sơ POS Shipper của một tài khoản (nếu đã gán chi nhánh)."""
	user = user or frappe.session.user
	if not user or user in ("Guest", "Administrator"):
		return None
	if not frappe.db.exists("DocType", "POS Shipper"):
		return None
	return frappe.db.get_value(
		"POS Shipper",
		{"shipper_user": user},
		[
			"name",
			"shipper_user",
			"shipper_name",
			"phone",
			"retail_store",
			"pos_profile",
			"warehouse",
			"is_active",
			"can_accept_orders",
			"max_active_orders",
			"priority",
		],
		as_dict=True,
	)


@frappe.whitelist()
def create_pos_shipper(
	email,
	full_name,
	retail_store,
	password=None,
	mobile_no=None,
	max_active_orders=None,
	priority=10,
	is_active=1,
	can_accept_orders=1,
	vehicle_plate=None,
	notes=None,
):
	"""Tạo (hoặc cập nhật) tài khoản User vai trò Shipper và gán cố định vào chi nhánh POS."""
	roles = set(frappe.get_roles())
	if frappe.session.user != "Administrator" and not roles.intersection({ROLE_STORE_MANAGER, "System Manager"}):
		frappe.throw("Chỉ Quản lý điểm bán lẻ hoặc System Manager mới có quyền quản lý Shipper.", frappe.PermissionError)

	email = (email or "").strip().lower()
	full_name = (full_name or "").strip()
	if not email or "@" not in email:
		frappe.throw("Vui lòng nhập email tài khoản Shipper hợp lệ.")
	if not full_name:
		frappe.throw("Vui lòng nhập họ tên Shipper.")
	if not retail_store or not frappe.db.exists("Retail Store", retail_store):
		frappe.throw("Vui lòng chọn chi nhánh POS hợp lệ.")

	if frappe.db.exists("User", email):
		user = frappe.get_doc("User", email)
		if mobile_no:
			user.mobile_no = mobile_no.strip()
		if password:
			user.new_password = password
		existing_roles = {r.role for r in user.roles}
		if ROLE_SHIPPER not in existing_roles:
			user.append("roles", {"role": ROLE_SHIPPER})
		user.enabled = 1
		user.flags.ignore_permissions = True
		user.save(ignore_permissions=True)
	else:
		if not password or len(str(password)) < 6:
			frappe.throw("Vui lòng nhập mật khẩu (tối thiểu 6 ký tự) cho tài khoản Shipper mới.")
		first_name, _, last_name = full_name.partition(" ")
		user = frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": first_name,
				"last_name": last_name,
				"mobile_no": (mobile_no or "").strip(),
				"language": "vi",
				"enabled": 1,
				"send_welcome_email": 0,
				"user_type": "Website User",
				"new_password": password,
				"roles": [{"role": ROLE_SHIPPER}],
			}
		)
		user.flags.no_welcome_mail = True
		user.flags.ignore_permissions = True
		user.insert(ignore_permissions=True)

	if max_active_orders in (None, ""):
		default_max = cint(frappe.db.get_single_value("Omni Retail Settings", "default_shipper_max_orders"))
		max_active_orders = default_max if default_max > 0 else 5

	if frappe.db.exists("POS Shipper", email):
		shipper_doc = frappe.get_doc("POS Shipper", email)
		shipper_doc.retail_store = retail_store
		shipper_doc.is_active = cint(is_active)
		shipper_doc.can_accept_orders = cint(can_accept_orders)
		shipper_doc.max_active_orders = cint(max_active_orders)
		shipper_doc.priority = cint(priority) if priority not in (None, "") else 10
		if vehicle_plate is not None:
			shipper_doc.vehicle_plate = vehicle_plate
		if notes is not None:
			shipper_doc.notes = notes
		shipper_doc.save(ignore_permissions=True)
	else:
		shipper_doc = frappe.get_doc(
			{
				"doctype": "POS Shipper",
				"shipper_user": email,
				"retail_store": retail_store,
				"is_active": cint(is_active),
				"can_accept_orders": cint(can_accept_orders),
				"max_active_orders": cint(max_active_orders),
				"priority": cint(priority) if priority not in (None, "") else 10,
				"vehicle_plate": vehicle_plate or "",
				"notes": notes or "",
			}
		)
		shipper_doc.insert(ignore_permissions=True)

	return shipper_doc.as_dict()
