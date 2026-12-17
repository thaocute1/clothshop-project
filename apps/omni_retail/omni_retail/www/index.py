import frappe

from omni_retail.storefront import get_home_data


def get_context(context):
	context.title = "Thời trang MODAURA"
	context.no_cache = 1
	context.full_width = 1
	context.active_nav = "home"
	context.update(get_home_data())
