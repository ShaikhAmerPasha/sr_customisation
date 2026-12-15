import unittest
from types import SimpleNamespace
from unittest import mock

import frappe

from sr_customisation.pos_waive import folio_problem, waive_problem


class TestWaive(unittest.TestCase):
	def _run(self, comp, roles, user="u@x", undo=0, note="approved by MD", reservation="R1"):
		def gv(dt, name, field):
			return reservation if dt == "POS Order" else comp
		with mock.patch("frappe.db.get_value", side_effect=gv), mock.patch("frappe.get_roles", return_value=roles), \
		     mock.patch("frappe.session", SimpleNamespace(user=user)):
			return waive_problem("ORD", undo, note)

	def test_desk_cannot_waive_a_complimentary_guest(self):
		self.assertIn("General Manager", self._run(1, ["Front Desk"]))

	def test_gm_and_md_can_with_a_reason(self):
		self.assertIsNone(self._run(1, ["General Manager"]))
		self.assertIsNone(self._run(1, ["Managing Director"]))
		self.assertIn("reason", self._run(1, ["Managing Director"], note="no"))

	def test_other_guests_and_lifting_are_untouched(self):
		self.assertIsNone(self._run(0, ["Front Desk"]))
		self.assertIsNone(self._run(1, ["Front Desk"], undo=1))
		self.assertIsNone(self._run(1, ["Front Desk"], reservation=None))


class TestFolioDoors(unittest.TestCase):
	def _run(self, comp, roles, charge_type="Food & Beverage", row="r1"):
		def gv(dt, name, field):
			if dt == "Folio":
				return "RES"
			if dt == "Reservation":
				return comp
			return charge_type
		with mock.patch("frappe.db.get_value", side_effect=gv), mock.patch("frappe.get_roles", return_value=roles), \
		     mock.patch("frappe.session", SimpleNamespace(user="u@x")):
			return folio_problem("F", row)

	def test_desk_cannot_void_or_reduce_comp_food(self):
		self.assertIn("complimentary", self._run(1, ["Front Desk"]))
		self.assertIn("complimentary", self._run(1, ["Front Desk"], row=None))

	def test_gm_md_non_food_and_other_guests_pass(self):
		self.assertIsNone(self._run(1, ["General Manager"]))
		self.assertIsNone(self._run(1, ["Front Desk"], charge_type="Taxi"))
		self.assertIsNone(self._run(0, ["Front Desk"]))


class TestCompLock(unittest.TestCase):
	def _doc(self, status, before, now, new=False):
		doc = mock.Mock()
		doc.is_new.return_value = new
		doc.get.side_effect = lambda k, d=None: {"status": status, "sr_is_comp": now}.get(k, d)
		doc.get_doc_before_save.return_value = SimpleNamespace(get=lambda k, d=None: before)
		return doc

	def _run(self, doc, roles):
		from sr_customisation.pos_waive import comp_flag_lock
		with mock.patch("frappe.get_roles", return_value=roles), mock.patch("frappe.session", SimpleNamespace(user="u@x")):
			comp_flag_lock(doc)

	def test_desk_cannot_flip_flag_in_house(self):
		with self.assertRaises(frappe.PermissionError):
			self._run(self._doc("Checked In", 1, 0), ["Front Desk"])
		with self.assertRaises(frappe.PermissionError):
			self._run(self._doc("Checked In", 0, 1), ["Front Desk"])

	def test_gm_before_checkin_and_unchanged_pass(self):
		self._run(self._doc("Checked In", 1, 0), ["Managing Director"])
		self._run(self._doc("Confirmed", 1, 0), ["Front Desk"])
		self._run(self._doc("Checked In", 1, 1), ["Front Desk"])
		self._run(self._doc("Checked In", None, 1, new=True), ["Front Desk"])


class TestGuardTolerance(unittest.TestCase):
	def test_missing_kamra_function_is_reported_not_fatal(self):
		from kamra import api
		from sr_customisation import runtime_patches
		runtime_patches.apply()
		self.assertEqual(runtime_patches.guard_status(), [])
		saved = api.post_discount
		try:
			del api.post_discount
			self.assertEqual(runtime_patches.guard_status(), ["api.post_discount"])
		finally:
			api.post_discount = saved


class TestFolioSaveLock(unittest.TestCase):
	def _doc(self, new_row, comp=1, new=False):
		old = SimpleNamespace(name="a", charge_type="Food & Beverage", get=lambda k, d=None: None)
		doc = mock.Mock()
		doc.is_new.return_value = new
		doc.get.side_effect = lambda k, d=None: {"reservation": "R", "charges": [old, new_row]}.get(k, d)
		doc.get_doc_before_save.return_value = SimpleNamespace(get=lambda k: [old])
		return doc

	def _run(self, doc, roles, comp=1):
		from sr_customisation.pos_waive import folio_save_lock
		with mock.patch("frappe.db.get_value", return_value=comp), mock.patch("frappe.get_roles", return_value=roles), \
		     mock.patch("frappe.session", SimpleNamespace(user="u@x")):
			folio_save_lock(doc)

	def _row(self, ctype, rev=None):
		return SimpleNamespace(name="b", charge_type=ctype, get=lambda k, d=None: rev if k == "reversal_of" else d)

	def test_desk_refused_for_void_allowance_discount_on_comp(self):
		for r in (self._row("Food & Beverage", "a"), self._row("Allowance"), self._row("Discount")):
			with self.assertRaises(frappe.PermissionError):
				self._run(self._doc(r), ["Front Desk"])

	def test_gm_normal_guest_and_plain_charges_pass(self):
		self._run(self._doc(self._row("Allowance")), ["General Manager"])
		self._run(self._doc(self._row("Allowance")), ["Front Desk"], comp=0)
		self._run(self._doc(self._row("Food & Beverage")), ["Front Desk"])  # a new charge, not a reversal
		self._run(self._doc(self._row("Taxi", "a")), ["Front Desk"])
