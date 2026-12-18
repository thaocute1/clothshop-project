import frappe
from frappe.model.document import Document
from frappe.utils.password import decrypt, remove_encrypted_password


class OmniRetailSettings(Document):
	pass


def safe_get_password(doc, fieldname):
	"""Đọc Password field an toàn, không để Frappe decrypt() ghi lỗi vào message_log khi sai encryption_key."""
	if not doc:
		return None
	message_log = getattr(frappe.local, "message_log", None)
	prev_len = len(message_log) if isinstance(message_log, list) else None
	val = None
	try:
		val = doc.get_password(fieldname, raise_exception=False)
		return val
	except Exception:
		return None
	finally:
		if val is None and prev_len is not None:
			current_log = getattr(frappe.local, "message_log", None)
			if isinstance(current_log, list) and len(current_log) > prev_len:
				del current_log[prev_len:]


def cleanup_unreadable_passwords():
	"""Dọn các khóa trong __Auth không giải mã được bằng encryption_key hiện tại (vd: sau khi restore DB từ site khác)."""
	rows = frappe.db.sql(
		"""
		SELECT fieldname, password
		FROM `__Auth`
		WHERE doctype = 'Omni Retail Settings'
		  AND name = 'Omni Retail Settings'
		  AND encrypted = 1
		""",
		as_dict=True,
	)
	if not rows:
		return []

	cleared = []
	for row in rows:
		message_log = getattr(frappe.local, "message_log", None)
		prev_len = len(message_log) if isinstance(message_log, list) else None
		try:
			decrypt(row.password)
		except Exception:
			if prev_len is not None:
				current_log = getattr(frappe.local, "message_log", None)
				if isinstance(current_log, list) and len(current_log) > prev_len:
					del current_log[prev_len:]
			remove_encrypted_password("Omni Retail Settings", "Omni Retail Settings", row.fieldname)
			frappe.db.set_single_value("Omni Retail Settings", row.fieldname, "")
			cleared.append(row.fieldname)

	if "openrouter_api_key" in cleared and frappe.conf.get("openrouter_api_key"):
		ai_base_url = (frappe.db.get_single_value("Omni Retail Settings", "ai_base_url") or "").strip()
		if not ai_base_url or "openrouter.ai" not in ai_base_url:
			frappe.db.set_single_value("Omni Retail Settings", "ai_base_url", "https://openrouter.ai/api/v1")
			frappe.db.set_single_value(
				"Omni Retail Settings",
				"ai_model",
				frappe.conf.get("openrouter_model") or "deepseek/deepseek-chat",
			)

	if ("payos_api_key" in cleared or "payos_checksum_key" in cleared) and not (
		frappe.conf.get("payos_api_key") and frappe.conf.get("payos_checksum_key")
	):
		frappe.db.set_single_value("Omni Retail Settings", "payos_enabled", 0)

	if cleared:
		frappe.clear_document_cache("Omni Retail Settings", "Omni Retail Settings")
	return cleared
