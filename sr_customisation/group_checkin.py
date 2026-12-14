"""Group check-in with the front-desk rule: a room is checked in only when its main guest has name, phone and ID and the card is signed.

Kamra's own group check-in checks every waiting room in at once and leaves the IDs to "finish later". Here a room
that is not ready is skipped, with the reason shown, and stays Confirmed. Nothing else changes: the same call checks the
ready rooms in. `group_check_in` replaces Kamra's call of the same name, so every button that checks a group in
follows the rule. `group_rooms` feeds the group check-in screen.
"""

import frappe
from frappe import _

import kamra.api as kamra_api
from kamra.authz import require_perm
from kamra.business_date import get_business_date

from sr_customisation.stay_rules import card_signed, check_in_problem, main_guest_has_id


def id_ok(reservation: str) -> bool:
	"""The room can check in: the main guest has name, phone and ID, and the registration card is signed."""
	return not check_in_problem(reservation)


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
		out["skipped"].append({"reservation": a.name, "guest_name": a.guest_name, "reason": check_in_problem(a.name)})
		out["results"].append({"reservation": a.name, "skipped": check_in_problem(a.name)})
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
			"id_ok": id_ok(a.name), "problem": check_in_problem(a.name), "has_id": main_guest_has_id(a.name), "payer": bill.get("payer"), "payer_options": options,
			"card_signed": card_signed(a.name),
			"pending": len((f or {}).get("pending_backfill") or []),
		})
	return rows
