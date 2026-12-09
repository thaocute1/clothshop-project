import frappe

from omni_retail.storefront import get_home_data


def get_context(context):
	context.title = "Thời trang ClothShop"
	context.no_cache = 1
	context.update(get_home_data())
