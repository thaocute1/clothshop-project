"""Unit test cho logic gom sản phẩm POS theo (Mẫu + Màu) và sắp xếp Size."""

import unittest

from omni_retail.pos import group_pos_items_by_color


class TestPOSGrouping(unittest.TestCase):
	def test_groups_variants_by_template_and_color_with_sorted_sizes(self):
		raw_items = [
			{"item_code": "AKH01-XL-DEN", "item_name": "Áo khoác bomber-XL-Đen", "actual_qty": 2, "price_list_rate": 799000, "currency": "VND"},
			{"item_code": "AKH01-S-DEN", "item_name": "Áo khoác bomber-S-Đen", "actual_qty": 5, "price_list_rate": 799000, "currency": "VND"},
			{"item_code": "AKH01-M-DEN", "item_name": "Áo khoác bomber-M-Đen", "actual_qty": 3, "price_list_rate": 799000, "currency": "VND"},
			{"item_code": "AKH01-M-NVY", "item_name": "Áo khoác bomber-M-Xanh navy", "actual_qty": 4, "price_list_rate": 799000, "currency": "VND"},
			{"item_code": "AKH01-L-NVY", "item_name": "Áo khoác bomber-L-Xanh navy", "actual_qty": 6, "price_list_rate": 799000, "currency": "VND"},
		]
		item_meta = {
			row["item_code"]: {"variant_of": "AKH01", "template_name": "Áo khoác bomber", "item_group": "Áo khoác"}
			for row in raw_items
		}
		variant_attrs = {
			"AKH01-XL-DEN": {"Màu": "Đen", "Kích cỡ": "XL"},
			"AKH01-S-DEN": {"Màu": "Đen", "Kích cỡ": "S"},
			"AKH01-M-DEN": {"Màu": "Đen", "Kích cỡ": "M"},
			"AKH01-M-NVY": {"Màu": "Xanh navy", "Kích cỡ": "M"},
			"AKH01-L-NVY": {"Màu": "Xanh navy", "Kích cỡ": "L"},
		}

		grouped = group_pos_items_by_color(raw_items, item_meta, variant_attrs)
		self.assertEqual(len(grouped), 2)

		den = next(g for g in grouped if g["color"] == "Đen")
		self.assertEqual(den["item_name"], "Áo khoác bomber")
		self.assertEqual(den["actual_qty"], 10.0)
		self.assertEqual([v["size"] for v in den["variants"]], ["S", "M", "XL"])

		nvy = next(g for g in grouped if g["color"] == "Xanh navy")
		self.assertEqual(nvy["actual_qty"], 10.0)
		self.assertEqual([v["size"] for v in nvy["variants"]], ["M", "L"])

	def test_exact_sku_search_sets_exact_match_code(self):
		raw_items = [
			{"item_code": "AKH01-M-DEN", "item_name": "Áo khoác bomber-M-Đen", "actual_qty": 3, "price_list_rate": 799000},
		]
		item_meta = {"AKH01-M-DEN": {"variant_of": "AKH01", "template_name": "Áo khoác bomber", "item_group": "Áo khoác"}}
		variant_attrs = {"AKH01-M-DEN": {"Màu": "Đen", "Kích cỡ": "M"}}

		grouped = group_pos_items_by_color(raw_items, item_meta, variant_attrs, search_term="akh01-m-den")
		self.assertEqual(grouped[0]["exact_match_code"], "AKH01-M-DEN")


if __name__ == "__main__":
	unittest.main()
