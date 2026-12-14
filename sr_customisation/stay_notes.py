"""What sr_customisation adds to a reservation, for the reservation page.

Read with the same permission as Kamra's own reservation detail; changing the
internal remarks needs the permission that lets staff handle a stay.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt
from kamra.authz import require_perm

_FIELDS = (
	"agreed_rate", "sr_agreed_rate_typed", "sr_rate_tax_mode", "sr_system_rate", "rate_approved_by",
	"rate_discount_reason", "gst_number", "internal_remarks", "meal_plan", "sr_discount_percent",
	"sr_is_comp", "sr_comp_by", "sr_comp_reason", "sr_comp_plan", "sr_comp_value", "sr_youth",
)


def _bill_address(reservation: str) -> dict:
	from sr_customisation.invoice_address import buyer
	return buyer(reservation)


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
		"meal_included": bool(d.meal_plan),
		"system_rate": system or None,
		"discount_pct": d.sr_discount_percent if typed > 0 else None,
		"approved_by": d.rate_approved_by or None,
		"reason": d.rate_discount_reason or None,
		"gst_number": d.gst_number or None,
		"pan_number": d.gst_number[2:12] if d.gst_number and len(d.gst_number) >= 12 else None,
		"internal_remarks": d.internal_remarks or "",
		"complimentary": bool(d.sr_is_comp), "comp_by": d.sr_comp_by, "comp_reason": d.sr_comp_reason, "comp_plan": d.sr_comp_plan,
		"comp_value": flt(d.sr_comp_value) or None,
		"bill_address": _bill_address(reservation),
		"youth": cint(d.sr_youth),  # of the adults Kamra counts: guests aged 12-17
	}


@frappe.whitelist()
@require_perm("Reservation", "view_stays")
def youth_of(names: str) -> dict:
	"""{reservation: youth count} for the stays a screen lists (comma separated, at most 300); stays without youth are left out."""
	from kamra.crs import assert_property_access

	names = [n for n in (names or "").split(",") if n.strip()][:300]
	if not names:
		return {}
	rows = frappe.get_all("Reservation", filters={"name": ("in", names), "sr_youth": (">", 0)}, fields=["name", "sr_youth", "property"])
	ok = {}
	for p in {r.property for r in rows}:
		try:
			assert_property_access(p)
			ok[p] = True
		except frappe.PermissionError:
			pass  # a property this user may not see: its stays are left out, the rest still answer
	return {r.name: cint(r.sr_youth) for r in rows if ok.get(r.property)}


@frappe.whitelist(methods=["POST"])
@require_perm("Reservation", "handle_stays")
def set_internal_remarks(reservation: str, remarks: str = ""):
	remarks = (remarks or "").strip()
	if len(remarks) > 2000:
		frappe.throw(_("Internal remarks can be up to 2000 characters."))
	frappe.db.set_value("Reservation", reservation, "internal_remarks", remarks or None)
	frappe.get_doc("Reservation", reservation).add_comment("Comment", _("Internal remarks updated: {0}").format(remarks or "-"))
	return remarks


@frappe.whitelist()
@require_perm("Reservation", "view_stays")
def group_bill(group_booking: str | None = None, folio: str | None = None):
	"""One view of a group's money: the group folio's totals, and for every room what sits on the
	group folio and what the guest owes on their own folio (extras)."""
	if not group_booking and folio:
		group_booking = frappe.db.get_value("Folio", folio, "group_booking")
	if not group_booking:
		frappe.throw(_("This folio is not part of a group."))
	g = frappe.db.get_value(
		"Group Booking", group_booking,
		["name", "group_name", "check_in_date", "check_out_date", "status", "master_reservation", "master_pays"],
		as_dict=True)
	gf = frappe.db.get_value(
		"Folio", {"group_booking": group_booking, "folio_type": "Group", "status": ["!=", "Cancelled"]},
		["name", "status", "charges_total", "tax_total", "grand_total", "payments_total", "balance"],
		as_dict=True, order_by="creation desc")
	on_group = {}
	if gf:
		for r in frappe.get_all("Folio Charge", filters={"parent": gf.name}, fields=["reservation", "total"]):
			on_group[r.reservation] = on_group.get(r.reservation, 0) + flt(r.total)
	rooms = []
	for r in frappe.get_all(
			"Reservation", filters={"group_booking": group_booking, "status": ["not in", ["Cancelled", "No Show"]]},
			fields=["name", "guest_name", "room", "room_type", "status"], order_by="creation asc"):
		own = frappe.db.get_value("Folio", {"reservation": r.name, "folio_type": "Guest"}, ["name", "balance"], as_dict=True)
		rooms.append({
			"reservation": r.name, "guest": r.guest_name, "status": r.status,
			"room": frappe.db.get_value("Room", r.room, "room_number") if r.room else None,
			"room_type": frappe.db.get_value("Room Type", r.room_type, "room_type_name") if r.room_type else None,
			"main": r.name == g.master_reservation,
			"on_group_folio": round(on_group.get(r.name, 0), 2),
			"own_folio": own.name if own else None, "own_balance": round(flt(own.balance), 2) if own else 0,
		})
	return {
		"group": g, "folio": gf.name if gf else None, "folio_status": gf.status if gf else None,
		"totals": {"charges": flt(gf.charges_total), "tax": flt(gf.tax_total), "total": flt(gf.grand_total),
		           "paid": flt(gf.payments_total), "balance": flt(gf.balance)} if gf else None,
		"unassigned": round(on_group.get(None, 0) + on_group.get("", 0), 2),
		"rooms": rooms,
	}
