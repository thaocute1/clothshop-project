import json
import re

import frappe
from frappe.utils import getdate


def _new_batch_id(item_code, posting_date):
	item_token = re.sub(r"[^A-Za-z0-9_-]+", "-", item_code).strip("-").upper()[:90] or "SKU"
	date_token = getdate(posting_date).strftime("%Y%m%d")
	prefix = f"BATCH-{item_token}-{date_token}-"
	seen = frappe.get_all(
		"Batch",
		filters={"batch_id": ["like", f"{prefix}%"]},
		pluck="batch_id",
	)
	sequence = max(
		(int(value[len(prefix):]) for value in seen if value.startswith(prefix) and value[len(prefix):].isdigit()),
		default=0,
	)
	# tabSeries serializes each prefix, including concurrent first use and normalized SKU collisions.
	frappe.db.sql(
		"INSERT INTO `tabSeries` (name, current) VALUES (%s, %s) "
		"ON DUPLICATE KEY UPDATE current = GREATEST(current + 1, VALUES(current))",
		(prefix, sequence + 1),
	)
	current = frappe.db.sql("SELECT current FROM `tabSeries` WHERE name = %s", prefix)[0][0]
	return f"{prefix}{current:03d}"


def assign_batches_before_purchase_receipt_submit(doc, method=None):
	"""Create a named Batch for each receipt line without one before the PR posts."""
	if getattr(doc, "is_return", False):
		return
	for row in doc.items:
		warehouse = row.warehouse or doc.set_warehouse
		if not warehouse or not frappe.get_cached_value("Item", row.item_code, "has_batch_no"):
			continue
		if row.get("serial_and_batch_bundle"):
			batches = frappe.get_all("Serial and Batch Entry", filters={"parent": row.serial_and_batch_bundle},
				pluck="batch_no", order_by="idx")
			row.omni_received_batches = json.dumps(list(dict.fromkeys(batch for batch in batches if batch)))
			continue
		if row.get("batch_no"):
			row.omni_received_batches = json.dumps([row.batch_no])
			continue
		batch_id = _new_batch_id(row.item_code, doc.posting_date)
		batch = frappe.get_doc(
			{
				"doctype": "Batch",
				"batch_id": batch_id,
				"item": row.item_code,
				"reference_doctype": "Purchase Receipt",
				"reference_name": doc.name,
				"supplier": getattr(doc, "supplier", None),
			}
		)
		batch.insert(ignore_permissions=True)
		row.batch_no = batch.name
		row.omni_received_batches = json.dumps([batch.name])


def batch_balances(item_codes, warehouse):
	"""Return positive stock per batch, using S&B bundles and legacy SLE batch_no."""
	if not item_codes:
		return {}
	rows = frappe.db.sql(
		"""
		SELECT batch_no, item_code, SUM(qty) AS qty, MIN(received_on) AS received_on
		FROM (
			SELECT entry.batch_no, sle.item_code,
				CASE WHEN bundle.type_of_transaction = 'Outward' THEN -ABS(entry.qty) ELSE ABS(entry.qty) END AS qty,
				CASE WHEN bundle.type_of_transaction = 'Inward' THEN sle.posting_date ELSE NULL END AS received_on
			FROM `tabStock Ledger Entry` sle
			INNER JOIN `tabSerial and Batch Bundle` bundle ON bundle.name = sle.serial_and_batch_bundle
			INNER JOIN `tabSerial and Batch Entry` entry ON entry.parent = bundle.name
			WHERE sle.is_cancelled = 0 AND sle.warehouse = %(warehouse)s
				AND sle.item_code IN %(item_codes)s
			UNION ALL
			SELECT sle.batch_no, sle.item_code, sle.actual_qty AS qty,
				CASE WHEN sle.actual_qty > 0 THEN sle.posting_date ELSE NULL END AS received_on
			FROM `tabStock Ledger Entry` sle
			WHERE sle.is_cancelled = 0 AND sle.warehouse = %(warehouse)s
				AND sle.item_code IN %(item_codes)s
				AND IFNULL(sle.batch_no, '') != '' AND IFNULL(sle.serial_and_batch_bundle, '') = ''
		) ledger
		WHERE IFNULL(batch_no, '') != ''
		GROUP BY batch_no, item_code
		HAVING SUM(qty) > 0
		ORDER BY received_on, batch_no
		""",
		{"warehouse": warehouse, "item_codes": tuple(item_codes)},
		as_dict=True,
	)
	out = {}
	for row in rows:
		out.setdefault(row.item_code, []).append(
			{"batch_no": row.batch_no, "qty": row.qty, "received_on": row.received_on}
		)
	return out
