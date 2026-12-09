import unittest
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from xml.etree import ElementTree

from omni_retail.constants import (
	ACTOR_SHIPPER,
	ACTOR_STAFF,
	ALL_STATUSES,
	CANCELLED,
	DELIVERY_HOME,
	DELIVERY_PICKUP,
	DONE,
	FAILED,
	PAY_COD,
	PAY_TRANSFER,
	PENDING,
	READY_PICKUP,
	READY_SHIP,
	RETURNED,
)
from omni_retail.demo.seed import (
	CUSTOMERS,
	OFFICIAL_DEMO_USER_EMAILS,
	ORDER_SPECS,
	PICKUP_STORE_BY_CITY,
	_is_test_account_email,
	_planned_pos_quantities,
	business_timeline,
	retail_price,
	step_actor,
	transition_path,
)
from omni_retail.orders.state_machine import check_transition
from omni_retail.forecasting import data as forecasting_data
from omni_retail.setup.demo import (
	_PRODUCT_IMAGE_SPECS,
	_ensure_product_placeholder_files,
	_restrict_custom_user_permissions,
	_set_user_roles,
	make_user,
	_product_image_category,
	_plain_vietnamese,
)

ACTORS = {"staff": ACTOR_STAFF, "shipper": ACTOR_SHIPPER}


class TestDemoSeed(unittest.TestCase):
	def test_store_sales_query_uses_existing_pos_invoice_fields(self):
		frappe_mock = SimpleNamespace(
			db=SimpleNamespace(
				sql=MagicMock(
					return_value=[SimpleNamespace(item_code="TP-ITEM", warehouse="TP-STORE", qty=3)]
				)
			)
		)
		with patch.object(forecasting_data, "frappe", frappe_mock):
			result = forecasting_data.store_sales_by_warehouse("2026-12-01", "2026-12-07")

		self.assertEqual(result, {("TP-ITEM", "TP-STORE"): 3})
		self.assertNotIn("pi.update_stock", frappe_mock.db.sql.call_args.args[0])

	def test_plain_vietnamese_matches_unaccented_names(self):
		self.assertEqual(
			_plain_vietnamese("Áo khoác bomber - Xanh navy - L"),
			_plain_vietnamese("AO KHOAC BOMBER - XANH NAVY - L"),
		)

	def test_make_user_resynchronizes_an_existing_user(self):
		user = MagicMock()
		frappe_mock = MagicMock()
		frappe_mock.db.get_value.return_value = "existing-user"
		frappe_mock.get_doc.return_value = user
		with (
			patch("omni_retail.setup.demo.frappe", frappe_mock),
			patch("omni_retail.setup.demo._set_user_roles") as set_roles,
		):
			result = make_user("quanly@clothshop.local", "Trần Minh Quản", ["Manager"], website_only=True)

		self.assertEqual(result, "quanly@clothshop.local")
		set_roles.assert_called_once_with(user, ["Manager"], "Website User")

	def test_role_sync_replaces_roles_and_clears_role_profile(self):
		user = MagicMock()
		roles = ["Quản lý điểm bán lẻ", "Sales User"]
		frappe_mock = MagicMock()
		frappe_mock.db.exists.return_value = True
		with patch("omni_retail.setup.demo.frappe", frappe_mock):
			_set_user_roles(user, roles, "System User")

		self.assertIsNone(user.role_profile_name)
		user.set.assert_called_once_with("roles", [{"role": role} for role in roles])
		user.save.assert_called_once_with(ignore_permissions=True)

	def test_custom_user_permissions_only_keep_read_write_for_system_manager(self):
		permissions = [
			MagicMock(name="Manager User Perm", role="Quản lý điểm bán lẻ", read=1, write=1),
			MagicMock(name="System Manager User Perm", role="System Manager", read=1, write=1),
			MagicMock(name="Desk User Perm", role="Desk User", read=0, write=0),
		]
		frappe_mock = MagicMock()
		frappe_mock.get_all.return_value = permissions
		with patch("omni_retail.setup.demo.frappe", frappe_mock):
			changed_roles = _restrict_custom_user_permissions()

		self.assertEqual(changed_roles, ["Quản lý điểm bán lẻ"])
		frappe_mock.db.set_value.assert_called_once_with(
			"Custom DocPerm",
			permissions[0].name,
			{"read": 0, "write": 0},
			update_modified=False,
		)

	def test_retail_price_uses_valuation_rate_and_rounds_to_thousand(self):
		self.assertEqual(retail_price(85000, "Áo thun"), 136000)
		self.assertEqual(retail_price(100499, "Áo sơ mi"), 161000)

	def test_retail_price_uses_group_fallback_when_valuation_is_zero(self):
		self.assertEqual(retail_price(0, "Áo thun"), 249000)
		self.assertEqual(retail_price(0, "Quần dài"), 499000)
		self.assertEqual(retail_price(0, "Nhóm phụ kiện mới"), 149000)

	def test_seed_orders_cover_all_nine_statuses(self):
		counts = Counter(spec["status"] for spec in ORDER_SPECS)
		self.assertEqual(set(counts), set(ALL_STATUSES))
		self.assertEqual(len(ORDER_SPECS), 26)
		self.assertEqual(counts[DONE], 6)

	def test_every_path_is_allowed_by_the_state_machine(self):
		for spec in ORDER_SPECS:
			current = PENDING
			for target in transition_path(spec["status"], spec["delivery"], spec["cancel_from"]):
				actor = ACTORS[step_actor(target, spec["delivery"])]
				check_transition(current, target, spec["delivery"], {actor})
				current = target
			self.assertEqual(current, spec["status"], spec)

	def test_transfer_orders_past_processing_are_confirmed(self):
		for spec in ORDER_SPECS:
			path = transition_path(spec["status"], spec["delivery"], spec["cancel_from"])
			if spec["payment"] == PAY_TRANSFER and {READY_SHIP, READY_PICKUP} & set(path):
				self.assertTrue(spec["confirmed"], spec)

	def test_pickup_orders_only_use_pickup_flow(self):
		for spec in ORDER_SPECS:
			path = transition_path(spec["status"], spec["delivery"], spec["cancel_from"])
			if spec["delivery"] == DELIVERY_PICKUP:
				self.assertNotIn(READY_SHIP, path)
			else:
				self.assertNotIn(READY_PICKUP, path)

	def test_failed_cancelled_and_returned_orders_carry_a_reason(self):
		for spec in ORDER_SPECS:
			if spec["status"] in (FAILED, CANCELLED, RETURNED):
				self.assertTrue((spec["note"] or "").strip(), spec)

	def test_cod_remittance_scenarios_have_enough_home_cod_orders(self):
		home_cod_done = [
			spec
			for spec in ORDER_SPECS
			if spec["status"] == DONE and spec["payment"] == PAY_COD and spec["delivery"] == DELIVERY_HOME
		]
		self.assertGreaterEqual(len(home_cod_done), 4)

	def test_ready_pickup_orders_are_recent_enough_not_to_expire(self):
		for spec in ORDER_SPECS:
			if spec["status"] == READY_PICKUP:
				self.assertLessEqual(spec["days_ago"], 2)
			if spec["status"] == RETURNED:
				self.assertLessEqual(spec["days_ago"], 6)

	def test_customers_have_natural_names_spread_over_three_cities(self):
		names = [row[0] for row in CUSTOMERS]
		self.assertEqual(len(names), len(set(names)))
		self.assertFalse([name for name in names if "DEMO" in name.upper()])
		cities = Counter(row[3] for row in CUSTOMERS)
		self.assertEqual(set(cities), set(PICKUP_STORE_BY_CITY))
		self.assertGreaterEqual(min(cities.values()), 8)
		self.assertEqual({spec["customer"] for spec in ORDER_SPECS}, set(range(len(CUSTOMERS))))
		self.assertTrue(all(spec["delivery"] in (DELIVERY_HOME, DELIVERY_PICKUP) for spec in ORDER_SPECS))

	def test_cleanup_user_filter_matches_test_emails_only(self):
		self.assertTrue(_is_test_account_email("test@example.com"))
		self.assertTrue(_is_test_account_email("Test'5@example.com"))
		self.assertFalse(_is_test_account_email("attest@example.com"))
		self.assertFalse(_is_test_account_email("test@example.org"))
		self.assertIn("shipper@clothshop.local", OFFICIAL_DEMO_USER_EMAILS)

	def test_timeline_stays_in_business_hours_and_before_latest(self):
		latest = datetime(2026, 12, 4, 14, 0)
		for days_ago in range(7):
			for count in range(1, 9):
				start = datetime(2026, 12, 4, 16, 30) - timedelta(days=days_ago)
				times = business_timeline(start, count, latest, seed=days_ago + count)
				self.assertEqual(len(times), count)
				self.assertEqual(times, sorted(times))
				self.assertLessEqual(times[-1], latest)
				if start + timedelta(hours=1) <= latest and times[0] == start:
					self.assertTrue(all(8 <= moment.hour < 21 for moment in times), times)

	def test_pos_opening_stock_matches_twelve_weeks_of_sales(self):
		stores = [{"name": f"Store {index}"} for index in range(3)]
		item_codes = [f"ITEM-{index}" for index in range(32)]
		quantities = _planned_pos_quantities(stores, item_codes)

		self.assertEqual(len(quantities), 3)
		self.assertEqual([sum(store.values()) for store in quantities.values()], [36, 36, 36])


