from unittest import TestCase

from sr_customisation.gst_split import split_tax

ROWS = [{"ledger": "Guest", "transaction_code": "1000", "debit": 112, "credit": 0, "gl_code": None,
         "charge_total": 112, "charge_tax": 12}]
MAP = {"Guest": "G", "Tax": "T", "1000": "R"}


def kamra_like(rows, accounts):
	# what Kamra's journal_lines returns for ROWS: guest debit, revenue and tax credit
	return [{"account": accounts["Guest"], "debit": 112, "credit": 0},
	        {"account": accounts["1000"], "debit": 0, "credit": 100},
	        {"account": accounts["Tax"], "debit": 0, "credit": 12}], []


class GstSplitTest(TestCase):
	def test_halves_the_tax_line_and_stays_balanced(self):
		lines, _ = split_tax(kamra_like, ROWS, {**MAP, "CGST": "C", "SGST": "S"})
		by = {ln["account"]: ln for ln in lines}
		self.assertEqual((by["C"]["credit"], by["S"]["credit"]), (6, 6))
		self.assertNotIn("T", by)
		self.assertEqual(sum(ln["debit"] for ln in lines), sum(ln["credit"] for ln in lines))

	def test_odd_paisa_goes_to_sgst(self):
		def odd(rows, accounts):
			return [{"account": accounts["Tax"], "debit": 0, "credit": 0.03},
			        {"account": "G", "debit": 0.03, "credit": 0}], []
		lines, _ = split_tax(odd, [], {**MAP, "CGST": "C", "SGST": "S"})
		by = {ln["account"]: ln for ln in lines}
		self.assertEqual((by["C"]["credit"], by["S"]["credit"]), (0.01, 0.02))

	def test_refund_day_debits_both(self):
		def refund(rows, accounts):
			return [{"account": accounts["Tax"], "debit": 10, "credit": 0}], []
		lines, _ = split_tax(refund, [], {**MAP, "CGST": "C", "SGST": "S"})
		self.assertEqual([ln["debit"] for ln in lines], [5, 5])

	def test_without_both_keys_kamra_is_unchanged(self):
		lines, _ = split_tax(kamra_like, ROWS, {**MAP, "CGST": "C"})
		self.assertIn("T", {ln["account"] for ln in lines})
