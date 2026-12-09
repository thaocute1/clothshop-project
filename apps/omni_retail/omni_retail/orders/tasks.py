import frappe
from frappe.utils import add_days, cint, now_datetime

from omni_retail.constants import CANCELLED, READY_PICKUP
from omni_retail.orders.state_machine import transition


def expire_pickup_orders():
	"""Hủy đơn nhận tại điểm bán quá hạn và ghi lại lịch sử chuyển trạng thái."""
	days = cint(frappe.db.get_single_value("Omni Retail Settings", "pickup_expiry_days")) or 5
	cutoff = add_days(now_datetime(), -days)
	names = frappe.get_all(
		"Sales Order",
		filters={
			"docstatus": 1,
			"omni_is_online": 1,
			"omni_status": READY_PICKUP,
			"omni_ready_at": ["<", cutoff],
		},
		pluck="name",
	)

	for name in names:
		try:
			transition(
				name,
				CANCELLED,
				actor="Hệ thống",
				reason=f"Tự động hủy: quá {days} ngày không đến nhận hàng.",
				system=True,
			)
			frappe.db.commit()
		except Exception:
			frappe.db.rollback()
			frappe.log_error(
				title=f"omni_retail: không hủy được đơn quá hạn {name}",
				message=frappe.get_traceback(),
			)
	return names
