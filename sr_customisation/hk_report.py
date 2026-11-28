"""Dirty rooms: a list for the Housekeeping Board and an Excel report of it."""

from datetime import datetime
from io import BytesIO

import frappe
from frappe import _
from frappe.utils import get_datetime, now_datetime
from kamra.authz import require_perm


def _rows(property: str) -> list[dict]:
	from kamra.crs import assert_property_access

	assert_property_access(property)
	now = now_datetime()
	rooms = frappe.get_all(
		"Room", filters={"property": property, "housekeeping_status": "Dirty"},
		fields=["name", "room_number", "floor", "room_type", "modified"])
	tasks = {}
	for t in frappe.get_all(
			"Housekeeping Task", filters={"property": property, "status": ["in", ["Pending", "In Progress"]]},
			fields=["room", "task_type", "status", "assigned_to_user"], order_by="creation asc"):
		tasks.setdefault(t.room, t)
	names = {u.name: u.full_name for u in frappe.get_all(
		"User", filters={"name": ["in", list({t.assigned_to_user for t in tasks.values() if t.assigned_to_user})]},
		fields=["name", "full_name"])} if tasks else {}
	out = []
	for r in rooms:
		last = frappe.get_all(
			"Reservation", filters={"room": r.name, "status": "Checked Out", "actual_check_out": ["is", "set"]},
			fields=["actual_check_out"], order_by="actual_check_out desc", limit=1)
		last_out = get_datetime(last[0].actual_check_out) if last else None
		# Kamra does not keep a separate "dirty since" time, so the room's last change is used
		since = get_datetime(r.modified)
		waited = max(int((now - since).total_seconds() // 60), 0)
		after_checkout = bool(last_out) and 0 <= (since - last_out).total_seconds() <= 600
		t = tasks.get(r.name)
		out.append({
			"room": r.room_number, "floor": r.floor or "", "room_type": (r.room_type or "").split("-")[-1],
			"last_checkout": last_out.strftime("%Y-%m-%d %H:%M") if last_out else None,
			"dirty_since": since.strftime("%Y-%m-%d %H:%M"), "waiting_minutes": waited,
			"reason": _("Guest checked out") if after_checkout else _("Marked dirty by hand, or moved out of service"),
			"task": t.status if t else None, "task_type": t.task_type if t else None,
			"assigned_to": names.get(t.assigned_to_user) if t and t.assigned_to_user else None,
		})
	out.sort(key=lambda x: -x["waiting_minutes"])
	return out


@frappe.whitelist()
@require_perm("Room", "view_board")
def dirty_rooms(property: str):
	return {"generated": now_datetime().strftime("%Y-%m-%d %H:%M"), "rooms": _rows(property)}


@frappe.whitelist(methods=["GET"])
@require_perm("Room", "view_board")
def dirty_rooms_xlsx(property: str):
	"""The dirty rooms as an Excel file, longest waiting first."""
	from openpyxl import Workbook
	from openpyxl.styles import Font

	rows = _rows(property)
	now = now_datetime()
	wb = Workbook()
	ws = wb.active
	ws.title = "Dirty rooms"
	ws["A1"] = "Dirty room report"
	ws["A1"].font = Font(bold=True, size=14)
	ws["A2"], ws["B2"] = "Property", frappe.db.get_value("Property", property, "property_name") or property
	ws["A3"], ws["B3"] = "Generated", now.strftime("%Y-%m-%d %H:%M")
	heads = ["Room", "Floor", "Room type", "Last checkout date", "Last checkout time", "Dirty since date",
	         "Dirty since time", "Waiting (hh:mm)", "Waiting (minutes)", "Reason", "Cleaning task", "Assigned to"]
	for c, h in enumerate(heads, 1):
		cell = ws.cell(row=5, column=c, value=h)
		cell.font = Font(bold=True)
	for i, r in enumerate(rows, 6):
		lc = r["last_checkout"].split(" ") if r["last_checkout"] else ["", ""]
		ds = r["dirty_since"].split(" ")
		m = r["waiting_minutes"]
		for c, v in enumerate([
				r["room"], r["floor"], r["room_type"], lc[0], lc[1], ds[0], ds[1], f"{m // 60}:{m % 60:02d}", m,
				r["reason"], r["task"] or "", r["assigned_to"] or ""], 1):
			ws.cell(row=i, column=c, value=v)
	for col, w in zip("ABCDEFGHIJKL", (8, 7, 11, 18, 18, 16, 16, 16, 17, 46, 14, 20), strict=True):
		ws.column_dimensions[col].width = w
	ws.freeze_panes = "A6"
	buf = BytesIO()
	wb.save(buf)
	frappe.response["filename"] = f"dirty-rooms-{now.strftime('%Y-%m-%d-%H-%M')}.xlsx"
	frappe.response["filecontent"] = buf.getvalue()
	frappe.response["type"] = "binary"
