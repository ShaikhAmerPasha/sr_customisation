import unittest
from unittest import mock

import frappe

from sr_customisation.sr_customisation.report.sr_daily_journal_preview import sr_daily_journal_preview as rep


class TestJournalReport(unittest.TestCase):
	def test_problem_missing_and_posted_rows(self):
		preview = {"business_date": "2026-12-13", "debit": 100.0, "credit": 100.0, "missing": ["9300"],
		           "lines": [{"account": "Bank - SR", "debit": 100.0, "credit": 0}, {"account": "Rev - SR", "debit": 0, "credit": 100.0}],
		           "problems": ["Bank - SR: no such account"]}
		with mock.patch("kamra.erpnext_bridge.preview_daily_journal", return_value=preview), \
		     mock.patch("frappe.db.get_value", return_value=frappe._dict(status="Posted", journal_entry="ACC-JV-1")):
			_cols, data = rep.execute({"property": "P", "business_date": "2026-12-13"})
		notes = {r["account"]: r.get("note") for r in data}
		self.assertTrue(notes["Bank - SR"].startswith("PROBLEM"))
		self.assertEqual(notes["Rev - SR"], "")
		self.assertTrue(notes["9300"].startswith("MISSING"))
		self.assertIn("Posted: ACC-JV-1", notes["Already in ERPNext"])

	def test_no_filters_no_rows(self):
		self.assertEqual(rep.execute({})[1], [])


class TestNightAuditNeverRaises(unittest.TestCase):
	def test_failed_post_is_logged_not_raised(self):
		from kamra import erpnext_bridge as b
		with mock.patch.object(b, "_post_day", side_effect=frappe.ValidationError("bad account")), \
		     mock.patch("frappe.log_error") as log:
			b.after_night_audit("SR Continental", "2026-12-13")
		log.assert_called_once()
