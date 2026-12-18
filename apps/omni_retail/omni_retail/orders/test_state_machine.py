from types import SimpleNamespace
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from omni_retail.constants import (
	ACTOR_CUSTOMER,
	ACTOR_SHIPPER,
	ACTOR_STAFF,
	ACTOR_SYSTEM,
	CANCELLED,
	DELIVERY_HOME,
	DELIVERY_PICKUP,
	DONE,
	FAILED,
	PENDING,
	PROCESSING,
	READY_PICKUP,
	READY_SHIP,
	RETURNED,
	SHIPPING,
)
from omni_retail.orders.state_machine import (
	TransitionError,
	check_transition,
	next_statuses,
	should_cancel_after_delivery_failure,
)


class TestOrderStateMachine(FrappeTestCase):
	def test_a1_doctype_and_sales_order_fields_are_installed(self):
		self.assertTrue(frappe.db.exists("DocType", "COD Remittance"))
		sales_order_meta = frappe.get_meta("Sales Order")
		for fieldname in (
			"omni_delivery_failures",
			"omni_payment_reference",
			"omni_delivery_note",
			"omni_failed_return_delivery_note",
			"omni_sales_invoice",
			"omni_return_sales_invoice",
			"omni_cod_remittance",
		):
			self.assertTrue(sales_order_meta.has_field(fieldname), fieldname)
		settings_meta = frappe.get_meta("Omni Retail Settings")
		self.assertTrue(settings_meta.has_field("max_delivery_attempts"))

	def test_home_delivery_flow(self):
		steps = (
			(PENDING, PROCESSING, ACTOR_STAFF),
			(PROCESSING, READY_SHIP, ACTOR_STAFF),
			(READY_SHIP, SHIPPING, ACTOR_SHIPPER),
			(SHIPPING, DONE, ACTOR_SHIPPER),
			(DONE, RETURNED, ACTOR_STAFF),
		)
		for current, target, actor in steps:
			self.assertTrue(check_transition(current, target, DELIVERY_HOME, [actor]))
		self.assertTrue(check_transition(PROCESSING, READY_SHIP, DELIVERY_HOME, [ACTOR_SYSTEM]))

	def test_failed_delivery_can_retry_or_cancel(self):
		self.assertTrue(check_transition(SHIPPING, FAILED, DELIVERY_HOME, [ACTOR_SHIPPER]))
		self.assertTrue(check_transition(FAILED, READY_SHIP, DELIVERY_HOME, [ACTOR_STAFF]))
		self.assertTrue(check_transition(FAILED, CANCELLED, DELIVERY_HOME, [ACTOR_SYSTEM]))

	def test_failed_transition_does_not_receive_stock_before_warehouse_confirmation(self):
		from omni_retail.orders.actions import run_transition_actions

		so = SimpleNamespace(omni_delivery_failures=0)
		with patch("omni_retail.orders.actions._return_delivery") as return_delivery:
			updates = run_transition_actions(so, FAILED, "shipper@clothshop.local", "GHN: return_transporting")
		return_delivery.assert_not_called()
		self.assertEqual(updates, {"omni_delivery_failures": 1})

	def test_pickup_flow(self):
		steps = (
			(PENDING, PROCESSING),
			(PROCESSING, READY_PICKUP),
			(READY_PICKUP, DONE),
		)
		for current, target in steps:
			self.assertTrue(check_transition(current, target, DELIVERY_PICKUP, [ACTOR_STAFF]))

	def test_cannot_skip_a_state(self):
		for current, target in (
			(PENDING, READY_SHIP),
			(PENDING, SHIPPING),
			(PROCESSING, DONE),
			(READY_SHIP, DONE),
		):
			with self.assertRaises(TransitionError):
				check_transition(current, target, DELIVERY_HOME, [ACTOR_STAFF, ACTOR_SHIPPER])

	def test_delivery_method_and_actor_are_enforced(self):
		with self.assertRaises(TransitionError):
			check_transition(PROCESSING, READY_SHIP, DELIVERY_PICKUP, [ACTOR_STAFF])
		with self.assertRaises(TransitionError):
			check_transition(READY_SHIP, SHIPPING, DELIVERY_HOME, [ACTOR_STAFF])
		with self.assertRaises(TransitionError):
			check_transition(PENDING, PROCESSING, DELIVERY_HOME, [ACTOR_CUSTOMER])

	def test_terminal_states_do_not_allow_another_delivery(self):
		self.assertEqual(next_statuses(DONE, DELIVERY_HOME, [ACTOR_STAFF]), [RETURNED])
		self.assertEqual(next_statuses(CANCELLED, DELIVERY_HOME, [ACTOR_STAFF, ACTOR_SYSTEM]), [])
		self.assertEqual(next_statuses(RETURNED, DELIVERY_HOME, [ACTOR_STAFF]), [])

	def test_attempt_limit_cancels_only_after_limit_is_exceeded(self):
		self.assertFalse(should_cancel_after_delivery_failure(3, 3))
		self.assertTrue(should_cancel_after_delivery_failure(4, 3))
