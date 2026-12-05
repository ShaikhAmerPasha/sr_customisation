"""A dirty room cannot be given to a guest, on any date, until housekeeping marks it Clean.

The hotel never assigns a dirty room, and Kamra only warns. This makes it a rule on the Reservation itself, so it
holds for every way a room is chosen: assigning at check-in, the room move screen, the tape chart, a walk-in, a
group check-in. There is no override. A guest who already holds a room keeps it when housekeeping later marks it
dirty (stayover cleaning); only choosing a room, moving, or checking in is checked.
"""

import frappe
from frappe import _

import kamra.api as kamra_api

NOT_READY = ("Dirty", "Out of Order")


def problem(room: str | None, status: str) -> str | None:
	"""Why this room cannot be given to the guest, or None when it can."""
	if not room or status not in ("Confirmed", "Checked In"):
		return None
	hk, number = frappe.db.get_value("Room", room, ["housekeeping_status", "room_number"]) or (None, None)
	if hk == "Dirty":
		return _("Room {0} is dirty. Ask housekeeping to clean it first, or pick a clean room.").format(number or room)
	if hk == "Out of Order":
		return _("Room {0} is out of order. Pick another room.").format(number or room)
	return None


def validate(doc, method=None):
	"""Reservation validate: a new room, or the check-in itself, must be into a room that is ready."""
	flags = frappe.flags
	if flags.get("kamra_checkin_steps_off") or flags.get("sr_skip_room_ready") or flags.get("in_migrate") \
			or flags.get("in_install") or flags.get("in_import") or flags.get("in_test"):
		return
	if not doc.get("room") or doc.status not in ("Confirmed", "Checked In"):
		return
	before = None if doc.is_new() else doc.get_doc_before_save()
	room_changed = before is None or before.room != doc.room
	# the check-in itself (Confirmed -> Checked In). Reinstating a checked-out or no-show stay is not a new room choice.
	checking_in = bool(before) and before.status == "Confirmed" and doc.status == "Checked In"
	if not (room_changed or checking_in):
		return
	msg = problem(doc.room, doc.status)
	if msg:
		frappe.throw(msg, title=_("Room not ready"))


@frappe.whitelist()
def movable_rooms(**kw):
	"""Kamra's room list for a move, with each room that cannot take this guest now marked `sr_blocked`."""
	kw.pop("cmd", None)
	rooms = kamra_api.movable_rooms(**kw)
	status = frappe.db.get_value("Reservation", kw.get("reservation"), "status")
	active = status in ("Confirmed", "Checked In")
	for r in rooms:
		r["sr_blocked"] = int(active and r.get("housekeeping_status") in NOT_READY)
	return rooms
