"""Group check-in with the ID rule: a room is checked in only when at least one guest in it has an ID.

Kamra's own group check-in checks every waiting room in at once and leaves the IDs to "finish later". Here a room
with no ID is skipped, with the reason shown, and stays Confirmed. Nothing else changes: the same call checks the
ready rooms in. `group_check_in` replaces Kamra's call of the same name, so every button that checks a group in
follows the rule. `group_rooms` feeds the group check-in screen.
"""

import frappe
from frappe import _

import kamra.api as kamra_api
from kamra.authz import require_perm
from kamra.business_date import get_business_date

NEEDS_ID = "ID needed: add at least one guest's ID for this room"


def id_ok(reservation: str) -> bool:
	"""At least one guest in the room has an ID: the main guest's number or photo, or an occupant's."""
	res = frappe.get_doc("Reservation", reservation)
	guest = frappe.get_doc("Guest", res.guest) if res.guest else None
	if guest and (guest.get("id_number") or guest.get("id_file")):
		return True
	if res.get("id_document"):
		return True
	return any(o.id_number or o.get("id_file") for o in (res.get("occupants") or []))


def _arrivals(group_booking: str, reservations=None) -> list[dict]:
	gb = frappe.get_doc("Group Booking", group_booking)
	today = get_business_date(gb.property)
	filters = {"group_booking": gb.name, "status": "Confirmed", "check_in_date": ("<=", today)}
	if reservations:
		if isinstance(reservations, str):
			reservations = frappe.parse_json(reservations)
		filters["name"] = ("in", list(reservations))
	return frappe.get_all("Reservation", filters=filters, order_by="creation asc",
	                      fields=["name", "guest_name", "room", "room_type", "guest", "check_in_date"])


@frappe.whitelist(methods=["POST"])
def group_check_in(group_booking: str, reservations=None, **kw):
	kw.pop("cmd", None)
	arrivals = _arrivals(group_booking, reservations)
	ready = [a.name for a in arrivals if id_ok(a.name)]
	blocked = [a for a in arrivals if a.name not in ready]
	if ready:
		out = kamra_api.group_check_in(group_booking, reservations=ready)
	else:
		out = {"checked_in": [], "skipped": [], "to_finish": 0, "results": [],
		       "business_date": str(get_business_date(frappe.db.get_value("Group Booking", group_booking, "property")))}
	for a in blocked:
		out["skipped"].append({"reservation": a.name, "guest_name": a.guest_name, "reason": _(NEEDS_ID)})
		out["results"].append({"reservation": a.name, "skipped": _(NEEDS_ID)})
	return out


@frappe.whitelist()
@require_perm("Group Booking", "manage_group")
def group_rooms(group_booking: str):
	"""One row per room waiting to check in: the guest, the room, ID, who pays, signed card."""
	from kamra.checkin import checkin_flow

	rows = []
	for a in _arrivals(group_booking):
		try:
			f = checkin_flow(a.name)
		except Exception:
			f = None
		bill = (f or {}).get("billing") or {}
		options = [p for p in bill.get("options", []) if p == "Guest"
		           or (p == "Company" and bill.get("company")) or (p == "Group" and bill.get("group_booking"))
		           or (p.startswith("OTA") and (bill.get("source") == "OTA" or bill.get("ota_ref")))]
		rows.append({
			"reservation": a.name, "guest_name": a.guest_name, "room": a.room,
			"room_number": frappe.db.get_value("Room", a.room, "room_number") if a.room else None,
			"id_ok": id_ok(a.name), "payer": bill.get("payer"), "payer_options": options,
			"card_signed": bool(((f or {}).get("grc") or {}).get("signed")),
			"pending": len((f or {}).get("pending_backfill") or []),
		})
	return rows
