"""A closed business day stays closed.

Once the night audit has moved the business date on, nobody changes what happened on an earlier day:
- an invoice from an earlier day cannot be cancelled,
- a charge line from an earlier day cannot be voided,
- nothing can be posted with an earlier date,
- a refund cannot be made against one specific payment from an earlier day.
A mistake is put right with a new entry on today's business date: an allowance or credit note for a charge, a
refund of the overpayment for money. The lock is on for every property; a property can switch it off with
"Lock closed business days" (Property).
"""

import frappe
from frappe import _
from frappe.utils import cint, getdate

import kamra.api as kamra_api
from kamra.business_date import get_business_date

WHY = _("The night audit has closed {0}. Nothing from a closed day can be changed. Post a correction dated today: an allowance or a credit note.")


def _closed(prop: str | None, day) -> bool:
	"""True when `day` is before the property's business date and the lock is on."""
	if not prop or not day:
		return False
	lock = frappe.db.get_value("Property", prop, "sr_lock_closed_days")
	if lock is not None and not cint(lock):
		return False
	return getdate(day) < getdate(get_business_date(prop))


def _block(day) -> None:
	frappe.throw(WHY.format(str(getdate(day))), frappe.ValidationError)


@frappe.whitelist(methods=["POST"])
def cancel_invoice(**kw):
	kw.pop("cmd", None)
	prop, closed = frappe.db.get_value("Folio", kw.get("folio"), ["property", "closed_on"]) or (None, None)
	if closed and _closed(prop, str(closed)[:10]):
		_block(str(closed)[:10])
	return kamra_api.cancel_invoice(**kw)


@frappe.whitelist(methods=["POST"])
def void_folio_charge(**kw):
	kw.pop("cmd", None)
	prop = frappe.db.get_value("Folio", kw.get("folio"), "property")
	day = frappe.db.get_value("Folio Charge", kw.get("charge_row"), "posting_date")
	if day and _closed(prop, day):
		_block(day)
	return kamra_api.void_folio_charge(**kw)


@frappe.whitelist(methods=["POST"])
def add_folio_charge(**kw):
	kw.pop("cmd", None)
	day = kw.get("posting_date")
	if day and _closed(frappe.db.get_value("Folio", kw.get("folio"), "property"), day):
		_block(day)
	return kamra_api.add_folio_charge(**kw)


@frappe.whitelist(methods=["POST"])
def refund_folio_payment(**kw):
	kw.pop("cmd", None)
	row = kw.get("payment_row")
	if row:
		day = frappe.db.get_value("Folio Payment", row, "posting_date")
		if day and _closed(frappe.db.get_value("Folio", kw.get("folio"), "property"), day):
			_block(day)
	return kamra_api.refund_folio_payment(**kw)
