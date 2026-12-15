"""Book each payment mode to its own ERPNext account, only when the accountant asks for it.

Kamra's account map has one key per payment *kind* (9001 payment, 9002 advance, 9003 security deposit, 9004 refund), so
cash, card, UPI, company credit and OTA prepaid all land on one account. This adds optional keys named `Receipt <mode>`
to the same map text, for example:

    Receipt Card = HDFC Bank - SR
    Receipt UPI = HDFC Bank - SR
    Receipt OTA Prepaid = OTA Receivable - SR

A payment whose mode has a `Receipt <mode>` line goes to that account. With no such line nothing changes: the payment
keeps the account of its kind. To undo, delete the lines; a day already posted is undone with Kamra's reverse of the
daily journal. A GL code set on the payment itself still wins over these lines.
"""
from __future__ import annotations

import frappe

PREFIX = "Receipt "
# Company Credit is not split: Kamra already books it to the AR ledger (City Ledger) with its own entry and takes it
# off the payment account, so remapping it would count the company twice.
NOT_SPLIT = {"Company Credit"}


def day_rows(prop: str, date: str) -> list[dict]:
	"""Kamra's `_day_rows` plus the payment mode of each payment line (`pay_mode`)."""
	return frappe.db.sql(
		"""
		SELECT e.ledger, e.transaction_code, e.debit, e.credit,
		       COALESCE(NULLIF(fc.gl_code, ''), NULLIF(fp.gl_code, ''),
		                NULLIF(tc.gl_code, '')) AS gl_code,
		       fc.total AS charge_total, fc.gst_amount AS charge_tax,
		       fp.mode AS pay_mode, NULLIF(fp.gl_code, '') AS pay_gl
		FROM `tabFolio Ledger Entry` e
		LEFT JOIN `tabFolio Charge` fc
		       ON e.source_doctype = 'Folio Charge' AND fc.name = e.source_name
		LEFT JOIN `tabFolio Payment` fp
		       ON e.source_doctype = 'Folio Payment' AND fp.name = e.source_name
		LEFT JOIN `tabTransaction Code` tc ON tc.name = e.transaction_code
		WHERE e.property = %s AND e.business_date = %s
		""", (prop, date), as_dict=True)


def remap(rows: list[dict], accounts: dict[str, str]) -> list[dict]:
	"""Point payment rows at their `Receipt <mode>` key when the map has one. Rows are copied, the input is not changed."""
	out = []
	for r in rows:
		mode = r.get("pay_mode")
		key = f"{PREFIX}{mode}" if mode and mode not in NOT_SPLIT else None
		if key and key in accounts and not r.get("pay_gl"):
			r = {**r, "transaction_code": key, "gl_code": None}
		out.append(r)
	return out


def account_problems(accounts: list[str]) -> list[str]:
	"""Accounts in a journal that ERPNext would refuse, so the preview can say so before posting."""
	out = []
	for a in accounts:
		row = frappe.db.get_value("Account", a, ["disabled", "is_group", "account_type"], as_dict=True)
		if not row:
			out.append(f"{a}: no such account")
		elif row.disabled or row.is_group:
			out.append(f"{a}: disabled or a group account")
		elif row.account_type in ("Receivable", "Payable"):
			out.append(f"{a}: Receivable/Payable account needs a party; use a plain asset account")
	return out
