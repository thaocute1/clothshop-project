import frappe
from frappe.tests.utils import FrappeTestCase


class TestLotReceipt(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.company = frappe.db.get_single_value("Global Defaults", "default_company")
		if not self.company:
			self.company = frappe.db.get_value("Company", {}, "name")
		if frappe.db.exists("Company", "ClothShop"):
			self.company = "ClothShop"
		from erpnext.accounts.utils import get_fiscal_year, FiscalYearError
		try:
			get_fiscal_year(frappe.utils.nowdate(), company=self.company)
		except FiscalYearError:
			year = frappe.utils.getdate().year
			frappe.get_doc({"doctype": "Fiscal Year", "year": "Lot test " + frappe.generate_hash(length=8),
				"year_start_date": f"{year}-01-01", "year_end_date": f"{year}-12-31",
				"companies": [{"company": self.company}]}).insert()
		self.warehouse = frappe.db.get_value("Warehouse", {"company": self.company, "is_group": 0, "disabled": 0}, "name")
		self.supplier = frappe.get_doc({"doctype": "Supplier", "supplier_name": "Lot test " + frappe.generate_hash(length=8), "supplier_group": frappe.db.get_value("Supplier Group", {"is_group": 0}, "name"), "supplier_type": "Company"}).insert().name
		self.codes = []
		for batch in (0, 1):
			code = "LOT-TEST-" + frappe.generate_hash(length=8)
			frappe.get_doc({"doctype": "Item", "item_code": code, "item_name": code,
				"item_group": frappe.db.get_value("Item Group", {"is_group": 0}, "name"), "stock_uom": "Nos", "is_stock_item": 1,
				"is_purchase_item": 1, "has_batch_no": batch, "create_new_batch": batch,
				"batch_number_series": "LOT-TEST-.#####"}).insert()
			self.codes.append(code)

	def make_lot(self):
		return frappe.get_doc({"doctype": "Lot Receipt", "supplier": self.supplier,
			"company": self.company, "warehouse": self.warehouse,
			"posting_date": frappe.utils.nowdate(),
			"items": [{"item_code": code, "qty": i + 2, "rate": 10000} for i, code in enumerate(self.codes)]})

	def test_submit_splits_stock_by_sku_and_cancel_reverses(self):
		lot = self.make_lot().insert()
		self.assertFalse(lot.purchase_receipt)
		self.assertEqual(lot.total_qty, 5)
		lot.submit()
		receipt = frappe.get_doc("Purchase Receipt", lot.purchase_receipt)
		self.assertEqual(receipt.docstatus, 1)
		self.assertEqual([(r.item_code, r.qty) for r in receipt.items], [(self.codes[0], 2), (self.codes[1], 3)])
		for i, code in enumerate(self.codes):
			self.assertEqual(frappe.db.get_value("Bin", {"item_code": code, "warehouse": self.warehouse}, "actual_qty"), i + 2)
		self.assertTrue(frappe.db.exists("Batch", {"item": self.codes[1]}))
		lot.cancel()
		self.assertEqual(frappe.db.get_value("Purchase Receipt", receipt.name, "docstatus"), 2)
		for code in self.codes:
			self.assertEqual(frappe.db.get_value("Bin", {"item_code": code, "warehouse": self.warehouse}, "actual_qty"), 0)

	def test_invalid_quantity_and_duplicate_sku(self):
		lot = self.make_lot()
		lot.items[0].qty = 0
		with self.assertRaises(frappe.ValidationError):
			lot.insert()
		lot = self.make_lot()
		lot.items[1].item_code = lot.items[0].item_code
		with self.assertRaises(frappe.ValidationError):
			lot.insert()
