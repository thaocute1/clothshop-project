import frappe


def execute(filters=None):
	filters = frappe._dict(filters or {})
	columns = [
		{
			"label": "Shipper",
			"fieldname": "shipper",
			"fieldtype": "Link",
			"options": "User",
			"width": 190,
		},
		{"label": "Tiền tệ", "fieldname": "currency", "fieldtype": "Link", "options": "Currency", "width": 90},
		{
			"label": "Tổng COD đã thu",
			"fieldname": "total_collected",
			"fieldtype": "Currency",
			"options": "currency",
			"width": 150,
		},
		{
			"label": "Tổng tiền đã nộp",
			"fieldname": "total_remitted",
			"fieldtype": "Currency",
			"options": "currency",
			"width": 150,
		},
		{
			"label": "COD đang giữ",
			"fieldname": "held_amount",
			"fieldtype": "Currency",
			"options": "currency",
			"width": 150,
		},
		{
			"label": "Tổng chênh lệch",
			"fieldname": "total_difference",
			"fieldtype": "Currency",
			"options": "currency",
			"width": 150,
		},
	]
	shipper_filter = "AND so.omni_shipper = %(shipper)s" if filters.get("shipper") else ""
	values = {"shipper": filters.get("shipper")}

	collected_rows = frappe.db.sql(
		f"""
		SELECT
			so.omni_shipper AS shipper,
			so.currency AS currency,
			SUM(so.grand_total) AS total_collected,
			SUM(CASE WHEN COALESCE(so.omni_cod_remitted, 0) = 0 THEN so.grand_total ELSE 0 END) AS held_amount
		FROM `tabSales Order` so
		WHERE so.docstatus = 1
			AND so.omni_is_online = 1
			AND so.omni_status = 'Thành công'
			AND so.omni_payment_method = 'Thanh toán khi nhận hàng (COD)'
			AND IFNULL(so.omni_shipper, '') != ''
			{shipper_filter}
		GROUP BY so.omni_shipper, so.currency
		""",
		values,
		as_dict=True,
	)
	remitted_rows = frappe.db.sql(
		f"""
		SELECT
			cr.shipper AS shipper,
			cr.currency AS currency,
			SUM(cr.actual_amount) AS total_remitted,
			SUM(cr.difference_amount) AS total_difference
		FROM `tabCOD Remittance` cr
		WHERE cr.docstatus = 1
			{('AND cr.shipper = %(shipper)s' if filters.get('shipper') else '')}
		GROUP BY cr.shipper, cr.currency
		""",
		values,
		as_dict=True,
	)

	result = {}
	for row in collected_rows:
		key = (row.shipper, row.currency)
		result[key] = {
			"shipper": row.shipper,
			"currency": row.currency,
			"total_collected": row.total_collected or 0,
			"held_amount": row.held_amount or 0,
			"total_remitted": 0,
			"total_difference": 0,
		}
	for row in remitted_rows:
		key = (row.shipper, row.currency)
		result.setdefault(
			key,
			{
				"shipper": row.shipper,
				"currency": row.currency,
				"total_collected": 0,
				"held_amount": 0,
				"total_remitted": 0,
				"total_difference": 0,
			},
		)
		result[key]["total_remitted"] = row.total_remitted or 0
		result[key]["total_difference"] = row.total_difference or 0

	data = sorted(result.values(), key=lambda row: (row["shipper"], row["currency"]))
	return columns, data
