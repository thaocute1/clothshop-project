import frappe
from frappe.utils import flt, getdate, nowdate

from omni_retail.constants import ROLE_WAREHOUSE_MANAGER
from omni_retail.forecasting import data


def calculate_mape(items, actuals):
	"""Trả MAPE nền và AI theo phần trăm; bỏ qua mặt hàng không có số bán thực tế."""
	baseline_errors = []
	ai_errors = []
	for row in items:
		actual = flt(actuals.get(row.item_code))
		if actual <= 0:
			continue
		baseline_errors.append(abs(actual - flt(row.baseline_forecast)) / actual)
		ai_errors.append(abs(actual - flt(row.ai_forecast)) / actual)

	if not baseline_errors:
		return None, None
	return (
		sum(baseline_errors) / len(baseline_errors) * 100,
		sum(ai_errors) / len(ai_errors) * 100,
	)


def _evaluate_plan(plan, actuals):
	for row in plan.items:
		row.actual_sold_qty = flt(actuals.get(row.item_code))

	baseline_mape, ai_mape = calculate_mape(plan.items, actuals)
	plan.baseline_mape = round(baseline_mape, 2) if baseline_mape is not None else None
	plan.ai_mape = round(ai_mape, 2) if ai_mape is not None else None
	plan.mape_improvement_text = ""
	if baseline_mape is not None and ai_mape < baseline_mape:
		plan.mape_improvement_text = (
			f"AI giảm sai số từ {baseline_mape:.2f}% xuống {ai_mape:.2f}%"
		)
	plan.save(ignore_permissions=True)
	return {
		"baseline_mape": plan.baseline_mape,
		"ai_mape": plan.ai_mape,
		"mape_improvement_text": plan.mape_improvement_text,
	}


def _calculate_plan_mape(plan_name):
	plan = frappe.get_doc("Purchase Plan", plan_name)
	if not plan.forecast_from or not plan.forecast_to:
		frappe.throw(f"Kế hoạch {plan_name} chưa có khoảng thời gian dự báo.")
	if getdate(plan.forecast_to) >= getdate(nowdate()):
		frappe.throw("Chỉ đánh giá MAPE sau khi kỳ dự báo đã kết thúc.")
	actuals = data.actual_sales_by_item(plan.forecast_from, plan.forecast_to)
	return _evaluate_plan(plan, actuals)


@frappe.whitelist()
def calculate_plan_mape(plan_name):
	roles = frappe.get_roles()
	if ROLE_WAREHOUSE_MANAGER not in roles and "System Manager" not in roles:
		frappe.throw("Chỉ Quản lý kho mới được tính MAPE.", frappe.PermissionError)
	if not frappe.db.exists("Purchase Plan", plan_name):
		frappe.throw(f"Không tìm thấy Purchase Plan {plan_name}.")
	return _calculate_plan_mape(plan_name)


def update_expired_plans():
	"""Tính lại MAPE hằng ngày cho các kế hoạch đã qua forecast_to."""
	plans = frappe.get_all(
		"Purchase Plan",
		filters={"forecast_to": ["<", nowdate()], "forecast_from": ["is", "set"]},
		pluck="name",
	)
	for plan_name in plans:
		_calculate_plan_mape(plan_name)
