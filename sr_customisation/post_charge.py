"""Post tonight's room charge now, without waiting for night audit.

Night audit posts each in-house guest's room night when the day closes. The desk sometimes needs the charge on
the folio earlier (to settle a bill, to show the guest the total). This posts the same line through Kamra's own
posting code, once: night audit and check-out skip a night that is already posted.
"""

import frappe
from frappe import _
from frappe.utils import getdate

from kamra.authz import require_perm


@frappe.whitelist(methods=["POST"])
@require_perm("Folio", "bill")
def post_room_charge_now(reservation: str, pin: str | None = None) -> dict:
	"""Post the room charge of the night the stay is on. A checked-in stay only; asking twice posts once."""
	from kamra.authz import require_cashier_pin
	from kamra.business_date import get_business_date
	from kamra.folio import _recalculate, open_folio, post_room_night

	res = frappe.get_doc("Reservation", reservation)
	if res.status != "Checked In":
		frappe.throw(_("Room charges can be posted for a guest who is checked in."))
	require_cashier_pin(res.property, pin)
	# the business date lags the calendar when night audit has not run; never post before the stay begins
	night = max(getdate(get_business_date(res.property)), getdate(res.check_in_date))
	if night >= getdate(res.check_out_date):
		frappe.throw(_("No night is left to charge on this stay."))
	folio_name = open_folio(res)
	posted = bool(post_room_night(res, str(night)))
	folio = frappe.get_doc("Folio", folio_name)
	if posted:
		_recalculate(folio)
		folio.save(ignore_permissions=True)
		res.add_comment("Info", _("Room charge for {0} posted by hand before night audit.").format(night))
	return {"night": str(night), "posted": posted, "folio": folio_name, "balance": folio.balance}
