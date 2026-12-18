"""Kiểm thử tích hợp cho các Portal Zero-ERP (/boss, /warehouse-hub) và khóa điều hướng Desk."""

from uuid import uuid4

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, flt, nowdate

from omni_retail.boss_hub import (
	boss_approve_purchase_plan,
	boss_assign_order,
	get_boss_overview,
)
from omni_retail.constants import (
	DELIVERY_HOME,
	PAY_COD,
	PENDING,
	ROLE_SALES_STAFF,
	ROLE_SHIPPER,
	ROLE_STORE_MANAGER,
	ROLE_WAREHOUSE_MANAGER,
)
from omni_retail.guest_redirect import desk_redirect_target
from omni_retail.warehouse_hub import (
	cancel_warehouse_receipt,
	confirm_warehouse_receipt,
	execute_store_transfer,
	get_receivable_orders,
	get_reorder_suggestions,
	get_store_allocation_matrix,
	submit_purchase_proposal,
)


class TestZeroERPPortals(FrappeTestCase):
	def setUp(self):
		self.prev_user = frappe.session.user

	def tearDown(self):
		frappe.set_user(self.prev_user)

	def test_warehouse_receipt_uses_po_line_identity_and_replays_a_request(self):
		frappe.set_user("kho@clothshop.local")
		data = get_receivable_orders()
		warehouse = data["warehouse"]
		supplier = data["suppliers"][0]["name"]
		code = self._find_batch_stock_item(warehouse)
		stock_uom, min_order_qty = frappe.db.get_value("Item", code, ["stock_uom", "min_order_qty"])
		qty = max(10, flt(min_order_qty))
		po = frappe.get_doc({
			"doctype": "Purchase Order", "supplier": supplier, "set_warehouse": warehouse,
			"company": frappe.db.get_value("Warehouse", warehouse, "company"),
			"transaction_date": nowdate(), "schedule_date": add_days(nowdate(), 1),
			"items": [{
				"item_code": code, "qty": qty, "rate": 100000, "uom": stock_uom,
				"warehouse": warehouse, "schedule_date": add_days(nowdate(), i),
			} for i in (1, 2)],
		}).insert().submit()
		bin_filters = {"item_code": code, "warehouse": warehouse}
		previous = flt(frappe.db.get_value("Bin", bin_filters, "actual_qty"))
		items = [{"purchase_order_item": row.name, "item_code": code, "qty": received}
			for row, received in zip(po.items, (1, 3))]
		request = {"purchase_order": po.name, "items": items, "request_id": str(uuid4())}

		result = confirm_warehouse_receipt(**request)
		self.assertEqual([line["qty"] for line in result["batches"]], [1, 3])
		self.assertEqual(len({line["batch_no"] for line in result["batches"]}), 2)
		self.assertEqual([row.received_qty for row in po.reload().items], [1, 3])
		self.assertEqual(confirm_warehouse_receipt(**request)["name"], result["name"])
		self.assertEqual(flt(frappe.db.get_value("Bin", bin_filters, "actual_qty")), previous + 4)

		with self.assertRaises(frappe.DoesNotExistError):
			confirm_warehouse_receipt(purchase_order=f"missing-{uuid4()}", supplier=supplier,
				items=[{"item_code": code, "qty": 1, "rate": 100000}], request_id=str(uuid4()))
		self.assertEqual(cancel_warehouse_receipt(result["name"], "QA")["docstatus"], 2)
		replay = confirm_warehouse_receipt(**request)
		self.assertEqual(replay["docstatus"], 2)
		self.assertEqual([row["batch_nos"] for row in replay["batches"]],
			[row["batch_nos"] for row in result["batches"]])
		self.assertEqual(flt(frappe.db.get_value("Bin", bin_filters, "actual_qty")), previous)

	def _find_batch_stock_item(self, warehouse, min_qty=2):
		row = frappe.db.sql(
			"""
			SELECT b.item_code
			FROM `tabBin` b
			INNER JOIN `tabItem` i ON i.name = b.item_code
			WHERE b.warehouse = %s AND i.disabled = 0 AND i.has_variants = 0
				AND i.is_stock_item = 1 AND i.has_batch_no = 1
				AND (b.actual_qty - b.reserved_qty) >= %s
			LIMIT 1
			""",
			(warehouse, min_qty),
			as_dict=True,
		)
		self.assertTrue(row, f"Cần ít nhất 1 SKU có lô & tồn >= {min_qty} tại {warehouse}")
		return row[0].item_code

	def _make_online_order(self, warehouse, item_code, qty=1):
		company = frappe.db.get_value("Warehouse", warehouse, "company")
		customer = frappe.db.get_value("Customer", {"disabled": 0}, "name")
		so = frappe.get_doc(
			{
				"doctype": "Sales Order",
				"customer": customer,
				"company": company,
				"transaction_date": nowdate(),
				"delivery_date": add_days(nowdate(), 2),
				"omni_is_online": 1,
				"omni_status": PENDING,
				"omni_delivery_method": DELIVERY_HOME,
				"omni_payment_method": PAY_COD,
				"set_warehouse": warehouse,
				"reserve_stock": 0,
				"items": [
					{
						"item_code": item_code,
						"qty": qty,
						"warehouse": warehouse,
						"delivery_date": add_days(nowdate(), 2),
					}
				],
			}
		)
		so.flags.ignore_permissions = True
		so.insert()
		so.submit()
		return so

	def test_desk_redirect_for_operational_roles_only(self):
		self.assertEqual(
			desk_redirect_target("/app", "quanly@clothshop.local", [ROLE_STORE_MANAGER]),
			"/boss",
		)
		self.assertEqual(
			desk_redirect_target("/app/sales-order", "kho@clothshop.local", [ROLE_WAREHOUSE_MANAGER]),
			"/warehouse-hub",
		)
		self.assertEqual(
			desk_redirect_target("/app/pos-invoice", "banhang@clothshop.local", [ROLE_SALES_STAFF]),
			"/pos-hub",
		)
		self.assertEqual(
			desk_redirect_target("/app/omni-dashboard", "shipper@clothshop.local", [ROLE_SHIPPER]),
			"/shipper",
		)
		self.assertIsNone(desk_redirect_target("/app", "Administrator", ["System Manager"]))
		self.assertIsNone(desk_redirect_target("/app/omni-dashboard", "it@clothshop.local", ["System Manager"]))
		self.assertIsNone(desk_redirect_target("/boss", "quanly@clothshop.local", [ROLE_STORE_MANAGER]))

	def test_warehouse_flow_proposal_receipt_and_transfer(self):
		frappe.set_user("kho@clothshop.local")

		# 1. Bước 1: Chỉ hiển thị gợi ý có suggested_qty > 0
		sug_res = get_reorder_suggestions()
		self.assertIn("suggestions", sug_res)
		for row in sug_res["suggestions"]:
			self.assertGreater(flt(row.get("suggested_qty")), 0)

		central = frappe.db.get_single_value("Omni Retail Settings", "central_warehouse")
		item_code = self._find_batch_stock_item(central, min_qty=2)
		supplier = frappe.db.get_value("Supplier", {"disabled": 0}, "name")

		# Tạo đề xuất nhập hàng
		proposal = submit_purchase_proposal(
			items=[{"item_code": item_code, "qty": 5}],
			title="Test Đề xuất Zero-ERP",
		)
		self.assertEqual(proposal["status"], "Chờ duyệt")
		self.assertTrue(frappe.db.exists("Purchase Plan", proposal["name"]))

		# 2. Bước 2: Nhập kho trực tiếp tạo Purchase Receipt + Batch ngầm
		before_central = flt(frappe.db.get_value("Bin", {"item_code": item_code, "warehouse": central}, "actual_qty"))
		receipt = confirm_warehouse_receipt(
			supplier=supplier,
			supplier_lot="LOT-TEST-01",
			items=[{"item_code": item_code, "qty": 4, "rate": 120000}],
			note="Test nhập kho Zero-ERP",
		)
		self.assertTrue(frappe.db.exists("Purchase Receipt", receipt["name"]))
		self.assertEqual(flt(receipt["total_qty"]), 4.0)
		self.assertTrue(receipt["batches"][0]["batch_no"])
		after_central = flt(frappe.db.get_value("Bin", {"item_code": item_code, "warehouse": central}, "actual_qty"))
		self.assertAlmostEqual(after_central - before_central, 4.0, places=3)

		# 3. Bước 3: Ma trận chia hàng & Xuất chuyển kho
		matrix = get_store_allocation_matrix()
		self.assertGreaterEqual(len(matrix["stores"]), 1)
		target_store = matrix["stores"][0]
		before_store = flt(
			frappe.db.get_value("Bin", {"item_code": item_code, "warehouse": target_store["warehouse"]}, "actual_qty")
		)
		allocations = [{"item_code": item_code, "store_name": target_store["store_name"], "qty": 2}]
		transfer = execute_store_transfer(
			allocations=allocations,
			note="Test xuất chuyển chi nhánh",
		)
		self.assertTrue(frappe.db.exists("Stock Entry", transfer["name"]))
		self.assertTrue(frappe.db.exists("Transfer Plan", transfer["transfer_plan"]))
		self.assertEqual(flt(transfer["total_qty"]), 2.0)
		after_store = flt(
			frappe.db.get_value("Bin", {"item_code": item_code, "warehouse": target_store["warehouse"]}, "actual_qty")
		)
		self.assertAlmostEqual(after_store - before_store, 2.0, places=3)

	def test_boss_overview_approve_plan_and_assign_order(self):
		# Quản lý kho gửi đề xuất
		frappe.set_user("kho@clothshop.local")
		store = frappe.get_all(
			"Retail Store",
			filters={"is_active": 1},
			fields=["name", "warehouse"],
			limit=1,
		)[0]
		item_code = self._find_batch_stock_item(store.warehouse, min_qty=1)
		moq = max(10.0, flt(frappe.db.get_value("Item", item_code, "min_order_qty")))
		proposal = submit_purchase_proposal(
			items=[{"item_code": item_code, "qty": moq}],
			title="Test Sếp duyệt Zero-ERP",
		)

		# Tạo đơn online chờ chia
		frappe.set_user("Administrator")
		so = self._make_online_order(store.warehouse, item_code, qty=1)

		# Đăng nhập Sếp (quanly)
		frappe.set_user("quanly@clothshop.local")
		overview = get_boss_overview()
		self.assertIn("kpis", overview)
		self.assertIn("dispatch_orders", overview)
		self.assertIn("purchase_plans", overview)
		self.assertIn("daily_reconciliation", overview)
		self.assertIn("revenue_7d", overview)
		self.assertIn("store_comparison", overview)

		# Sếp bấm duyệt phiếu nhập hàng -> sinh Purchase Order
		res_plan = boss_approve_purchase_plan(proposal["name"])
		self.assertEqual(res_plan["status"], "Đã tạo PO")
		self.assertTrue(res_plan["created_orders"])
		for po_name in res_plan["created_orders"]:
			self.assertTrue(frappe.db.exists("Purchase Order", po_name))

		# Sếp bấm 1-click chia đơn về chi nhánh
		boss_assign_order(so.name, store.name, routing_reason="Test Boss Zero-ERP")
		so.reload()
		self.assertEqual(so.omni_assigned_store, store.name)

	def test_portal_rbac_blocks_unauthorized_roles(self):
		frappe.set_user("banhang@clothshop.local")
		with self.assertRaises(frappe.PermissionError):
			get_boss_overview()
		with self.assertRaises(frappe.PermissionError):
			get_reorder_suggestions()

		frappe.set_user("kho@clothshop.local")
		with self.assertRaises(frappe.PermissionError):
			get_boss_overview()

	def test_slotted_login_manager_session_creation_and_home_page_enforcement(self):
		from omni_retail.permissions import enforce_login_home_page, on_session_creation

		class SlottedLoginManager:
			__slots__ = ("user",)

			def __init__(self, user):
				self.user = user

			def set_user_info(self):
				frappe.local.response["message"] = "Logged In"
				frappe.local.response["home_page"] = "/app"

		cases = [
			("quanly@clothshop.local", "/boss", "Logged In"),
			("kho@clothshop.local", "/warehouse-hub", "Logged In"),
			("banhang@clothshop.local", "/pos-hub", "Logged In"),
			("shipper@clothshop.local", "/shipper", "No App"),
			("Administrator", "/boss", "Logged In"),
		]
		prev_flags = getattr(frappe.flags, "omni_login_home_page", None)
		prev_resp = dict(getattr(frappe.local, "response", {}) or {})
		try:
			for user_email, expected_home, msg in cases:
				frappe.flags.omni_login_home_page = None
				frappe.local.response = frappe._dict()
				lm = SlottedLoginManager(user_email)
				on_session_creation(lm)
				frappe.local.response["message"] = msg
				frappe.local.response["home_page"] = "/app"
				enforce_login_home_page()
				self.assertEqual(frappe.local.response.get("home_page"), expected_home)
				if msg == "No App":
					self.assertEqual(frappe.local.response.get("redirect_to"), expected_home)
		finally:
			frappe.flags.omni_login_home_page = prev_flags
			frappe.local.response = frappe._dict(prev_resp)

	def test_before_request_enforces_desk_lock_for_operational_roles(self):
		from types import SimpleNamespace
		from werkzeug.exceptions import HTTPException
		from omni_retail.permissions import enforce_operational_desk_lock

		prev_req = getattr(frappe.local, "request", None)
		try:
			cases = [
				("quanly@clothshop.local", "/app", "/boss"),
				("kho@clothshop.local", "/app/home", "/warehouse-hub"),
				("banhang@clothshop.local", "/app/pos-invoice", "/pos-hub"),
				("shipper@clothshop.local", "/app", "/shipper"),
			]
			for user_email, req_path, expected_loc in cases:
				frappe.set_user(user_email)
				frappe.local.request = SimpleNamespace(method="GET", path=req_path)
				with self.assertRaises(HTTPException) as ctx:
					enforce_operational_desk_lock()
				resp = ctx.exception.get_response({})
				self.assertEqual(resp.status_code, 302)
				self.assertEqual(resp.headers.get("Location"), expected_loc)

			# Administrator không bị chặn khỏi /app
			frappe.set_user("Administrator")
			frappe.local.request = SimpleNamespace(method="GET", path="/app/home")
			enforce_operational_desk_lock()

			# POST /app hoặc GET non-/app không bị chặn
			frappe.set_user("quanly@clothshop.local")
			frappe.local.request = SimpleNamespace(method="POST", path="/app")
			enforce_operational_desk_lock()
			frappe.local.request = SimpleNamespace(method="GET", path="/boss")
			enforce_operational_desk_lock()
		finally:
			frappe.local.request = prev_req

	def test_admin_and_system_manager_login_to_boss_with_desk_access(self):
		from omni_retail.permissions import resolve_home_page_for_roles

		self.assertEqual(resolve_home_page_for_roles("Administrator", ["System Manager"]), "/boss")
		self.assertEqual(resolve_home_page_for_roles("it@clothshop.local", ["System Manager"]), "/boss")
		self.assertIsNone(desk_redirect_target("/app", "Administrator", ["System Manager"]))
		self.assertIsNone(desk_redirect_target("/app", "it@clothshop.local", ["System Manager"]))

	def test_kho_warehouse_overview_matches_administrator(self):
		from omni_retail.warehouse_hub import get_warehouse_overview

		frappe.set_user("Administrator")
		admin_ov = get_warehouse_overview()
		frappe.set_user("kho@clothshop.local")
		kho_ov = get_warehouse_overview()
		self.assertEqual(kho_ov["counts"], admin_ov["counts"])

	def test_banhang_pos_permissions_and_apis(self):
		from omni_retail import pos, pos_hub

		frappe.set_user("banhang@clothshop.local")
		self.assertTrue(frappe.has_permission("Return Request", "create"))
		self.assertTrue(frappe.has_permission("Sales Order", "create"))
		self.assertTrue(frappe.has_permission("POS Invoice", "submit"))
		self.assertTrue(frappe.has_permission("POS Opening Entry", "submit"))
		self.assertTrue(frappe.has_permission("POS Closing Entry", "submit"))

		ctx = pos_hub.get_pos_hub_context()
		self.assertTrue(ctx.get("pos_profile"))
		self.assertTrue(ctx.get("warehouse"))
		catalog = pos_hub.get_pos_catalog()
		self.assertGreater(len(catalog), 0)
		pos_hub.search_bopis_orders()
		pos_hub.search_boris_orders()
		pos_hub.get_shift_closing_summary()
		pos.get_pos_transfer_qr(0)
		pos.check_pos_payos_status("")
		pos.lookup_pos_customer_by_phone("0901234567")

	def test_warehouse_mr_fulfillment_batch_audit_and_returns(self):
		from omni_retail.role_dashboards import create_store_replenishment_request
		from omni_retail.warehouse_hub import (
			fulfill_material_request,
			get_stock_audit_items,
			get_store_allocation_matrix,
			get_warehouse_returns,
			warehouse_quick_stock_audit,
		)

		central = frappe.db.get_single_value("Omni Retail Settings", "central_warehouse")
		item_code = self._find_batch_stock_item(central, min_qty=3)

		# 1. Quản lý chi nhánh tạo Material Request gửi Kho tổng
		frappe.set_user("quanly@clothshop.local")
		mr = create_store_replenishment_request(
			"ClothShop Quận 1", items=[{"item_code": item_code, "qty": 1}], note="Test YC bổ sung Q1"
		)

		# 2. Quản lý kho thấy yêu cầu trên ma trận & xuất chuyển 1-click
		frappe.set_user("kho@clothshop.local")
		matrix = get_store_allocation_matrix()
		mr_names = [m["name"] for m in matrix.get("material_requests") or []]
		self.assertIn(mr["name"], mr_names)

		res_fulfill = fulfill_material_request(mr["name"])
		self.assertTrue(frappe.db.exists("Stock Entry", res_fulfill["name"]))
		self.assertEqual(flt(frappe.db.get_value("Material Request", mr["name"], "per_ordered")), 100.0)

		# 3. Kiểm kê kho tăng rồi giảm (hỗ trợ lô FIFO)
		audit_list = get_stock_audit_items(warehouse=central, search=item_code)
		self.assertTrue(any(r["item_code"] == item_code for r in audit_list["rows"]))
		cur_qty = flt(frappe.db.get_value("Bin", {"item_code": item_code, "warehouse": central}, "actual_qty"))
		res_up = warehouse_quick_stock_audit(central, item_code, cur_qty + 1, reason="Kiểm kê test tăng")
		self.assertTrue(res_up["changed"])
		self.assertAlmostEqual(res_up["actual_qty"], cur_qty + 1, places=3)

		res_down = warehouse_quick_stock_audit(central, item_code, cur_qty, reason="Kiểm kê test giảm FIFO")
		self.assertTrue(res_down["changed"])
		self.assertAlmostEqual(res_down["actual_qty"], cur_qty, places=3)

		# 4. API hàng hoàn trả về kho hoạt động đúng quyền
		ret_data = get_warehouse_returns()
		self.assertIn("pending", ret_data)
		self.assertIn("recent", ret_data)
