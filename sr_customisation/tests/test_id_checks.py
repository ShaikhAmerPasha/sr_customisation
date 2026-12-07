"""Aadhaar and PAN checks, on synthetic numbers and synthetic card text only. No real card, no image, no photo.

A valid-looking number here proves the arithmetic only. It says nothing about whether any card is genuine."""

import unittest

import frappe

from sr_customisation import id_check, id_reader

# Verhoeff tables written out separately from the app's, so the tests do not share the app's mistakes.
_D = [[0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 2, 3, 4, 0, 6, 7, 8, 9, 5], [2, 3, 4, 0, 1, 7, 8, 9, 5, 6],
      [3, 4, 0, 1, 2, 8, 9, 5, 6, 7], [4, 0, 1, 2, 3, 9, 5, 6, 7, 8], [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
      [6, 5, 9, 8, 7, 1, 0, 4, 3, 2], [7, 6, 5, 9, 8, 2, 1, 0, 4, 3], [8, 7, 6, 5, 9, 3, 2, 1, 0, 4],
      [9, 8, 7, 6, 5, 4, 3, 2, 1, 0]]
_INV = [0, 4, 3, 2, 1, 5, 6, 7, 8, 9]
_PERM = [[0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 5, 7, 6, 2, 8, 3, 0, 9, 4]]
for _ in range(6):
	_PERM.append([_PERM[1][_PERM[-1][i]] for i in range(10)])


def make_aadhaar(first11: str) -> str:
	"""A 12-digit number whose last digit is the Verhoeff check digit of the first 11."""
	c = 0
	for i, ch in enumerate(reversed(first11)):
		c = _D[c][_PERM[(i + 1) % 8][int(ch)]]
	return first11 + str(_INV[c])


VALID = make_aadhaar("23456789012")
SPACED = f"{VALID[:4]} {VALID[4:8]} {VALID[8:]}"


def _bad_last(n: str) -> str:
	return n[:-1] + str((int(n[-1]) + 1) % 10)


class TestVerhoeff(unittest.TestCase):
	def test_generated_numbers_pass(self):
		for seed in ("23456789012", "99999999999", "56789012345", "20000000000"):
			self.assertTrue(id_reader.verhoeff_ok(make_aadhaar(seed)), seed)

	def test_any_single_digit_change_fails(self):
		for i in range(12):
			for d in "0123456789":
				if d != VALID[i]:
					self.assertFalse(id_reader.verhoeff_ok(VALID[:i] + d + VALID[i + 1:]), (i, d))

	def test_adjacent_swap_fails(self):
		for i in range(11):
			if VALID[i] != VALID[i + 1]:
				swapped = VALID[:i] + VALID[i + 1] + VALID[i] + VALID[i + 2:]
				self.assertFalse(id_reader.verhoeff_ok(swapped), i)


class TestTypedIdNumber(unittest.TestCase):
	def setUp(self):
		frappe.set_user("Administrator")

	def _throws(self, id_type, value):
		with self.assertRaises(frappe.ValidationError):
			id_check.clean(id_type, value)

	def test_valid_aadhaar_kept_without_spaces(self):
		self.assertEqual(id_check.clean("Aadhaar", VALID), VALID)
		self.assertEqual(id_check.clean("Aadhaar", SPACED), VALID)
		self.assertEqual(id_check.clean("Aadhaar", VALID[:4] + "-" + VALID[4:8] + "-" + VALID[8:]), VALID)

	def test_wrong_check_digit_rejected(self):
		self._throws("Aadhaar", _bad_last(VALID))

	def test_wrong_length_rejected(self):
		self._throws("Aadhaar", VALID[:11])
		self._throws("Aadhaar", VALID + "1")

	def test_leading_zero_or_one_rejected(self):
		self._throws("Aadhaar", make_aadhaar("01234567890"))
		self._throws("Aadhaar", make_aadhaar("11234567890"))

	def test_letters_rejected(self):
		self._throws("Aadhaar", "2345 6789 01AB")

	def test_blank_and_masked_left_alone(self):
		self.assertIsNone(id_check.clean("Aadhaar", ""))
		self.assertIsNone(id_check.clean("Aadhaar", None))
		self.assertIsNone(id_check.clean("Aadhaar", "••••••••9012"))
		self.assertIsNone(id_check.clean("Aadhaar", "********9012"))

	def test_pan(self):
		self.assertEqual(id_check.clean("PAN", "abcpe1234f"), "ABCPE1234F")
		self._throws("PAN", "ABCZE1234F")  # 4th letter is not a holder type
		self._throws("PAN", "ABCPE12345")
		self._throws("PAN", "ABCP1234FF")

	def test_other_types_not_checked(self):
		self.assertIsNone(id_check.clean("Passport", "anything"))


CARD = ["GOVERNMENT OF INDIA", "Ravi Kumar", "DOB: 15/08/1990", "MALE", f"{SPACED}"]


class TestParseAadhaar(unittest.TestCase):
	def _p(self, lines):
		return id_reader._parse_aadhaar(lines, " ".join(lines))

	def test_valid_card_fields(self):
		r = self._p(CARD)
		self.assertEqual((r["id_type"], r["id_number"], r["number_ok"]), ("Aadhaar", VALID, True))
		self.assertEqual((r["full_name"], r["date_of_birth"], r["gender"]), ("Ravi Kumar", "1990-08-15", "Male"))
		self.assertEqual(r["source"], "ocr")  # a read, never a verification

	def test_female_not_read_as_male(self):
		self.assertEqual(self._p(["Asha Rao", "DOB: 01/02/1995", "FEMALE", SPACED, "Aadhaar"])["gender"], "Female")

	def test_bad_checksum_with_aadhaar_word_is_flagged(self):
		bad = _bad_last(VALID)
		r = self._p(["Aadhaar", "Ravi Kumar", "DOB: 15/08/1990", f"{bad[:4]} {bad[4:8]} {bad[8:]}"])
		self.assertFalse(r["number_ok"])
		self.assertIn("id_number", id_reader._warnings(r))

	def test_bad_checksum_without_aadhaar_word_is_not_a_card(self):
		bad = _bad_last(VALID)
		self.assertIsNone(self._p(["Some receipt", f"ref {bad[:4]} {bad[4:8]} {bad[8:]}"]))

	def test_no_number_is_not_a_card(self):
		self.assertIsNone(self._p(["GOVERNMENT OF INDIA", "Ravi Kumar"]))

	def test_number_starting_with_zero_or_one_not_picked(self):
		n = make_aadhaar("13456789012")
		self.assertIsNone(self._p(["Aadhaar", f"{n[:4]} {n[4:8]} {n[8:]}"]))

	@unittest.expectedFailure
	def test_year_only_birth_year_stays_year_only(self):
		"""Known gap (brief A08): a card with only a year of birth is stored as 1 January of that year."""
		r = self._p(["Aadhaar", "Ravi Kumar", "Year of Birth: 1990", "MALE", SPACED])
		self.assertNotEqual(r["date_of_birth"], "1990-01-01")


class TestParsePan(unittest.TestCase):
	def test_pan_card(self):
		lines = ["INCOME TAX DEPARTMENT", "Name", "RAVI KUMAR", "ABCPE1234F", "15/08/1990"]
		r = id_reader._parse_pan(lines, " ".join(lines))
		self.assertEqual((r["id_number"], r["full_name"], r["date_of_birth"], r["number_ok"]), ("ABCPE1234F", "Ravi Kumar", "1990-08-15", True))

	def test_pan_with_odd_holder_letter_flagged(self):
		r = id_reader._parse_pan(["ABCZE1234F"], "ABCZE1234F")
		self.assertFalse(r["number_ok"])


class TestDatesAndWarnings(unittest.TestCase):
	def test_leap_day_ok_and_invalid_dates_dropped(self):
		self.assertEqual(id_reader._date("DOB 29/02/2000"), "2000-02-29")
		self.assertIsNone(id_reader._date("DOB 29/02/2001"))
		self.assertIsNone(id_reader._date("DOB 31/04/1990"))
		self.assertIsNone(id_reader._date("no date"))

	def test_unicode_text_is_not_mangled_into_a_name(self):
		self.assertFalse(id_reader._is_name("रवि कुमार"))  # Latin-only name rule: no invented name from Devanagari

	def test_warnings_for_ocr_only(self):
		self.assertIn("full_name", id_reader._warnings({"source": "ocr", "full_name": ""}))
		self.assertIn("full_name", id_reader._warnings({"source": "ocr", "full_name": "Ravikumarsharma"}))
		self.assertEqual(id_reader._warnings({"source": "qr", "full_name": ""}), [])
