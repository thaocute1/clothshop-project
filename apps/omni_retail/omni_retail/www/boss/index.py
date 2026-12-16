from omni_retail.constants import ROLE_STORE_MANAGER
from omni_retail.portal_context import build_portal_context

no_cache = 1


def get_context(context):
	build_portal_context(
		context,
		active_nav="overview",
		page_title="Dashboard Quản trị MODAURA",
		allowed_roles=[ROLE_STORE_MANAGER],
		current_path="/boss",
	)
