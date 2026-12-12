import frappe
from frappe.utils import add_days, cint, getdate, nowdate

from omni_retail.constants import ROLE_WAREHOUSE_MANAGER


def scheduled_run():
	"""Chạy hằng ngày bởi scheduler; quyết định có lập kế hoạch hay không theo cấu hình."""
	schedule = frappe.db.get_single_value("Omni Retail Settings", "schedule") or ""
	if schedule.startswith("Tắt"):
		return
	if schedule.startswith("Hằng tuần") and getdate().weekday() != 0:
		return
	frappe.enqueue(
		"omni_retail.forecasting.tasks.run_job", queue="long", timeout=3600, triggered_by="Lịch tự động"
	)


def run_job(triggered_by=None, notify_user=None, forecast_from=None, forecast_to=None, use_ai=True, plan_name=None):
	from omni_retail.forecasting import planner

	err_msg = None
	try:
		name = planner.run(
			triggered_by=triggered_by,
			use_ai=use_ai,
			forecast_from=forecast_from,
			forecast_to=forecast_to,
			plan_name=plan_name,
		)
		message = f"Đã lập xong kế hoạch mua hàng <a href='/app/purchase-plan/{name}'>{name}</a>."
	except Exception as e:
		name = plan_name
		err_msg = str(e)[:300]
		message = f"Lập kế hoạch mua hàng thất bại: {err_msg}"
	if notify_user:
		frappe.publish_realtime(
			"omni_purchase_plan_done",
			{"name": name, "error": err_msg},
			user=notify_user,
		)
		frappe.publish_realtime("msgprint", {"message": message, "title": "AI dự báo nhu cầu"}, user=notify_user)
		frappe.get_doc(
			{
				"doctype": "Notification Log",
				"for_user": notify_user,
				"type": "Alert",
				"subject": frappe.utils.strip_html(message),
				"document_type": "Purchase Plan" if name else None,
				"document_name": name,
			}
		).insert(ignore_permissions=True)
		frappe.db.commit()
	return name


def _require_warehouse_manager():
	roles = frappe.get_roles()
	if ROLE_WAREHOUSE_MANAGER not in roles and "System Manager" not in roles:
		frappe.throw("Chỉ Quản lý kho mới được chạy dự báo.", frappe.PermissionError)


@frappe.whitelist()
def get_forecast_dialog_defaults():
	"""Trả về khoảng ngày mặc định cho hộp thoại 'Chạy AI dự báo ngay'."""
	_require_warehouse_manager()
	s = frappe.get_single("Omni Retail Settings")
	default_horizon = (cint(s.default_lead_time_days) or 7) + (cint(s.cover_days) or 30)
	today = getdate(nowdate())
	return {
		"today": str(today),
		"default_forecast_from": str(today),
		"default_forecast_to": str(add_days(today, default_horizon)),
		"default_horizon": default_horizon,
		"ai_enabled": cint(s.ai_enabled),
	}


@frappe.whitelist()
def run_now(forecast_from=None, forecast_to=None, use_ai=1):
	"""Nút 'Chạy AI dự báo ngay' với tùy chọn từ ngày -> đến ngày."""
	from omni_retail.forecasting import planner

	_require_warehouse_manager()
	today = getdate(nowdate())
	cfg = planner.get_config()
	start_date, end_date, horizon, _is_custom = planner._resolve_period(
		cfg, today, forecast_from=forecast_from, forecast_to=forecast_to
	)

	triggered_by = frappe.utils.get_fullname()
	plan = planner.create_plan_shell(today, start_date, end_date, horizon, triggered_by=triggered_by)

	frappe.enqueue(
		"omni_retail.forecasting.tasks.run_job",
		queue="long",
		timeout=3600,
		triggered_by=triggered_by,
		notify_user=frappe.session.user,
		forecast_from=str(start_date),
		forecast_to=str(end_date),
		use_ai=bool(cint(use_ai)),
		plan_name=plan.name,
	)
	return {"status": "queued", "plan_name": plan.name}
