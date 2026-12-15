import unittest

import frappe

from sr_customisation import books_split


def _pay(mode, credit=1000.0, kind="9001"):
	return {"ledger": "Guest", "transaction_code": kind, "debit": 0.0, "credit": credit, "gl_code": None,
	        "charge_total": None, "charge_tax": None, "pay_mode": mode, "pay_gl": None}


BASE = {"Guest": "Guest Ledger - SR", "9001": "Front Desk Cash - SR"}


class TestPaySplit(unittest.TestCase):
	def _lines(self, rows, accounts):
		from kamra import erpnext_bridge as b

		from sr_customisation import runtime_patches
		runtime_patches.apply()
		lines, missing = b.journal_lines(rows, accounts)
		self.assertEqual(missing, [])
		self.assertAlmostEqual(sum(x["debit"] for x in lines), sum(x["credit"] for x in lines), 2)
		return {x["account"]: x["debit"] - x["credit"] for x in lines}

	def test_without_pay_lines_nothing_changes(self):
		got = self._lines([_pay("Card"), _pay("Cash"), _pay("UPI")], BASE)
		self.assertEqual(got, {"Front Desk Cash - SR": 3000.0, "Guest Ledger - SR": -3000.0})

	def test_pay_lines_split_by_mode_and_still_balance(self):
		acc = {**BASE, "Receipt Card": "HDFC - SR", "Receipt UPI": "HDFC - SR", "Receipt OTA Prepaid": "OTA Receivable - SR"}
		rows = [_pay("Card"), _pay("UPI", 500.0), _pay("Cash", 200.0), _pay("OTA Prepaid", 300.0)]
		self.assertEqual(self._lines(rows, acc), {"HDFC - SR": 1500.0, "OTA Receivable - SR": 300.0,
		                                          "Front Desk Cash - SR": 200.0, "Guest Ledger - SR": -2000.0})

	def test_company_credit_is_never_split(self):
		"""Kamra books it to AR itself (AR debit + cash credit); a Receipt line must not add a second City Ledger entry."""
		acc = {**BASE, "AR": "City Ledger - SR", "Receipt Company Credit": "City Ledger - SR"}
		ar = {"ledger": "AR", "transaction_code": "9001", "debit": 700.0, "credit": 0.0, "gl_code": None, "charge_total": None,
		      "charge_tax": None, "pay_mode": None, "pay_gl": None}
		self.assertEqual(self._lines([_pay("Company Credit", 700.0), ar], acc), {"City Ledger - SR": 700.0, "Guest Ledger - SR": -700.0})

	def test_refund_follows_its_mode(self):
		acc = {**BASE, "Receipt UPI": "HDFC - SR"}
		row = {**_pay("UPI", 0.0), "debit": 40.0}
		self.assertEqual(self._lines([_pay("UPI", 100.0), row], acc), {"HDFC - SR": 60.0, "Guest Ledger - SR": -60.0})

	def test_payment_gl_code_wins_and_input_not_changed(self):
		acc = {**BASE, "Receipt Card": "HDFC - SR"}
		r = {**_pay("Card"), "pay_gl": "X"}
		self.assertEqual(books_split.remap([r], acc)[0]["transaction_code"], "9001")
		r2 = _pay("Card")
		books_split.remap([r2], acc)
		self.assertEqual(r2["transaction_code"], "9001")

	def test_day_query_matches_kamras_own(self):
		"""Drift check: our copy of Kamra's day query gives the same rows and values as Kamra's."""
		from kamra import erpnext_bridge as b

		from sr_customisation import runtime_patches
		runtime_patches.apply()
		row = frappe.db.sql("select property, business_date from `tabFolio Ledger Entry` order by creation desc limit 1")
		if not row:
			self.skipTest("no ledger rows")
		prop, date = row[0][0], str(row[0][1])
		theirs, mine = b._sr_day_rows_orig(prop, date), books_split.day_rows(prop, date)
		self.assertEqual(len(theirs), len(mine))
		for t, m in zip(theirs, mine):
			self.assertEqual(t, {k: m[k] for k in t})


class TestAccountProblems(unittest.TestCase):
	def test_missing_and_receivable_accounts_are_named(self):
		from unittest import mock
		rows = {"Gone": None, "Recv": frappe._dict(disabled=0, is_group=0, account_type="Receivable"),
		        "Grp": frappe._dict(disabled=0, is_group=1, account_type=""), "Ok": frappe._dict(disabled=0, is_group=0, account_type="Bank")}
		with mock.patch("frappe.db.get_value", side_effect=lambda dt, a, f, as_dict=False: rows[a]):
			got = books_split.account_problems(["Gone", "Recv", "Grp", "Ok"])
		self.assertEqual(len(got), 3)
		self.assertTrue(got[0].startswith("Gone") and "Receivable" in got[1] and got[2].startswith("Grp"))
