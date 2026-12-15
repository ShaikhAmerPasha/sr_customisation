"""Payment reference and check-in readiness rules. The database is faked: no record is read or written."""

import json
import unittest
from unittest import mock

import frappe

from sr_customisation import stay_rules as sr


def _exists(taken=()):
	"""frappe.db.exists stand-in: True when the filter dict matches an entry of `taken`."""
	def fake(doctype, filters=None, *a, **k):
		return any(all(filters.get(key) == v for key, v in t.items() if key in filters) for t in taken)
	return fake


class TestReference(unittest.TestCase):
	def check(self, mode, ref, kind=None, key=None, taken=()):
		with mock.patch.object(frappe.db, "exists", _exists(taken)):
			sr.require_reference(mode, ref, kind, key)

	def test_cash_and_company_modes_need_none(self):
		for mode in ("Cash", "Foreign Cash", "OTA Prepaid", "Company Credit", "Payment Link"):
			self.check(mode, None)

	def test_non_cash_needs_a_reference(self):
		for mode in ("Card", "UPI", "QRIS", "Bank Transfer", "card", "upi"):
			for ref in (None, "", "   ", "ab", "--", "deposit:RES-1", "Deposit:x", "12 3", "trip:ITN-1", "security-deposit:R1"):
				with self.assertRaises(frappe.ValidationError, msg=f"{mode!r} {ref!r}"):
					self.check(mode, ref)

	def test_real_references_pass(self):
		self.check("Card", "AUTH 884211")
		self.check("UPI", "412345678901")
		self.check("Bank Transfer", " UTR2026121400001 ")

	def test_pos_system_reference_is_left_alone(self):
		self.check("Card", "POS POS-2026-0001", taken=({"mode": "Card", "reference": "POS POS-2026-0001"},))

	def test_refund_is_exempt(self):
		self.check("Card", "", kind="Refund")

	def test_duplicate_reference_is_refused(self):
		taken = ({"mode": "UPI", "reference": "412345678901"},)
		with self.assertRaises(frappe.ValidationError):
			self.check("UPI", "412345678901", taken=taken)
		self.check("Card", "412345678901", taken=taken)  # another mode is another slip

	def test_retry_with_same_idempotency_key_is_not_a_duplicate(self):
		taken = ({"mode": "UPI", "reference": "412345678901", "idempotency_key": "k1"},)
		self.check("UPI", "412345678901", key="k1", taken=taken)


class TestCheckInProblem(unittest.TestCase):
	SIGNED = "data:image/png;base64,AAAA"

	def problem(self, res, guest, **flags):
		def get_value(doctype, name, fields=None, as_dict=False, **k):
			return frappe._dict(res) if doctype == "Reservation" else (frappe._dict(guest) if guest is not None else None)
		with mock.patch.object(frappe.db, "get_value", get_value):
			return sr.check_in_problem("R1")

	def res(self, **o):
		base = {"status": "Confirmed", "guest": "G1", "guest_name": "Asha Rao", "precheckin_signature": self.SIGNED,
		        "checkin_steps": None, "id_document": None}
		return {**base, **o}

	GUEST = {"full_name": "Asha Rao", "phone": "+919800000000", "id_number": "XXXX1234", "id_file": None}

	def test_ready(self):
		self.assertIsNone(self.problem(self.res(), self.GUEST))

	def test_in_house_or_other_status_not_checked(self):
		self.assertIsNone(self.problem(self.res(status="Checked In", precheckin_signature=None), {}))

	def test_missing_phone_and_id(self):
		msg = self.problem(self.res(), {**self.GUEST, "phone": " ", "id_number": None})
		self.assertIn("phone", msg)
		self.assertIn("ID", msg)

	def test_id_photo_or_online_id_counts(self):
		self.assertIsNone(self.problem(self.res(), {**self.GUEST, "id_number": None, "id_file": "/f.png"}))
		self.assertIsNone(self.problem(self.res(id_document="/d.png"), {**self.GUEST, "id_number": None}))

	def test_unsigned_is_refused(self):
		self.assertIn("signed", self.problem(self.res(precheckin_signature=None), self.GUEST))
		self.assertIn("signed", self.problem(self.res(precheckin_signature="not an image"), self.GUEST))

	def test_paper_signature_step_counts(self):
		steps = json.dumps({"registration_card": {"state": "done", "method": "paper"}})
		self.assertIsNone(self.problem(self.res(precheckin_signature=None, checkin_steps=steps), self.GUEST))
		skipped = json.dumps({"registration_card": {"state": "skipped"}})
		self.assertIsNotNone(self.problem(self.res(precheckin_signature=None, checkin_steps=skipped), self.GUEST))
		self.assertIsNotNone(self.problem(self.res(precheckin_signature=None, checkin_steps="{bad json"), self.GUEST))

	def test_no_guest_record(self):
		self.assertIn("phone", self.problem(self.res(guest=None), None))

	def test_server_only_switch_skips(self):
		frappe.flags.kamra_checkin_steps_off = True
		try:
			self.assertIsNone(self.problem(self.res(precheckin_signature=None), None))
		finally:
			frappe.flags.kamra_checkin_steps_off = False


