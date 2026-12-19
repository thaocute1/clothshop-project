"""Unit test cho Desk Assistant (Hybrid + Tool Calling) — chạy độc lập không cần site.

Chạy: python -m unittest omni_retail.tests.test_assistant (trong thư mục apps/omni_retail)
"""

import json
import unittest

from omni_retail.assistant.knowledge import (
	GUIDES,
	available_guides,
	build_system_prompt,
	detect_fallback_tool,
	get_quick_prompts,
	match_guide,
	portal_action,
	resolve_guide_actions,
	role_summary_labels,
	user_capabilities,
)
from omni_retail.assistant.llm_client import run_chat_with_tools
from omni_retail.constants import (
	ROLE_SALES_STAFF,
	ROLE_SHIPPER,
	ROLE_STORE_MANAGER,
	ROLE_WAREHOUSE_MANAGER,
)


class TestAssistantRolesAndGuides(unittest.TestCase):
	def test_sales_staff_sees_sales_guides_not_warehouse_or_cod(self):
		roles = [ROLE_SALES_STAFF]
		caps = user_capabilities(roles)
		self.assertTrue(caps["is_staff"])
		self.assertTrue(caps["sales"])
		self.assertFalse(caps["warehouse"])
		self.assertFalse(caps["manager"])

		guide_ids = {g["id"] for g in available_guides(roles)}
		self.assertIn("pos_selling", guide_ids)
		self.assertIn("online_order_processing", guide_ids)
		self.assertNotIn("purchase_plan", guide_ids)
		self.assertNotIn("cod_remittance", guide_ids)

	def test_warehouse_manager_sees_warehouse_guides_not_pos(self):
		roles = [ROLE_WAREHOUSE_MANAGER]
		guide_ids = {g["id"] for g in available_guides(roles)}
		self.assertIn("purchase_plan", guide_ids)
		self.assertIn("transfer_plan", guide_ids)
		self.assertIn("stock_check", guide_ids)
		self.assertNotIn("pos_selling", guide_ids)
		self.assertNotIn("cod_remittance", guide_ids)

	def test_portal_shipper_or_customer_is_not_staff(self):
		self.assertFalse(user_capabilities([ROLE_SHIPPER])["is_staff"])
		self.assertFalse(user_capabilities(["Customer"])["is_staff"])

	def test_role_summary_labels(self):
		self.assertEqual(role_summary_labels(["System Manager"]), ["Quản trị hệ thống"])
		self.assertEqual(role_summary_labels([ROLE_STORE_MANAGER]), [ROLE_STORE_MANAGER])

	def test_quick_prompts_adapt_to_route(self):
		pos_prompts = get_quick_prompts([ROLE_SALES_STAFF], route="point-of-sale")
		self.assertEqual(pos_prompts[0].get("guide_id"), "pos_selling")

		pp_prompts = get_quick_prompts([ROLE_WAREHOUSE_MANAGER], route="List/Purchase Plan")
		self.assertEqual(pp_prompts[0].get("guide_id"), "purchase_plan")

	def test_match_guide_respects_role_scope(self):
		self.assertEqual(match_guide("Hướng dẫn bán hàng tại quầy POS", [ROLE_SALES_STAFF])["id"], "pos_selling")
		self.assertIsNone(match_guide("Hướng dẫn tạo kế hoạch mua hàng AI", [ROLE_SALES_STAFF]))
		self.assertEqual(
			match_guide("Hướng dẫn tạo kế hoạch mua hàng AI", [ROLE_WAREHOUSE_MANAGER])["id"], "purchase_plan"
		)

	def test_detect_fallback_tool(self):
		tool, args = detect_fallback_tool("Kiểm tra đơn SAL-ORD-2026-00012 giúp tôi", [ROLE_SALES_STAFF])
		self.assertEqual(tool, "lookup_sales_order")
		self.assertEqual(args, {"order_name": "SAL-ORD-2026-00012"})

		tool, args = detect_fallback_tool("Kiểm tra tồn kho áo thun trắng", [ROLE_WAREHOUSE_MANAGER])
		self.assertEqual(tool, "check_item_stock")
		self.assertIn("ao thun trang", args["query"])

		tool, _ = detect_fallback_tool("Có bao nhiêu đơn chờ xác nhận?", [ROLE_SALES_STAFF])
		self.assertEqual(tool, "get_online_order_summary")

		tool, _ = detect_fallback_tool("Có bao nhiêu đơn COD chưa đối soát?", [ROLE_SALES_STAFF])
		self.assertIsNone(tool)
		tool, _ = detect_fallback_tool("Có bao nhiêu đơn COD chưa đối soát?", [ROLE_STORE_MANAGER])
		self.assertEqual(tool, "get_cod_pending_remittance")

	def test_system_prompt_filters_by_role(self):
		prompt_wh = build_system_prompt([ROLE_WAREHOUSE_MANAGER], route="List/Purchase Plan", user_name="Lê Thị Kho")
		self.assertIn("Purchase Plan", prompt_wh)
		self.assertNotIn("POS Opening Entry", prompt_wh)

	def test_boris_guide_and_new_fallback_tools_respect_rbac(self):
		# BORIS guide chỉ dành cho sales/manager, không hiện cho kho
		self.assertIn("boris_return", {g["id"] for g in available_guides([ROLE_SALES_STAFF])})
		self.assertNotIn("boris_return", {g["id"] for g in available_guides([ROLE_WAREHOUSE_MANAGER])})

		# Doanh thu theo chi nhánh & khoảng ngày
		tool, args = detect_fallback_tool("doanh thu cửa hàng quận 1 hôm nay", [ROLE_SALES_STAFF])
		self.assertEqual(tool, "get_sales_analytics")
		self.assertEqual(args, {"period": "today", "store": "Quận 1"})

		tool, args = detect_fallback_tool("doanh thu 7 ngày qua tại Hải Châu", [ROLE_STORE_MANAGER])
		self.assertEqual(tool, "get_sales_analytics")
		self.assertEqual(args, {"period": "7_days", "store": "Hải Châu"})

		# Nhận diện chứng từ từ route đang mở
		tool, args = detect_fallback_tool(
			"đơn này đang ở trạng thái nào?", [ROLE_SALES_STAFF], route="Form/Sales Order/SAL-ORD-2026-00005"
		)
		self.assertEqual(tool, "lookup_sales_order")
		self.assertEqual(args, {"order_name": "SAL-ORD-2026-00005"})

		# Shipper COD limit chỉ dành cho manager
		tool, _ = detect_fallback_tool("shipper nào gần chạm trần cod?", [ROLE_SALES_STAFF])
		self.assertIsNone(tool)
		tool, _ = detect_fallback_tool("shipper nào gần chạm trần cod?", [ROLE_WAREHOUSE_MANAGER])
		self.assertIsNone(tool)
		tool, _ = detect_fallback_tool("shipper nào gần chạm trần cod?", [ROLE_STORE_MANAGER])
		self.assertEqual(tool, "get_shipper_cod_limits")

		# BORIS & Khuyến mãi chỉ dành cho sales/manager, chặn kho
		tool, _ = detect_fallback_tool("có đơn trả hàng boris nào không?", [ROLE_WAREHOUSE_MANAGER])
		self.assertIsNone(tool)
		tool, _ = detect_fallback_tool("có đơn trả hàng boris nào không?", [ROLE_SALES_STAFF])
		self.assertEqual(tool, "get_return_requests_status")

		tool, _ = detect_fallback_tool("đang có mã coupon khuyến mãi nào?", [ROLE_WAREHOUSE_MANAGER])
		self.assertIsNone(tool)
		tool, _ = detect_fallback_tool("đang có mã coupon khuyến mãi nào?", [ROLE_SALES_STAFF])
		self.assertEqual(tool, "get_active_promotions")

		# Daily briefing & bán chạy
		tool, _ = detect_fallback_tool("hôm nay cần làm gì?", [ROLE_WAREHOUSE_MANAGER])
		self.assertEqual(tool, "get_daily_briefing")
		tool, args = detect_fallback_tool("sản phẩm bán chạy ở quận 1", [ROLE_SALES_STAFF])
		self.assertEqual(tool, "get_top_selling_and_low_stock")
		self.assertEqual(args, {"store": "Quận 1"})

	def test_system_prompt_includes_open_form_hint(self):
		prompt = build_system_prompt(
			[ROLE_SALES_STAFF], route="Form/Sales Order/SAL-ORD-2026-00001", user_name="Phạm Thu Bán"
		)
		self.assertIn("SAL-ORD-2026-00001", prompt)

	def test_portal_routes_prefer_new_urls_and_respect_roles(self):
		# Manager/Admin nhận đường dẫn /boss#...
		self.assertEqual(portal_action("dashboard", [ROLE_STORE_MANAGER])["url"], "/boss#dashboard")
		self.assertEqual(portal_action("branches", [ROLE_STORE_MANAGER])["url"], "/boss#branches")
		self.assertEqual(portal_action("replenishment", ["System Manager"])["url"], "/boss#replenishment")
		self.assertEqual(portal_action("delivery", [ROLE_STORE_MANAGER])["url"], "/boss#delivery")
		self.assertEqual(portal_action("system", ["System Manager"])["url"], "/boss#system")

		# Quản lý kho không vào được /boss -> nhận /warehouse-hub#...
		self.assertEqual(portal_action("dashboard", [ROLE_WAREHOUSE_MANAGER])["url"], "/warehouse-hub#overview")
		self.assertEqual(portal_action("replenishment", [ROLE_WAREHOUSE_MANAGER])["url"], "/warehouse-hub#step-1")
		self.assertEqual(portal_action("transfer", [ROLE_WAREHOUSE_MANAGER])["url"], "/warehouse-hub#step-3")

		# Nhân viên bán hàng -> nhận /sales-dashboard và /pos-hub#...
		self.assertEqual(portal_action("dashboard", [ROLE_SALES_STAFF])["url"], "/sales-dashboard")
		self.assertEqual(portal_action("pos", [ROLE_SALES_STAFF])["url"], "/pos-hub#quick_pos")
		self.assertEqual(portal_action("boris", [ROLE_SALES_STAFF])["url"], "/pos-hub#boris")

		# Không còn guide nào trỏ về đường dẫn cũ /app/omni-dashboard hoặc bug /#replenishment
		for g in GUIDES.values():
			self.assertNotIn("/app/omni-dashboard", g["reply"])
			for act in resolve_guide_actions(g, ["System Manager"]):
				self.assertNotEqual(act.get("url"), "/#replenishment")
				self.assertNotEqual(act.get("route"), ["omni-dashboard"])
				self.assertNotEqual(act.get("route"), ["boss"])

		# System prompt ưu tiên đường dẫn mới cho Manager và fallback /app/... cho mục chưa có
		mgr_prompt = build_system_prompt([ROLE_STORE_MANAGER], route="boss", user_name="Quản lý")
		self.assertIn("/boss#dashboard", mgr_prompt)
		self.assertIn("/boss#branches", mgr_prompt)
		self.assertIn("/app/pricing-rule", mgr_prompt)
		self.assertNotIn("luôn dùng đường dẫn tương đối bắt đầu bằng `/app/...`", mgr_prompt)

	def test_action_dedup_considers_url(self):
		calls = []

		def fake_post(url, headers, payload, timeout):
			calls.append(payload)
			if len(calls) == 1:
				return {
					"choices": [
						{
							"message": {
								"content": "",
								"tool_calls": [
									{
										"id": "call_u",
										"type": "function",
										"function": {"name": "get_sales_analytics", "arguments": "{}"},
									}
								],
							}
						}
					]
				}
			return {"choices": [{"message": {"content": "OK"}}]}

		def fake_exec(name, args):
			return {
				"data": {},
				"actions": [
					{"label": "Mở Dashboard Quản trị", "url": "/boss#dashboard"},
					{"label": "Mở Dashboard Quản trị", "url": "/boss#dashboard"},
					{"label": "Mở Dashboard Quản trị", "url": "/boss#finance"},
				],
			}

		res = run_chat_with_tools(
			messages=[{"role": "user", "content": "doanh thu"}],
			tools=[{"type": "function", "function": {"name": "get_sales_analytics"}}],
			tool_executor=fake_exec,
			api_key="k",
			model="m",
			request_fn=fake_post,
		)
		self.assertEqual(len(res["actions"]), 2)
		self.assertEqual([a["url"] for a in res["actions"]], ["/boss#dashboard", "/boss#finance"])


