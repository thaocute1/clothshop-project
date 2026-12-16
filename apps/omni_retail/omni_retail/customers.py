"""Quản lý & phân loại khách hàng thực tế vs tài khoản vận hành nội bộ."""

import frappe
from frappe.utils import cint

from omni_retail.constants import (
	ROLE_SALES_STAFF,
	ROLE_SHIPPER,
	ROLE_STORE_MANAGER,
	ROLE_WAREHOUSE_MANAGER,
)

INTERNAL_CUSTOMER_GROUP = "Tài khoản nội bộ"
INTERNAL_ROLES = {
	"System Manager",
	ROLE_STORE_MANAGER,
	ROLE_WAREHOUSE_MANAGER,
	ROLE_SALES_STAFF,
	ROLE_SHIPPER,
}
BUILTIN_INTERNAL_NAMES = {"Administrator", "Guest"}


def _norm(val):
	return str(val or "").strip().lower()


def get_internal_user_identities():
	"""Trả về (internal_user_ids, internal_emails, internal_fullnames) từ User nội bộ & Employee."""
	internal_users = set(BUILTIN_INTERNAL_NAMES)
	internal_emails = set()
	internal_fullnames = set()

	users = frappe.get_all(
		"User",
		fields=["name", "email", "full_name", "user_type"],
		limit_page_length=2000,
	)
	role_rows = frappe.get_all(
		"Has Role",
		filters={"parenttype": "User", "role": ["in", list(INTERNAL_ROLES)]},
		fields=["parent", "role"],
		limit_page_length=5000,
	)
	users_with_internal_role = {r.parent for r in role_rows}

	for u in users:
		is_internal = (
			u.name in BUILTIN_INTERNAL_NAMES
			or u.user_type == "System User"
			or u.name in users_with_internal_role
		)
		if is_internal:
			internal_users.add(u.name)
			if u.email:
				internal_emails.add(_norm(u.email))
			if u.name and "@" in u.name:
				internal_emails.add(_norm(u.name))
			if u.full_name and _norm(u.full_name) not in ("khách lẻ", "khách online"):
				internal_fullnames.add(_norm(u.full_name))

	if frappe.db.exists("DocType", "Employee"):
		for emp in frappe.get_all(
			"Employee",
			fields=["user_id", "employee_name", "company_email", "personal_email"],
			limit_page_length=2000,
		):
			if emp.user_id:
				internal_users.add(emp.user_id)
			for em in (emp.company_email, emp.personal_email):
				if em:
					internal_emails.add(_norm(em))
			if emp.employee_name and _norm(emp.employee_name) not in ("khách lẻ", "khách online"):
				internal_fullnames.add(_norm(emp.employee_name))

	return internal_users, internal_emails, internal_fullnames


def get_internal_customer_names():
	"""Trả về tập Customer.name tương ứng tài khoản nhân viên/shipper/quản lý/admin nội bộ."""
	internal_users, internal_emails, internal_fullnames = get_internal_user_identities()
	internal_customers = set()

	# 1. Đánh dấu sẵn hoặc thuộc nhóm Tài khoản nội bộ
	has_flag_col = frappe.db.has_column("Customer", "omni_is_internal_account")
	fields = ["name", "customer_name", "customer_group", "email_id"]
	if has_flag_col:
		fields.append("omni_is_internal_account")

	for c in frappe.get_all("Customer", fields=fields, limit_page_length=5000):
		if (has_flag_col and cint(c.get("omni_is_internal_account"))) or c.customer_group == INTERNAL_CUSTOMER_GROUP:
			internal_customers.add(c.name)
			continue
		if c.name in BUILTIN_INTERNAL_NAMES or (c.customer_name or "").strip() in BUILTIN_INTERNAL_NAMES:
			internal_customers.add(c.name)
			continue
		if c.email_id and _norm(c.email_id) in internal_emails:
			internal_customers.add(c.name)
			continue
		if c.customer_name and _norm(c.customer_name) in internal_fullnames:
			internal_customers.add(c.name)
			continue

	# 2. Khách hàng có liên kết Portal User tới User nội bộ
	if frappe.db.exists("DocType", "Portal User"):
		for pu in frappe.get_all(
			"Portal User",
			filters={"parenttype": "Customer"},
			fields=["parent", "user"],
			limit_page_length=5000,
		):
			if pu.user in internal_users:
				internal_customers.add(pu.parent)

	# 3. Contact gắn trực tiếp với Customer có email thuộc user nội bộ
	if internal_emails:
		for row in frappe.db.sql(
			"""
			SELECT dl.link_name AS customer, c.email_id
			FROM `tabDynamic Link` dl
			INNER JOIN `tabContact` c ON c.name = dl.parent
			WHERE dl.parenttype = 'Contact' AND dl.link_doctype = 'Customer'
				AND COALESCE(c.email_id, '') != ''
			""",
			as_dict=True,
		):
			if _norm(row.email_id) in internal_emails:
				internal_customers.add(row.customer)

	return internal_customers


