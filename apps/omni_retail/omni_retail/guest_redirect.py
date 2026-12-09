"""Chuyển khách vãng lai từ trang portal cần đăng nhập sang trang đăng nhập.

Mặc định /orders và /me của Frappe/ERPNext ném PermissionError với Guest và hiện trang
403 "Not Permitted". Renderer này được khai báo trong hooks `page_renderer`, chạy trước
các renderer chuẩn, và trả 302 tới /login?redirect-to=<đường dẫn cũ>.
"""

from urllib.parse import quote

import frappe
from frappe.website.page_renderers.redirect_page import RedirectPage

LOGIN_REQUIRED_PREFIXES = ("orders", "me", "invoices", "addresses")


def _request_path():
	request = getattr(frappe.local, "request", None)
	return (getattr(request, "path", "") or "").strip("/")


def needs_login_redirect(path, user):
	if user != "Guest":
		return False
	return any(path == prefix or path.startswith(prefix + "/") for prefix in LOGIN_REQUIRED_PREFIXES)


class GuestLoginRedirect(RedirectPage):
	def __init__(self, path=None, http_status_code=None):
		super().__init__(path, 302)

	def can_render(self):
		return needs_login_redirect(_request_path(), frappe.session.user)

	def render(self):
		frappe.flags.redirect_location = "/login?redirect-to=" + quote("/" + _request_path())
		return super().render()