class TestLLMToolCallingLoop(unittest.TestCase):
	def test_direct_text_reply_without_tools(self):
		def fake_post(url, headers, payload, timeout):
			return {"choices": [{"message": {"content": "Xin chào, bạn có thể mở ca POS trước."}}]}

		res = run_chat_with_tools(
			messages=[{"role": "user", "content": "chào"}],
			tools=[],
			tool_executor=lambda name, args: {},
			api_key="test-key",
			model="deepseek/deepseek-chat",
			request_fn=fake_post,
		)
		self.assertEqual(res["reply"], "Xin chào, bạn có thể mở ca POS trước.")
		self.assertEqual(res["tools_used"], [])
		self.assertEqual(res["actions"], [])

	def test_single_tool_call_and_action_dedup(self):
		calls = []

		def fake_post(url, headers, payload, timeout):
			calls.append(payload)
			if len(calls) == 1:
				return {
					"choices": [
						{
							"message": {
								"content": "",
								"tool_calls": [
									{
										"id": "call_1",
										"type": "function",
										"function": {
											"name": "get_online_order_summary",
											"arguments": "{}",
										},
									}
								],
							}
						}
					]
				}
			return {
				"choices": [
					{"message": {"content": "Hiện có 3 đơn đang chờ xác nhận."}}
				]
			}

		def fake_exec(name, args):
			self.assertEqual(name, "get_online_order_summary")
			return {
				"data": {"counts": {"Chờ xác nhận": 3}},
				"actions": [
					{"label": "Mở đơn chờ xác nhận", "route": ["List", "Sales Order", "List"]},
					{"label": "Mở đơn chờ xác nhận", "route": ["List", "Sales Order", "List"]},
				],
			}

		res = run_chat_with_tools(
			messages=[{"role": "user", "content": "Có bao nhiêu đơn chờ xác nhận?"}],
			tools=[{"type": "function", "function": {"name": "get_online_order_summary"}}],
			tool_executor=fake_exec,
			api_key="test-key",
			model="deepseek/deepseek-chat",
			request_fn=fake_post,
		)
		self.assertEqual(len(calls), 2)
		self.assertEqual(res["reply"], "Hiện có 3 đơn đang chờ xác nhận.")
		self.assertEqual(res["tools_used"], ["get_online_order_summary"])
		self.assertEqual(len(res["actions"]), 1)
		# Verify tool message was appended to conversation
		tool_msgs = [m for m in calls[1]["messages"] if m.get("role") == "tool"]
		self.assertEqual(len(tool_msgs), 1)
		self.assertEqual(json.loads(tool_msgs[0]["content"])["counts"]["Chờ xác nhận"], 3)

	def test_safe_get_password_suppresses_spurious_message_log(self):
		import frappe
		from omni_retail.omni_retail.doctype.omni_retail_settings.omni_retail_settings import safe_get_password

		prev_log = getattr(frappe.local, "message_log", None)
		try:
			frappe.local.message_log = [{"message": "existing"}]

			class BadDoc:
				def get_password(self, fieldname, raise_exception=True):
					frappe.local.message_log.append({"message": "Encryption key is invalid!"})
					return None

			self.assertIsNone(safe_get_password(BadDoc(), "openrouter_api_key"))
			self.assertEqual(frappe.local.message_log, [{"message": "existing"}])

			class GoodDoc:
				def get_password(self, fieldname, raise_exception=True):
					return "sk-test-123"

			self.assertEqual(safe_get_password(GoodDoc(), "openrouter_api_key"), "sk-test-123")
			self.assertEqual(frappe.local.message_log, [{"message": "existing"}])
		finally:
			if prev_log is None and hasattr(frappe.local, "message_log"):
				delattr(frappe.local, "message_log")
			else:
				frappe.local.message_log = prev_log


if __name__ == "__main__":
	unittest.main()
