from omni_retail.constants import ROLE_SHIPPER
from omni_retail.portal_context import build_portal_context

no_cache = 1


def get_context(context):
	build_portal_context(
		context,
		active_nav="available",
		page_title="Giao hàng & Thu hộ COD",
		allowed_roles=[ROLE_SHIPPER],
		current_path="/shipper",
	)
	context.shipper_name = context.portal_user_name
	context.is_shipper = context.portal_is_shipper
