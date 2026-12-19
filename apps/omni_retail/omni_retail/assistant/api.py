"""Whitelisted API cho Trợ lý hướng dẫn bán hàng & kho (Hybrid + Tool Calling) trên ERPNext Desk."""

import json

import frappe
from frappe.utils import cint, now_datetime

from omni_retail.assistant.knowledge import (
	GUIDES,
	available_guides,
	build_system_prompt,
	can_access_scope,
	detect_fallback_tool,
	get_quick_prompts,
	match_guide,
	resolve_guide_actions,
	role_summary_labels,
	user_capabilities,
)
from omni_retail.assistant.llm_client import run_chat_with_tools
from omni_retail.assistant.tools import TOOL_LABELS, execute_tool, get_allowed_tool_schemas
from omni_retail.omni_retail.doctype.omni_retail_settings.omni_retail_settings import safe_get_password

RATE_LIMIT_PER_MIN = 30
MAX_HISTORY_MESSAGES = 8


def _require_desk_staff():
	user = frappe.session.user
	if not user or user == "Guest":
		frappe.throw("Vui lòng đăng nhập để sử dụng Trợ lý MODAURA.", frappe.PermissionError)
	roles = frappe.get_roles(user)
	caps = user_capabilities(roles)
	if not caps["is_staff"]:
		frappe.throw("Trợ lý này chỉ dành cho nhân viên nội bộ MODAURA.", frappe.PermissionError)
	return user, roles, caps


def _get_ai_config():
	s = frappe.get_single("Omni Retail Settings")
	api_key = safe_get_password(s, "openrouter_api_key") or frappe.conf.get("openrouter_api_key")
	return frappe._dict(
		ai_enabled=cint(s.ai_enabled),
		api_key=api_key,
		model=s.ai_model or frappe.conf.get("openrouter_model") or "deepseek/deepseek-chat",
		base_url=s.ai_base_url or "https://openrouter.ai/api/v1",
	)


def _check_rate_limit(user):
	cache = frappe.cache()
	key = f"omni_assistant:rl:{user}"
	count = cint(cache.get_value(key) or 0)
	if count >= RATE_LIMIT_PER_MIN:
		frappe.throw("Bạn đang gửi quá nhanh. Vui lòng thử lại sau ít phút.")
	cache.set_value(key, count + 1, expires_in_sec=60)


def _sanitize_history(raw_history):
	if not raw_history:
		return []
	if isinstance(raw_history, str):
		try:
			raw_history = json.loads(raw_history)
		except ValueError:
			return []
	if not isinstance(raw_history, list):
		return []
	out = []
	for item in raw_history[-MAX_HISTORY_MESSAGES:]:
		if not isinstance(item, dict):
			continue
		role = item.get("role")
		content = str(item.get("content") or "").strip()
		if role in ("user", "assistant") and content:
			out.append({"role": role, "content": content[:1500]})
	return out


def _tool_labels(tool_names):
	return [TOOL_LABELS.get(t, t) for t in tool_names if t]


@frappe.whitelist()
def get_assistant_context(route=""):
	"""Trả về ngữ cảnh khởi tạo cho Desk Assistant widget."""
	user = frappe.session.user
	if not user or user == "Guest":
		return {"enabled": False}
	roles = frappe.get_roles(user)
	caps = user_capabilities(roles)
	if not caps["is_staff"]:
		return {"enabled": False}

	cfg = _get_ai_config()
	user_name = frappe.get_cached_value("User", user, "full_name") or user
	return {
		"enabled": True,
		"ai_ready": bool(cfg.ai_enabled and cfg.api_key),
		"user_name": user_name,
		"role_labels": role_summary_labels(roles),
		"quick_prompts": get_quick_prompts(roles, route),
		"guides_menu": available_guides(roles),
	}


