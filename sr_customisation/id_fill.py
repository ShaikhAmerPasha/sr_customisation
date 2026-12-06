"""The desk confirms that the name on a scanned ID is the guest's name: put it on the guest and the booking."""

import frappe
from frappe import _

from kamra.authz import require_perm


@frappe.whitelist(methods=["POST"])
@require_perm("Reservation", "guided_check_in")
def use_card_name(reservation: str, full_name: str):
	"""Set the guest's name (and the booking's copy of it) to the name on their ID."""
	name = " ".join((full_name or "").split())[:140]
	if len(name) < 2:
		frappe.throw(_("The name on the ID is empty."))
	row = frappe.db.get_value("Reservation", reservation, ["guest", "guest_name"])
	if not row:
		frappe.throw(_("Reservation {0} not found.").format(reservation))
	guest, was = row
	if not guest:
		frappe.throw(_("This booking has no guest profile."))
	frappe.db.set_value("Guest", guest, "full_name", name)
	frappe.db.set_value("Reservation", reservation, "guest_name", name)
	frappe.db.set_value("Folio", {"reservation": reservation, "folio_type": "Guest"}, "guest_name", name) \
		if frappe.get_meta("Folio").has_field("guest_name") else None
	frappe.get_doc("Reservation", reservation).add_comment(
		"Info", _("Guest name changed from {0} to {1}, as written on the ID.").format(was, name))
	return {"ok": True, "full_name": name}
