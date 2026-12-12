"""Unit test cho Order Routing (gợi ý chi nhánh theo tồn kho + vị trí + tải đơn) và Shipper Dispatch."""

import unittest
from unittest.mock import patch

import frappe

from omni_retail.constants import ROLE_SALES_STAFF
from omni_retail.orders.dispatch import (
	_extract_customer_location,
	assign_shipper_to_order,
	haversine_km,
	rank_stores,
	select_best_shipper_for_store,
)


class TestOrderRouting(unittest.TestCase):
	def _stores(self):
		return [
			{
				"name": "ClothShop Quận 1",
				"store_name": "ClothShop Quận 1",
				"warehouse": "ClothShop Quận 1 - CS",
				"city": "TP. Hồ Chí Minh",
				"district": "Quận 1",
				"address": "12 Lê Lợi, Quận 1, TP. Hồ Chí Minh",
				"latitude": 10.7731,
				"longitude": 106.7030,
			},
			{
				"name": "ClothShop Hải Châu",
				"store_name": "ClothShop Hải Châu",
				"warehouse": "ClothShop Hải Châu - CS",
				"city": "Đà Nẵng",
				"district": "Quận Hải Châu",
				"address": "45 Nguyễn Văn Linh, Q. Hải Châu, Đà Nẵng",
				"latitude": 16.0604,
				"longitude": 108.2213,
			},
			{
				"name": "ClothShop Cầu Giấy",
				"store_name": "ClothShop Cầu Giấy",
				"warehouse": "ClothShop Cầu Giấy - CS",
				"city": "Hà Nội",
				"district": "Quận Cầu Giấy",
				"address": "88 Xuân Thủy, Q. Cầu Giấy, Hà Nội",
				"latitude": 21.0368,
				"longitude": 105.7826,
			},
		]

	def test_nearest_store_with_insufficient_stock_ranks_below_full_stock_store(self):
		order_items = [{"item_code": "AKH01-M-DEN", "item_name": "Áo khoác bomber", "qty": 2, "is_stock_item": 1}]
		customer_loc = {"city": "TP. Hồ Chí Minh", "district": "Quận 1", "full_address": "10 Đồng Khởi, Quận 1, TP.HCM"}
		warehouse_stock = {
			"ClothShop Quận 1 - CS": {"AKH01-M-DEN": 1},  # gần nhất nhưng thiếu 1 cái
			"ClothShop Hải Châu - CS": {"AKH01-M-DEN": 5},  # đủ hàng 100%
			"ClothShop Cầu Giấy - CS": {"AKH01-M-DEN": 0},  # hết hàng
		}

		ranked = rank_stores(self._stores(), order_items, customer_loc, warehouse_stock, {})
		self.assertEqual(ranked[0]["store_name"], "ClothShop Hải Châu")
		self.assertEqual(ranked[0]["stock_status"], "full")
		self.assertTrue(ranked[0]["is_recommended"])
		self.assertEqual(ranked[1]["store_name"], "ClothShop Quận 1")
		self.assertEqual(ranked[1]["stock_status"], "partial")
		self.assertEqual(ranked[2]["store_name"], "ClothShop Cầu Giấy")
		self.assertEqual(ranked[2]["stock_status"], "empty")

	def test_same_district_or_closer_store_wins_when_both_have_full_stock(self):
		order_items = [{"item_code": "ATN01-M-TRG", "item_name": "Áo thun", "qty": 1, "is_stock_item": 1}]
		customer_loc = {"city": "Đà Nẵng", "district": "Hải Châu", "full_address": "123 Bạch Đằng, Quận Hải Châu, Đà Nẵng"}
		warehouse_stock = {
			"ClothShop Quận 1 - CS": {"ATN01-M-TRG": 10},
			"ClothShop Hải Châu - CS": {"ATN01-M-TRG": 10},
			"ClothShop Cầu Giấy - CS": {"ATN01-M-TRG": 10},
		}

		ranked = rank_stores(self._stores(), order_items, customer_loc, warehouse_stock, {"ClothShop Hải Châu": 3, "ClothShop Quận 1": 0})
		self.assertEqual(ranked[0]["store_name"], "ClothShop Hải Châu")
		self.assertTrue(ranked[0]["is_recommended"])
		self.assertIn("Cùng khu vực", ranked[0]["geo_label"])

	def test_haversine_distance_sanity(self):
		# TP.HCM -> Hà Nội khoảng ~1140 km
		dist = haversine_km(10.7731, 106.7030, 21.0368, 105.7826)
		self.assertGreater(dist, 1000)
		self.assertLess(dist, 1300)

	def test_customer_location_uses_address_gps_when_available(self):
		address = frappe._dict(
			address_line1="One Raffles Place",
			address_line2="",
			city="Singapore",
			county="Downtown Core",
			state="Singapore",
			latitude=1.2847,
			longitude=103.8511,
		)
		with (
			patch("omni_retail.orders.dispatch.frappe.db.exists", return_value=True),
			patch("omni_retail.orders.dispatch.frappe.get_meta") as get_meta,
			patch("omni_retail.orders.dispatch.frappe.db.get_value", return_value=address),
		):
			get_meta.return_value.has_field.return_value = True
			location = _extract_customer_location(frappe._dict(customer_address="ADDR-1"))

		self.assertEqual((location["latitude"], location["longitude"]), (1.2847, 103.8511))

	def test_customer_location_falls_back_to_city_coordinates(self):
		address = frappe._dict(
			address_line1="10 Dong Khoi",
			address_line2="",
			city="Ho Chi Minh City",
			county="District 1",
			state="",
			latitude=None,
			longitude=None,
		)
		with (
			patch("omni_retail.orders.dispatch.frappe.db.exists", return_value=True),
			patch("omni_retail.orders.dispatch.frappe.get_meta") as get_meta,
			patch("omni_retail.orders.dispatch.frappe.db.get_value", return_value=address),
		):
			get_meta.return_value.has_field.return_value = True
			location = _extract_customer_location(frappe._dict(customer_address="ADDR-2"))

		self.assertEqual((location["latitude"], location["longitude"]), (10.7731, 106.7030))


