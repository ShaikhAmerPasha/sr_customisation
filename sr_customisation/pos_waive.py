"""Who may waive a complimentary guest's restaurant bill.

A complimentary room covers the room and the meals in the guest's plan, and those meals are never billed: they are
on the meal list. Anything else the guest orders is a normal restaurant bill at menu price. Marking that bill NC
(no charge) is a gift of the hotel's money, so only the General Manager or the Managing Director may do it, with a
reason. Lifting an NC mark, and every other guest's bills, are untouched.
"""

import frappe
from frappe import _
from frappe.utils import cint

ROLES = {"General Manager", "Managing Director"}


def _may_waive() -> bool:
	user = frappe.session.user
	return user == "Administrator" or bool(set(frappe.get_roles(user)) & ROLES)


def folio_problem(folio: str, row: str | None = None) -> str | None:
	"""Why this folio change is refused, or None. On a complimentary guest's folio the restaurant lines cannot be
	voided or corrected, and no allowance or discount given (`row` None), except by the General Manager or the
	Managing Director. Each of these would otherwise waive the bill by another door."""
	reservation = frappe.db.get_value("Folio", folio, "reservation")
	if not reservation or not cint(frappe.db.get_value("Reservation", reservation, "sr_is_comp")):
		return None
	if row and frappe.db.get_value("Folio Charge", row, "charge_type") != "Food & Beverage":
		return None
	if _may_waive():
		return None
	return _("This guest's room is complimentary. Only the General Manager or the Managing Director can remove or "
	         "reduce what the guest ordered outside the plan.")


def waive_problem(order: str, undo: int, note: str | None) -> str | None:
	"""Why this NC mark is refused, or None."""
	if cint(undo):
		return None
	reservation = frappe.db.get_value("POS Order", order, "reservation")
	if not reservation or not cint(frappe.db.get_value("Reservation", reservation, "sr_is_comp")):
		return None
	if not _may_waive():
		return _("This guest's room is complimentary. Only the General Manager or the Managing Director can waive what "
		         "the guest orders outside the plan. Charge the bill to the room.")
	if len((note or "").strip()) < 5:
		return _("Give the reason this bill is waived.")
	return None


def comp_flag_lock(doc, method=None):
	"""Reservation.validate: once a guest is in the house (or gone), only the GM or the MD may turn the
	complimentary flag on or off. Otherwise un-ticking it would open the guest's bills to the front desk."""
	if doc.is_new() or doc.get("status") not in ("Checked In", "Checked Out"):
		return
	before = doc.get_doc_before_save()
	if before and cint(before.get("sr_is_comp")) != cint(doc.get("sr_is_comp")) and not _may_waive():
		frappe.throw(_("Only the General Manager or the Managing Director can change a complimentary stay after check-in."),
		             frappe.PermissionError)


def folio_save_lock(doc, method=None):
	"""Folio.validate, the backstop under the screen checks: on a complimentary guest's folio nobody but the GM or the
	MD may add a void or correction of a restaurant line, an allowance or a discount, by any route (Kamra's own
	screens, a new endpoint, a script run as a user). Administrator at the server console is not stopped."""
	if _may_waive() or doc.is_new() or not cint(frappe.db.get_value("Reservation", doc.get("reservation") or "", "sr_is_comp")):
		return
	before = doc.get_doc_before_save()
	old = {r.name for r in before.get("charges")} if before else set()
	for r in doc.get("charges") or []:
		if r.name in old:
			continue
		if r.charge_type in ("Allowance", "Discount") or (r.get("reversal_of") and r.charge_type == "Food & Beverage"):
			frappe.throw(_("This guest's room is complimentary. Only the General Manager or the Managing Director can remove "
			               "or reduce what the guest ordered outside the plan."), frappe.PermissionError)