@frappe.whitelist()
def chat(message="", guide_id="", route="", history=None):
	"""Điểm vào Hybrid + Tool Calling cho Desk Assistant.

	1. Nếu có `guide_id`: trả hướng dẫn chuẩn ngay lập tức + kèm dữ liệu sống (nếu guide có `live_tool`).
	2. Nếu có `message` và AI sẵn sàng: chạy OpenRouter LLM + Tool Calling theo quyền user.
	3. Nếu AI chưa cấu hình hoặc lỗi: fallback về khớp hướng dẫn nhanh + gọi tool tra cứu trực tiếp.
	"""
	user, roles, caps = _require_desk_staff()
	_check_rate_limit(user)

	as_of = now_datetime().strftime("%d/%m/%Y %H:%M")

	# Nhánh 1: Người dùng bấm nút hướng dẫn chuẩn (0 tốn token LLM)
	guide_id = str(guide_id or "").strip()
	if guide_id:
		guide = GUIDES.get(guide_id)
		if not guide or not can_access_scope(guide["scope"], caps):
			frappe.throw("Hướng dẫn này không nằm trong phạm vi quyền của bạn.", frappe.PermissionError)
		reply = guide["reply"]
		actions = resolve_guide_actions(guide, roles)
		tools_used = []
		live_tool = guide.get("live_tool")
		if live_tool:
			live = execute_tool(live_tool, {}, roles)
			if live.get("summary"):
				reply = f"{reply}\n\n---\n**Tình hình thực tế hiện tại:**\n{live['summary']}"
				tools_used.append(live_tool)
		return {
			"reply": reply,
			"actions": actions,
			"tools_used": _tool_labels(tools_used),
			"mode": "guide",
			"as_of": as_of,
		}

	text = str(message or "").strip()
	if not text:
		frappe.throw("Vui lòng nhập câu hỏi.")
	if len(text) > 1500:
		text = text[:1500]

	# Nhánh 2: AI OpenRouter + Tool Calling
	cfg = _get_ai_config()
	if cfg.ai_enabled and cfg.api_key:
		user_name = frappe.get_cached_value("User", user, "full_name") or user
		system_prompt = build_system_prompt(roles, route=route, user_name=user_name)
		messages = [{"role": "system", "content": system_prompt}]
		messages.extend(_sanitize_history(history))
		messages.append({"role": "user", "content": text})
		tool_schemas = get_allowed_tool_schemas(roles)

		try:
			result = run_chat_with_tools(
				messages=messages,
				tools=tool_schemas,
				tool_executor=lambda name, args: execute_tool(name, args, roles),
				api_key=cfg.api_key,
				model=cfg.model,
				base_url=cfg.base_url,
			)
			if result.get("reply"):
				actions = list(result.get("actions") or [])
				# Bổ sung nút điều hướng từ guide liên quan nếu chưa có action nào
				if not actions:
					matched = match_guide(text, roles)
					if matched:
						actions = resolve_guide_actions(matched, roles)
				return {
					"reply": result["reply"],
					"actions": actions,
					"tools_used": _tool_labels(result.get("tools_used") or []),
					"mode": "ai",
					"as_of": as_of,
				}
		except Exception:
			frappe.log_error(title="omni_retail: lỗi gọi AI Desk Assistant")

	# Nhánh 3: Fallback thông minh (direct tool + rule-based guide)
	res = _fallback_response(text, roles, ai_configured=bool(cfg.ai_enabled and cfg.api_key), route=route)
	if isinstance(res, dict) and "as_of" not in res:
		res["as_of"] = as_of
	return res


def _fallback_response(text, roles, ai_configured=False, route=""):
	tool_name, tool_args = detect_fallback_tool(text, roles, route=route)
	if tool_name:
		res = execute_tool(tool_name, tool_args, roles)
		return {
			"reply": res.get("summary") or "Đã hoàn tất tra cứu dữ liệu.",
			"actions": res.get("actions") or [],
			"tools_used": _tool_labels([tool_name]),
			"mode": "fallback",
		}

	guide = match_guide(text, roles)
	if guide:
		reply = guide["reply"]
		tools_used = []
		if guide.get("live_tool"):
			live = execute_tool(guide["live_tool"], {}, roles)
			if live.get("summary"):
				reply = f"{reply}\n\n---\n**Tình hình thực tế hiện tại:**\n{live['summary']}"
				tools_used.append(guide["live_tool"])
		return {
			"reply": reply,
			"actions": resolve_guide_actions(guide, roles),
			"tools_used": _tool_labels(tools_used),
			"mode": "guide",
		}

	note = (
		"Hiện AI OpenRouter đang tạm gián đoạn."
		if ai_configured
		else "Chế độ AI tự do chưa được bật trong **Omni Retail Settings** (nhưng bạn vẫn dùng được đầy đủ hướng dẫn quy trình và tra cứu nhanh)."
	)
	return {
		"reply": (
			f"{note}\n\n"
			"Bạn có thể bấm các **nút gợi ý bên dưới** hoặc hỏi trực tiếp theo mẫu:\n"
			"- *\"Hướng dẫn bán hàng tại quầy POS\"*\n"
			"- *\"Hiện có bao nhiêu đơn chờ xác nhận?\"*\n"
			"- *\"Kiểm tra tồn kho áo thun\"*\n"
			"- *\"Hướng dẫn tạo kế hoạch mua hàng AI\"*\n"
			"- *\"Doanh thu hôm nay\"*"
		),
		"actions": [],
		"tools_used": [],
		"mode": "fallback",
	}