class TestTitled(unittest.TestCase):
	def test_title_goes_before_name(self):
		self.assertEqual(sr.titled("Asha Rao", "Mrs"), "Mrs Asha Rao")

	def test_blank_title_or_name(self):
		self.assertEqual(sr.titled("Asha Rao", ""), "Asha Rao")
		self.assertEqual(sr.titled("Asha Rao", None), "Asha Rao")
		self.assertEqual(sr.titled("", "Mr"), "Mr")
		self.assertEqual(sr.titled(None, None), "")

	def test_name_that_already_has_the_title_is_not_doubled(self):
		self.assertEqual(sr.titled("Mrs Asha Rao", "Mrs"), "Mrs Asha Rao")
		self.assertEqual(sr.titled("Mrsa Rao", "Mrs"), "Mrs Mrsa Rao")


class TestCompPlan(unittest.TestCase):
	def test_plan_sets_meal_plan(self):
		from unittest import mock
		from sr_customisation.rates import _comp_plan
		for plan, code in {"Room Only": "EP", "Room + Breakfast": "CP",
		                   "Room + Breakfast + Lunch or Dinner": "MAP", "Room + All Meals": "AP"}.items():
			kw = {"property": "P"}
			with mock.patch("frappe.db.get_value", return_value=f"P-{code}") as gv:
				self.assertEqual(_comp_plan(kw, {"sr_comp_plan": plan}), plan)
			self.assertEqual(kw["meal_plan"], f"P-{code}")
			self.assertEqual(gv.call_args[0][1]["code"], code)

	def test_missing_or_unknown_plan_refused(self):
		import frappe
		from sr_customisation.rates import _comp_plan
		for bad in (None, "", "Free All"):
			with self.assertRaises(frappe.ValidationError):
				_comp_plan({"property": "P"}, {"sr_comp_plan": bad})


class TestExtraRoomNight(unittest.TestCase):
	def test_night_is_kept_inside_the_stay(self):
		from types import SimpleNamespace as NS
		from frappe.utils import getdate
		from sr_customisation.extra_room_charge import _stay_night
		res = NS(check_in_date="2026-12-10", check_out_date="2026-12-12")
		self.assertEqual(_stay_night(res, "2026-12-01"), getdate("2026-12-10"))
		self.assertEqual(_stay_night(res, "2026-12-11"), getdate("2026-12-11"))
		self.assertEqual(_stay_night(res, "2026-12-30"), getdate("2026-12-11"))


class TestExtraRoomLevy(unittest.TestCase):
	def _res(self):
		from types import SimpleNamespace as NS
		return NS(property="P", levy_exempt=0, adults=2, room_type="T", get=lambda k, d=None: 0 if k == "levy_exempt" else d,
		          billable_children=lambda: 0, levy_free_children=lambda: 0)

	def test_percent_levy_follows_the_amount(self):
		from sr_customisation.extra_room_charge import _levy
		prop = {"room_levy_label": "City tax", "room_levy_percent": 2, "room_levy_basis": "Percent of room rate"}
		with mock.patch("frappe.get_cached_doc", return_value=mock.Mock(get=lambda k, d=None: prop.get(k, d))), \
		     mock.patch("kamra.pricing.levy_digits", return_value=2):
			self.assertEqual(_levy(self._res(), 5000, 2, 5), (100.0, "City tax 2%", 5))
			self.assertEqual(_levy(self._res(), 1000, 0, 5)[0], 20.0)

	def test_fixed_levy_is_per_night_only(self):
		from sr_customisation.extra_room_charge import _levy
		prop = {"room_levy_label": "City tax", "room_levy_basis": "Per night", "room_levy_taxable": 0}
		with mock.patch("frappe.get_cached_doc", return_value=mock.Mock(get=lambda k, d=None: prop.get(k, d))), \
		     mock.patch("kamra.pricing.fixed_levy_night", return_value=100):
			self.assertEqual(_levy(self._res(), 5000, 2, 5)[0], 200.0)
			self.assertEqual(_levy(self._res(), 5000, 2, 5)[2], 0)
			self.assertIsNone(_levy(self._res(), 1000, 0, 5))