class TestDemoProductImages(unittest.TestCase):
	def test_image_category_uses_product_names(self):
		for name, group, expected in (
			("Áo khoác bomber", "Áo khoác", "ao-khoac"),
			("Áo thun cotton basic", "Áo thun", "ao-thun"),
			("Áo sơ mi linen", "Áo sơ mi", "ao-so-mi"),
			("Quần jeans slim fit", "Quần dài", "quan-jean"),
			("Quần kaki ống đứng", "Quần dài", "quan-dai"),
			("Váy hoa nhí", "Váy đầm", "vay-dam"),
		):
			self.assertEqual(
				_product_image_category(SimpleNamespace(item_name=name, item_group=group)),
				expected,
			)

	def test_placeholder_files_are_valid_and_idempotent(self):
		with TemporaryDirectory() as directory:
			files_dir = Path(directory) / "public" / "files"
			with patch("omni_retail.setup.demo.frappe.get_site_path", return_value=str(files_dir)):
				images, created = _ensure_product_placeholder_files()
				_, created_again = _ensure_product_placeholder_files()

			self.assertEqual(created, len(_PRODUCT_IMAGE_SPECS))
			self.assertEqual(created_again, 0)
			corrupt_image = files_dir / Path(next(iter(images.values()))).name
			corrupt_image.write_text("invalid", encoding="utf-8")
			with patch("omni_retail.setup.demo.frappe.get_site_path", return_value=str(files_dir)):
				_, repaired = _ensure_product_placeholder_files()
			self.assertEqual(repaired, 1)
			for image_url in images.values():
				image_path = files_dir / Path(image_url).name
				content = image_path.read_text(encoding="utf-8")
				root = ElementTree.fromstring(content)
				self.assertEqual(root.tag, "{http://www.w3.org/2000/svg}svg")
