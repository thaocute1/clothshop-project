"""Local ClothShop demo only. Run once after taking a database backup."""

import random
from datetime import date, timedelta

import frappe
from frappe.utils import flt, getdate, now_datetime, nowdate

from omni_retail.demo import seed

DAY = date(2026, 12, 17)
PREFIX = "DEMO-261217"


def _prices():
	if frappe.local.site != "clothshop.localhost" or getdate(nowdate()) != DAY:
		frappe.throw("This scenario is for the December 17 local demo only.")
	if not frappe.db.exists("Sales Invoice", {"remarks": ["like", "DEMO-HISTORY%"]}):
		frappe.throw("Demo history missing")
	if now_datetime().hour < 17:
		frappe.throw("Run after 17:00 local time to avoid future invoices.")
	# Web order transitions may queue notifications for a separate worker.
	if any(host != "mailpit" for host in frappe.get_all(
		"Email Account", filters={"enable_outgoing": 1}, pluck="smtp_server"
	)):
		frappe.throw("Demo notifications require local Mailpit.")
	frappe.flags.mute_emails = True
	rows = frappe.db.sql("""
		SELECT p.item_code, p.price_list_rate, i.item_group
		FROM `tabItem Price` p JOIN tabItem i ON i.name=p.item_code
		WHERE p.selling=1 AND p.price_list='Standard Selling' AND p.currency='VND'
		AND p.valid_from <= '2026-12-11' AND (p.valid_upto IS NULL OR p.valid_upto >= '2026-12-17')
		AND i.disabled=0 AND i.is_stock_item=1 AND i.variant_of IS NOT NULL
		AND p.item_code NOT LIKE 'TEST%' AND p.price_list_rate>0
		ORDER BY p.item_code
	""", as_dict=True)
	prices = {r.item_code: flt(r.price_list_rate) for r in rows}
	if len(prices) != len(rows) or len(prices) != 128:
		frappe.throw("Unexpected demo price book")
	return prices, {r.item_code: r.item_group for r in rows}


def pos():
	prices, groups = _prices()
	start = DAY - timedelta(days=6)
	created = 0
	for store in seed._get_stores():
		opening = seed._ensure_pos_opening_entry(store, start, "quanly@clothshop.local")
		cashier = frappe.db.get_value("POS Opening Entry", opening, "user")
		bins = frappe.get_all("Bin", filters={"warehouse": store.warehouse},
			fields=["item_code", "actual_qty", "reserved_qty", "reserved_stock", "valuation_rate"])
		available = {b.item_code: int(b.actual_qty - max(b.reserved_qty, b.reserved_stock)) - 1
			for b in bins if b.item_code in prices and 0 < b.valuation_rate < prices[b.item_code]}
		for code, qty in frappe.db.sql("""
			SELECT i.item_code, SUM(i.stock_qty) FROM `tabPOS Invoice Item` i
			JOIN `tabPOS Invoice` p ON p.name=i.parent
			WHERE p.docstatus=1 AND p.status!='Consolidated' AND i.warehouse=%s
			GROUP BY i.item_code""", store.warehouse):
			available[code] = available.get(code, 0) - flt(qty)
		favorites = {
			seed.HANOI: ("Áo len", "Áo khoác"),
			seed.DANANG: ("Áo sơ mi", "Quần dài"),
			seed.HCMC: ("Áo thun", "Váy đầm"),
		}
		city = next(k for k, v in seed.PICKUP_STORE_BY_CITY.items() if v == store.name)
		branch = {seed.HANOI: "HN", seed.DANANG: "DN", seed.HCMC: "HCM"}[city]
		for offset in range(7):
			day = start + timedelta(days=offset)
			count = [6, 9, 10, 5, 6, 7, 6][offset] + {seed.HANOI: 1, seed.DANANG: -1, seed.HCMC: 2}[city]
			for n in range(count):
				marker = f"{PREFIX}-POS-{branch}-{day.day}-{n:02d}"
				if frappe.db.exists("POS Invoice", {"po_no": marker}):
					continue
				rng = random.Random(marker)
				lines = []
				for _ in range(rng.choices([1, 2, 3], [55, 37, 8])[0]):
					pool = [c for c in prices if available.get(c, 0) >= 3 and c not in dict(lines)]
					code = rng.choices(pool, [3 if groups[c] in favorites[city] else 1 for c in pool])[0]
					qty = 2 if available[code] >= 5 and rng.random() < 0.12 else 1
					available[code] -= qty
					lines.append((code, qty))
				minute = 510 + int((n + rng.random()) * (455 if day == DAY else 720) / count)
				with seed._as_user(cashier):
					invoice = seed._make_pos_invoice(store, day, marker, [], prices, 0, lines,
						posting_time=f"{minute//60:02d}:{minute%60:02d}:00")
				for gift in frappe.get_all("POS Invoice Item", filters={"parent": invoice, "is_free_item": 1},
					fields=["item_code", "stock_qty"]):
					available[gift.item_code] = available.get(gift.item_code, 0) - gift.stock_qty
				created += 1
			frappe.db.commit()
			print(branch, day, created, flush=True)
	return created


