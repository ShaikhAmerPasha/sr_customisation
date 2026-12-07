"""Room tables for the restaurant floor: R1, R2 ... by position of the room in the property's room list.

Rooms are sorted by room number (101 = R1, 102 = R2 ...). The floor shows an R tile only for a room that has a
checked-in guest; this endpoint only gives each room its number, so the number does not change when other rooms
are vacant. Nothing is stored.
"""

import frappe

from kamra.authz import require_perm

MAX_ROOM_TABLES = 30


def _key(number: str) -> tuple:
	"""Numeric room numbers sort as numbers (9 before 10), anything else after, as text."""
	n = str(number or "")
	return (0, int(n), n) if n.isdigit() else (1, 0, n)


@frappe.whitelist()
@require_perm("POS Order", "take_orders")
def numbers(property: str) -> dict[str, int]:
	"""{room id: n} for the first MAX_ROOM_TABLES rooms of the property, sorted by room number."""
	from kamra.crs import assert_property_access

	assert_property_access(property)
	rooms = frappe.get_all("Room", filters={"property": property}, fields=["name", "room_number"])
	rooms.sort(key=lambda r: _key(r.room_number))
	return {r.name: i + 1 for i, r in enumerate(rooms[:MAX_ROOM_TABLES])}
