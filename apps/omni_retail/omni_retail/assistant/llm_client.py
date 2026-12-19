"""Gọi OpenRouter LLM với vòng lặp Tool Calling (thuần Python, dễ unit test)."""

import json

MAX_TOOL_ROUNDS = 3


def _default_post(url, headers, payload, timeout):
	import socket
	import requests
	import urllib3.util.connection as urllib3_cn

	orig_gai = urllib3_cn.allowed_gai_family
	urllib3_cn.allowed_gai_family = lambda: socket.AF_INET
	try:
		resp = requests.post(url, headers=headers, json=payload, timeout=timeout)
	finally:
		urllib3_cn.allowed_gai_family = orig_gai
	if resp.status_code >= 400:
		raise RuntimeError(f"OpenRouter HTTP {resp.status_code}: {resp.text[:300]}")
	data = resp.json()
	if data.get("error"):
		raise RuntimeError(f"OpenRouter error: {str(data['error'])[:300]}")
	return data


def _parse_tool_args(raw_args):
	if isinstance(raw_args, dict):
		return raw_args
	if not raw_args:
		return {}
	try:
		parsed = json.loads(raw_args)
		return parsed if isinstance(parsed, dict) else {}
	except ValueError:
		return {}


def run_chat_with_tools(
	messages,
	tools,
	tool_executor,
	api_key,
	model,
	base_url="https://openrouter.ai/api/v1",
	timeout=45,
	request_fn=None,
	max_rounds=MAX_TOOL_ROUNDS,
):
	"""Chạy hội thoại OpenRouter hỗ trợ function calling tối đa `max_rounds` vòng.

	Trả về dict:
	- reply: str
	- tools_used: list[str]
	- actions: list[dict] (gom từ các tool đã chạy, loại trùng)
	"""
	post = request_fn or _default_post
	url = base_url.rstrip("/") + "/chat/completions"
	headers = {
		"Authorization": f"Bearer {api_key}",
		"Content-Type": "application/json",
	}

	convo = list(messages)
	tools_used = []
	actions = []
	seen_actions = set()

	def collect_actions(new_actions):
		for act in new_actions or ():
			key = (
				act.get("label"),
				act.get("url") or "",
				tuple(act.get("route") or ()),
				json.dumps(act.get("filters") or {}, sort_keys=True),
			)
			if key not in seen_actions:
				seen_actions.add(key)
				actions.append(act)

	for _ in range(max_rounds + 1):
		payload = {
			"model": model,
			"messages": convo,
			"temperature": 0.1,
			"max_tokens": 1200,
		}
		# The portal keeps only text history between tool-assisted turns.
		if base_url.rstrip("/") == "https://api.deepseek.com":
			payload["thinking"] = {"type": "disabled"}
		if tools:
			payload["tools"] = tools
			payload["tool_choice"] = "auto"

		data = post(url, headers, payload, timeout)
		choice = (data.get("choices") or [{}])[0]
		msg = choice.get("message") or {}
		tool_calls = msg.get("tool_calls") or []

		if not tool_calls:
			reply = (msg.get("content") or "").strip()
			return {"reply": reply, "tools_used": tools_used, "actions": actions}

		# Lưu message assistant có tool_calls rồi chạy từng tool
		convo.append(
			{
				"role": "assistant",
				"content": msg.get("content") or "",
				"tool_calls": tool_calls,
			}
		)

		for tc in tool_calls:
			fn = tc.get("function") or {}
			tool_name = fn.get("name") or ""
			tool_args = _parse_tool_args(fn.get("arguments"))
			result = tool_executor(tool_name, tool_args) or {}
			if tool_name and tool_name not in tools_used:
				tools_used.append(tool_name)
			collect_actions(result.get("actions"))

			tool_payload = result.get("data", {})
			if isinstance(tool_payload, dict):
				tool_payload = dict(tool_payload)
				tool_payload.setdefault("_currency_unit", "VND (đồng — giữ nguyên số gốc, KHÔNG nhân 1.000)")
				if result.get("summary"):
					tool_payload.setdefault("_formatted_summary", result["summary"])

			convo.append(
				{
					"role": "tool",
					"tool_call_id": tc.get("id") or tool_name,
					"content": json.dumps(tool_payload, ensure_ascii=False, default=str),
				}
			)

	# Hết vòng tool mà model vẫn chưa chốt câu trả lời -> gọi lần cuối không truyền tools
	payload = {
		"model": model,
		"messages": convo,
		"temperature": 0.25,
		"max_tokens": 1200,
	}
	data = post(url, headers, payload, timeout)
	msg = ((data.get("choices") or [{}])[0]).get("message") or {}
	return {
		"reply": (msg.get("content") or "").strip(),
		"tools_used": tools_used,
		"actions": actions,
	}
