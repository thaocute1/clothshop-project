from omni_retail.constants import ROLE_WAREHOUSE_MANAGER
from omni_retail.portal_context import build_portal_context

no_cache = 1


def get_context(context):
	build_portal_context(
		context,
		active_nav="overview",
		page_title="Dashboard & Vận hành Kho",
		allowed_roles=[ROLE_WAREHOUSE_MANAGER],
		current_path="/warehouse-hub",
	)
