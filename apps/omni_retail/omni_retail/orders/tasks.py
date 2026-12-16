import frappe
from frappe.utils import add_days, cint, flt, now_datetime, nowdate

from omni_retail.constants import CANCELLED, DONE, PAY_COD, READY_PICKUP, ROLE_STORE_MANAGER
from omni_retail.orders.state_machine import transition


def _fmt_vnd(val):
	return f"{int(round(flt(val))):,}".replace(",", ".") + " đ"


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

	in_test = bool(getattr(frappe.flags, "in_test", False))
	for name in names:
		try:
			transition(
				name,
				CANCELLED,
				actor="Hệ thống",
				reason=f"Tự động hủy: quá {days} ngày không đến nhận hàng.",
				system=True,
			)
			if not in_test:
				frappe.db.commit()
		except Exception:
			if not in_test:
				frappe.db.rollback()
			frappe.log_error(
				title=f"omni_retail: không hủy được đơn quá hạn {name}",
				message=frappe.get_traceback(),
			)
	return names


@frappe.whitelist()
def send_cod_remittance_reminders(force=0):
	"""Nhắc nhở nộp đối soát COD tự động lúc 20:30 hằng ngày (trước 21:00) cho Shipper & Quản lý."""
	from omni_retail.orders.api import get_shipper_cod_status

	settings = frappe.get_cached_doc("Omni Retail Settings")
	if not cint(force) and settings.get("cod_reminder_enabled") is not None and not cint(settings.get("cod_reminder_enabled")):
		return {"skipped": True, "reason": "disabled"}

	today_str = nowdate()
	cache_key = f"omni_cod_reminder_sent:{today_str}"
	if not cint(force) and frappe.cache().get_value(cache_key):
		return {"skipped": True, "reason": "already_sent_today"}

	shippers = frappe.db.sql_list(
		"""
		SELECT DISTINCT omni_shipper
		FROM `tabSales Order`
		WHERE docstatus = 1
			AND omni_is_online = 1
			AND omni_status = %s
			AND omni_payment_method = %s
			AND COALESCE(omni_cod_remitted, 0) = 0
			AND COALESCE(omni_shipper, '') != ''
		""",
		(DONE, PAY_COD),
	)
	if not shippers:
		return {"sent": 0, "shippers": []}

	summaries = []
	sent_shippers = []
	for shipper_user in shippers:
		status = get_shipper_cod_status(shipper_user)
		if status["held_cod"] <= 0:
			continue
		full_name = frappe.utils.get_fullname(shipper_user) or shipper_user
		summaries.append({**status, "full_name": full_name})

		# 1. Gửi email nhắc từng shipper nộp tiền đối soát COD trước 21:00
		reason_html = ""
		if status["pickup_blocked"]:
			reason_html = (
				"<p style='color:#b91c1c;font-weight:700;'>⛔ Tài khoản nhận đơn của bạn đang bị TẠM KHÓA do: "
				+ "; ".join(status["block_reasons"])
				+ ".</p>"
			)
		body = f"""
		<p>Xin chào <b>{full_name}</b>,</p>
		<p>Hệ thống ClothShop nhắc bạn vui lòng <b>nộp tiền đối soát COD tại cửa hàng trước 21:00 hôm nay ({today_str})</b>.</p>
		<ul>
			<li>Số đơn COD chưa nộp: <b>{status['held_count']} đơn</b></li>
			<li>Tổng tiền COD đang giữ: <b style="color:#d65b45;">{_fmt_vnd(status['held_cod'])}</b></li>
			<li>Hạn mức giữ COD tối đa: <b>{_fmt_vnd(status['cod_hold_limit'])}</b></li>
		</ul>
		{reason_html}
		<p>Vui lòng mở cổng <code>/shipper</code> → bấm <b>Nộp tiền cuối ngày</b> và bàn giao tiền mặt cho Quản lý cửa hàng.</p>
		"""
		try:
			frappe.sendmail(
				recipients=[shipper_user],
				subject=f"[ClothShop] Nhắc nộp đối soát COD trước 21:00 — {_fmt_vnd(status['held_cod'])}",
				message=body,
				now=True,
			)
			sent_shippers.append(shipper_user)
		except Exception:
			frappe.log_error(
				title=f"omni_retail: không gửi được email nhắc COD cho {shipper_user}",
				message=frappe.get_traceback(),
			)

	if not summaries:
		return {"sent": 0, "shippers": []}

	# 2. Gửi email tổng hợp & Notification Log trên Desk cho Quản lý điểm bán lẻ
	managers = frappe.db.sql_list(
		"""
		SELECT DISTINCT u.name
		FROM `tabUser` u
		INNER JOIN `tabHas Role` hr ON hr.parent = u.name
		WHERE u.enabled = 1 AND u.name NOT IN ('Administrator', 'Guest')
			AND hr.role IN (%s, 'System Manager')
		""",
		(ROLE_STORE_MANAGER,),
	)
	total_pending_cod = sum(s["held_cod"] for s in summaries)
	rows_html = "".join(
		f"<tr>"
		f"<td style='padding:6px 10px;border:1px solid #ddd;'>{s['full_name']} ({s['shipper']})</td>"
		f"<td style='padding:6px 10px;border:1px solid #ddd;text-align:center;'>{s['held_count']}</td>"
		f"<td style='padding:6px 10px;border:1px solid #ddd;text-align:right;'><b>{_fmt_vnd(s['held_cod'])}</b></td>"
		f"<td style='padding:6px 10px;border:1px solid #ddd;'>{'⛔ Đang khóa nhận đơn: ' + '; '.join(s['block_reasons']) if s['pickup_blocked'] else 'Chờ nộp trước 21:00'}</td>"
		f"</tr>"
		for s in summaries
	)
	mgr_body = f"""
	<p>Báo cáo nhắc đối soát COD cuối ngày (<b>trước 21:00 ngày {today_str}</b>):</p>
	<p>Tổng tiền COD chưa đối soát: <b style="color:#d65b45;">{_fmt_vnd(total_pending_cod)}</b> ({len(summaries)} shipper).</p>
	<table style="border-collapse:collapse;width:100%;font-size:13px;">
		<thead>
			<tr style="background:#f4f4f4;">
				<th style="padding:6px 10px;border:1px solid #ddd;text-align:left;">Shipper</th>
				<th style="padding:6px 10px;border:1px solid #ddd;">Số đơn</th>
				<th style="padding:6px 10px;border:1px solid #ddd;text-align:right;">COD đang giữ</th>
				<th style="padding:6px 10px;border:1px solid #ddd;text-align:left;">Trạng thái</th>
			</tr>
		</thead>
		<tbody>{rows_html}</tbody>
	</table>
	<p style="margin-top:10px;">Vui lòng mở <b>COD Remittance</b> trong ERPNext Desk để kiểm đếm và xác nhận nộp tiền.</p>
	"""
	if managers:
		try:
			frappe.sendmail(
				recipients=managers,
				subject=f"[ClothShop] Báo cáo COD chờ đối soát trước 21:00 — {_fmt_vnd(total_pending_cod)}",
				message=mgr_body,
				now=True,
			)
		except Exception:
			frappe.log_error(
				title="omni_retail: không gửi được email tổng hợp COD cho Quản lý",
				message=frappe.get_traceback(),
			)
		for mgr in managers:
			try:
				frappe.get_doc(
					{
						"doctype": "Notification Log",
						"subject": f"Nhắc đối soát COD trước 21:00: {len(summaries)} shipper đang giữ {_fmt_vnd(total_pending_cod)}",
						"for_user": mgr,
						"type": "Alert",
						"document_type": "COD Remittance",
						"email_content": mgr_body,
					}
				).insert(ignore_permissions=True)
			except Exception:
				pass

	frappe.cache().set_value(cache_key, 1, expires_in_sec=86400)
	frappe.db.commit()
	return {
		"sent": len(sent_shippers),
		"shippers": sent_shippers,
		"managers_notified": len(managers),
		"total_pending_cod": total_pending_cod,
	}