class TestShipperDispatchPermissions(unittest.TestCase):
	def setUp(self):
		if not hasattr(frappe.local, "flags"):
			frappe.local.flags = frappe._dict(in_test=True)

	def test_non_manager_cannot_assign_shipper(self):
		frappe.local.session = frappe._dict(user="banhang@clothshop.local")

		def fake_throw(msg, exc=Exception):
			raise exc(msg)

		with (
			patch("omni_retail.orders.dispatch.frappe.get_roles", return_value=[ROLE_SALES_STAFF]),
			patch("omni_retail.orders.dispatch.frappe.throw", side_effect=fake_throw),
		):
			with self.assertRaises(frappe.PermissionError):
				assign_shipper_to_order("SAL-ORD-2026-00010", "shipper@clothshop.local")


class TestPosShipperSelection(unittest.TestCase):
	def test_selects_active_eligible_shipper_with_lowest_load_and_priority(self):
		shippers = [
			{
				"user": "s_busy@clothshop.local",
				"full_name": "Shipper Bận",
				"user_enabled": 1,
				"is_active": 1,
				"can_accept_orders": 1,
				"max_active_orders": 3,
				"active_deliveries": 3,  # full capacity
				"priority": 1,
				"cod_blocked": False,
			},
			{
				"user": "s_paused@clothshop.local",
				"full_name": "Shipper Nghỉ",
				"user_enabled": 1,
				"is_active": 1,
				"can_accept_orders": 0,  # paused
				"max_active_orders": 5,
				"active_deliveries": 0,
				"priority": 1,
				"cod_blocked": False,
			},
			{
				"user": "s_cod@clothshop.local",
				"full_name": "Shipper Quá COD",
				"user_enabled": 1,
				"is_active": 1,
				"can_accept_orders": 1,
				"max_active_orders": 5,
				"active_deliveries": 0,
				"priority": 1,
				"cod_blocked": True,
				"cod_block_reasons": ["Vượt hạn mức giữ COD"],
			},
			{
				"user": "s_ok_2@clothshop.local",
				"full_name": "Shipper Hai",
				"user_enabled": 1,
				"is_active": 1,
				"can_accept_orders": 1,
				"max_active_orders": 5,
				"active_deliveries": 2,
				"priority": 10,
				"cod_blocked": False,
			},
			{
				"user": "s_ok_1@clothshop.local",
				"full_name": "Shipper Một",
				"user_enabled": 1,
				"is_active": 1,
				"can_accept_orders": 1,
				"max_active_orders": 5,
				"active_deliveries": 1,
				"priority": 10,
				"cod_blocked": False,
			},
		]
		best, ranked = select_best_shipper_for_store(shippers)
		self.assertIsNotNone(best)
		self.assertEqual(best["user"], "s_ok_1@clothshop.local")
		self.assertTrue(best["is_recommended"])
		by_user = {r["user"]: r for r in ranked}
		self.assertFalse(by_user["s_busy@clothshop.local"]["is_eligible"])
		self.assertIn("giới hạn đơn", by_user["s_busy@clothshop.local"]["ineligible_reason"])
		self.assertFalse(by_user["s_paused@clothshop.local"]["is_eligible"])
		self.assertFalse(by_user["s_cod@clothshop.local"]["is_eligible"])

	def test_returns_none_when_no_shipper_eligible(self):
		shippers = [
			{
				"user": "s_inactive@clothshop.local",
				"full_name": "Shipper Tắt",
				"user_enabled": 1,
				"is_active": 0,
				"can_accept_orders": 1,
				"max_active_orders": 5,
				"active_deliveries": 0,
				"priority": 10,
				"cod_blocked": False,
			},
			{
				"user": "s_full@clothshop.local",
				"full_name": "Shipper Đầy",
				"user_enabled": 1,
				"is_active": 1,
				"can_accept_orders": 1,
				"max_active_orders": 2,
				"active_deliveries": 2,
				"priority": 10,
				"cod_blocked": False,
			},
		]
		best, ranked = select_best_shipper_for_store(shippers)
		self.assertIsNone(best)
		self.assertEqual(len(ranked), 2)
		self.assertTrue(all(not r["is_eligible"] for r in ranked))


if __name__ == "__main__":
	unittest.main()
