from omni_retail.constants import ROLE_STORE_MANAGER
from omni_retail.portal_context import build_portal_context

no_cache = 1


def get_context(context):
	build_portal_context(
		context,
		active_nav="store_dash",
		page_title="Dashboard Quản lý Điểm bán lẻ",
		allowed_roles=[ROLE_STORE_MANAGER],
		current_path="/store-dashboard",
	)