def web():
	prices, _ = _prices()
	stores = {s.name: s for s in seed._get_stores()}
	central = frappe.db.get_single_value("Omni Retail Settings", "central_warehouse")
	company = frappe.db.get_value("Warehouse", central, "company")
	picker = seed._ItemPicker(prices)
	for st in stores.values():
		picker.pools[st.warehouse] = frappe.db.sql("""
			SELECT b.item_code FROM tabBin b
			LEFT JOIN `tabPOS Invoice Item` i ON i.item_code=b.item_code
				AND i.warehouse=b.warehouse AND i.docstatus=1
			WHERE b.warehouse=%s AND b.item_code IN %s
				AND b.actual_qty-b.reserved_qty-b.reserved_stock>=3 AND i.name IS NULL
			ORDER BY b.item_code""", (st.warehouse, tuple(prices)), pluck=True)
		random.Random(st.name).shuffle(picker.pools[st.warehouse])
	created = 0
	for idx, (full_name, _, _, city) in enumerate(seed.CUSTOMERS):
		marker = f"{PREFIX}-WEB-{idx+1:02d}"
		if frappe.db.exists("Sales Order", {"po_no": marker}):
			continue
		email = seed._customer_email(idx + 1)
		if frappe.db.exists("Customer", {"customer_name": full_name}):
			frappe.throw("Customer name collision: " + full_name)
		customer = frappe.get_doc({
			"doctype": "Customer", "customer_name": full_name, "customer_type": "Individual",
			"territory": "Vietnam", "customer_group": "Individual", "default_currency": "VND",
			"email_id": email, "mobile_no": seed._customer_phone(idx + 1),
		}).insert()
		delivery = seed.HOME if city == seed.HCMC else seed.PICKUP
		status = {6: seed.READY_PICKUP, 7: seed.PENDING, 14: seed.PROCESSING,
			15: seed.READY_PICKUP, 22: seed.SHIPPING, 23: seed.READY_SHIP,
			24: seed.PENDING}.get(idx, seed.DONE)
		payment = seed.TRANSFER if idx % 3 == 1 else seed.COD
		days = 1 + idx % 2 if status == seed.DONE else 0
		spec = seed._order(status, delivery, payment, idx, days,
			confirmed=payment == seed.TRANSFER and status != seed.PENDING)
		name = seed._create_order(idx + 1, spec, customer.name, stores, picker, company, central, marker)
		seed._drive_order(name, spec)
		if frappe.db.get_value("Sales Order", name, "omni_status") != status:
			frappe.throw("Unexpected order status")
		frappe.db.commit()
		created += 1
		print(marker, name, status, flush=True)
	return created


def clean_catalog():
	_prices()
	for item in frappe.get_all("Website Item", filters={
		"item_code": ["in", ["TEST3K", "TEST3K-M-TRG"]], "published": 1,
	}, pluck="name"):
		frappe.db.set_value("Website Item", item, "published", 0)
	frappe.db.commit()


def run():
	result = {"pos_added": pos(), "web_added": web()}
	clean_catalog()
	return result
