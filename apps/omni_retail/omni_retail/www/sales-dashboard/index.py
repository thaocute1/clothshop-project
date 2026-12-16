from omni_retail.constants import ROLE_SALES_STAFF, ROLE_STORE_MANAGER
from omni_retail.portal_context import build_portal_context

no_cache = 1


def get_context(context):
	build_portal_context(
		context,
		active_nav="sales_dash",
		page_title="Dashboard Bán hàng",
		allowed_roles=[ROLE_SALES_STAFF, ROLE_STORE_MANAGER],
		current_path="/sales-dashboard",
	)
