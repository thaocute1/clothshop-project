import frappe

OLD_NAME = "Công nợ COD theo shipper"


def execute():
	"""Xóa bản ghi Report cũ mang tên có dấu.

	Frappe tìm module của Script Report bằng scrub(tên report). Tên có dấu cho ra
	`công_nợ_cod_theo_shipper`, không khớp thư mục `cod_remittance_by_shipper`, nên
	report cũ luôn báo ModuleNotFoundError. Report mới là "COD Remittance by Shipper",
	tên tiếng Việt hiển thị qua translations/vi.csv.
	"""
	if frappe.db.exists("Report", OLD_NAME):
		frappe.delete_doc("Report", OLD_NAME, force=True, ignore_permissions=True)