def is_internal_customer(customer_or_name):
	"""Kiểm tra 1 bản ghi Customer có phải tài khoản nội bộ hay không."""
	if isinstance(customer_or_name, str):
		return customer_or_name in get_internal_customer_names()
	doc = customer_or_name
	if not doc:
		return False
	if cint(doc.get("omni_is_internal_account")) or doc.get("customer_group") == INTERNAL_CUSTOMER_GROUP:
		return True
	if doc.get("name") in BUILTIN_INTERNAL_NAMES or (doc.get("customer_name") or "").strip() in BUILTIN_INTERNAL_NAMES:
		return True
	internal_users, internal_emails, internal_fullnames = get_internal_user_identities()
	if doc.get("email_id") and _norm(doc.get("email_id")) in internal_emails:
		return True
	if doc.get("customer_name") and _norm(doc.get("customer_name")) in internal_fullnames:
		return True
	for pu in doc.get("portal_users") or []:
		if pu.get("user") in internal_users:
			return True
	return False


def flag_customer_before_save(doc, method=None):
	"""Hook Customer.before_save: tự động đánh dấu tài khoản nội bộ, giữ nguyên dữ liệu giao dịch."""
	if is_internal_customer(doc):
		if hasattr(doc, "omni_is_internal_account"):
			doc.omni_is_internal_account = 1


def ensure_internal_customer_group():
	if frappe.db.exists("Customer Group", INTERNAL_CUSTOMER_GROUP):
		return INTERNAL_CUSTOMER_GROUP
	parent_group = (
		frappe.db.get_value("Customer Group", {"name": "All Customer Groups"}, "name")
		or frappe.db.get_value("Customer Group", {"is_group": 1}, "name")
		or "All Customer Groups"
	)
	frappe.get_doc(
		{
			"doctype": "Customer Group",
			"customer_group_name": INTERNAL_CUSTOMER_GROUP,
			"parent_customer_group": parent_group,
			"is_group": 0,
		}
	).insert(ignore_permissions=True)
	return INTERNAL_CUSTOMER_GROUP


def sync_internal_customer_flags():
	"""Đánh dấu an toàn các Customer nội bộ hiện có mà không xóa user hay lịch sử giao dịch."""
	if not frappe.db.has_column("Customer", "omni_is_internal_account"):
		return []
	ensure_internal_customer_group()
	internal_names = sorted(get_internal_customer_names())
	for cust_name in internal_names:
		if not frappe.db.exists("Customer", cust_name):
			continue
		cur_flag = cint(frappe.db.get_value("Customer", cust_name, "omni_is_internal_account"))
		cur_group = frappe.db.get_value("Customer", cust_name, "customer_group")
		updates = {}
		if not cur_flag:
			updates["omni_is_internal_account"] = 1
		if cur_group != INTERNAL_CUSTOMER_GROUP:
			updates["customer_group"] = INTERNAL_CUSTOMER_GROUP
		if updates:
			frappe.db.set_value("Customer", cust_name, updates, update_modified=False)
	return internal_names
