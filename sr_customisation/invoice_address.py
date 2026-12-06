"""Which address the invoice shows for the buyer: the company's or the guest's own.

Default (nothing chosen): the company's address when the stay has a company, otherwise the guest's. The desk can
pick the other one on the check-out screen. The choice is stored on the reservation (sr_bill_address).
"""

import frappe
from frappe import _
from frappe.utils import cstr

from kamra.authz import require_perm

CHOICES = ("Company", "Guest")


def _join(*parts) -> str:
	return ", ".join(p for p in (cstr(x).strip() for x in parts) if p)


def buyer(reservation: str) -> dict:
	"""{kind, name, gstin, address, has_company} for the invoice of this stay."""
	r = frappe.db.get_value("Reservation", reservation, ["company", "guest", "guest_name", "sr_bill_address"], as_dict=True)
	if not r:
		return {}
	co = frappe.db.get_value(
		"Corporate Account", r.company, ["company_name", "gstin", "address_line", "city", "state", "pincode"], as_dict=True,
	) if r.company else None
	kind = r.sr_bill_address if r.sr_bill_address in CHOICES else ("Company" if co else "Guest")
	if kind == "Company" and not co:
		kind = "Guest"
	if kind == "Company":
		return {"kind": "Company", "has_company": True, "name": co.company_name, "gstin": co.gstin,
		        "address": _join(co.address_line, co.city, co.state, co.pincode)}
	g = frappe.db.get_value("Guest", r.guest, ["full_name", "address_line", "city"], as_dict=True) if r.guest else None
	return {"kind": "Guest", "has_company": bool(co), "name": (g and g.full_name) or r.guest_name, "gstin": None,
	        "address": _join(g and g.address_line, g and g.city)}


@frappe.whitelist(methods=["POST"])
@require_perm("Reservation", "handle_stays")
def set_choice(reservation: str, choice: str):
	"""Choose the address the invoice shows: Company or Guest."""
	if choice not in CHOICES:
		frappe.throw(_("The invoice address is either the company's or the guest's."))
	if not frappe.db.exists("Reservation", reservation):
		frappe.throw(_("Reservation {0} not found.").format(reservation))
	if frappe.db.exists("Folio", {"reservation": reservation, "status": "Closed"}):
		frappe.throw(_("The invoice is already issued, so its address cannot be changed."))
	frappe.db.set_value("Reservation", reservation, "sr_bill_address", choice)
	frappe.get_doc("Reservation", reservation).add_comment("Info", _("Invoice address set to {0}.").format(_(choice)))
	return buyer(reservation)
