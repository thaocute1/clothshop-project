from urllib.parse import urlparse

import frappe

from omni_retail.permissions import resolve_home_page_for_roles

no_cache = 1


def _sanitize_redirect(url):
	if not url:
		return ""
	parsed = urlparse(url.strip())
	if parsed.scheme or parsed.netloc:
		return ""
	path = parsed.path or ""
	if not path.startswith("/") or path.startswith("//"):
		return ""
	return url.strip()


def get_context(context):
	redirect_to = frappe.form_dict.get("redirect-to") or frappe.form_dict.get("redirect_to") or ""
	redirect_to = _sanitize_redirect(redirect_to)

	user = frappe.session.user
	if user and user != "Guest":
		target = redirect_to or resolve_home_page_for_roles(user, frappe.get_roles(user)) or "/"
		frappe.local.flags.redirect_location = target
		raise frappe.Redirect

	context.no_cache = 1
	context.no_breadcrumbs = 1
	context.redirect_to = redirect_to
	context.title = "Đăng nhập | MODAURA"
	return context
