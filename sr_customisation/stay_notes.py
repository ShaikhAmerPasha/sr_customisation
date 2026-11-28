"""What sr_customisation adds to a reservation, for the reservation page.

Read with the same permission as Kamra's own reservation detail; changing the
internal remarks needs the permission that lets staff handle a stay.
"""

import frappe
from frappe import _
from frappe.utils import flt
from kamra.authz import require_perm

_FIELDS = (
	"agreed_rate", "sr_agreed_rate_typed", "sr_rate_tax_mode", "sr_system_rate", "rate_approved_by",
	"rate_discount_reason", "gst_number", "internal_remarks", "meal_plan", "sr_discount_percent",
)


@frappe.whitelist()
@require_perm("Reservation", "view_stays")
def reservation_extras(reservation: str):
	d = frappe.db.get_value("Reservation", reservation, _FIELDS, as_dict=True)
	if not d:
		frappe.throw(_("Reservation {0} not found.").format(reservation))
	typed, system = flt(d.sr_agreed_rate_typed), flt(d.sr_system_rate)
	return {
		"agreed_rate": typed or None,
		"tax_mode": d.sr_rate_tax_mode or None,
		"meal_included": bool(d.meal_plan) and typed > 0,
		"system_rate": system or None,
		"discount_pct": d.sr_discount_percent if typed > 0 else None,
		"approved_by": d.rate_approved_by or None,
		"reason": d.rate_discount_reason or None,
		"gst_number": d.gst_number or None,
		"pan_number": d.gst_number[2:12] if d.gst_number and len(d.gst_number) >= 12 else None,
		"internal_remarks": d.internal_remarks or "",
	}


@frappe.whitelist(methods=["POST"])
@require_perm("Reservation", "handle_stays")
def set_internal_remarks(reservation: str, remarks: str = ""):
	remarks = (remarks or "").strip()
	if len(remarks) > 2000:
		frappe.throw(_("Internal remarks can be up to 2000 characters."))
	frappe.db.set_value("Reservation", reservation, "internal_remarks", remarks or None)
	frappe.get_doc("Reservation", reservation).add_comment("Comment", _("Internal remarks updated: {0}").format(remarks or "-"))
	return remarks
