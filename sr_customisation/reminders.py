"""Timed requests on a stay: a wake-up call, an early breakfast, an airport pickup.

The desk adds one as a Stay Instruction (Kamra's own per-department note) with a kind and a due time. A job
that runs every minute rings the department's bell (with Kamra's alert sound) 15 minutes and 10 minutes
before it is due, again at the due time while it is still Open, and tells the Front Desk when it is still
Open 10 minutes late. Marking the instruction Done stops all of it.

WhatsApp: when a Meta WhatsApp connection and staff numbers are set up, `_whatsapp()` sends the same lines.
"""

from datetime import timedelta

import frappe
from frappe import _
from frappe.utils import get_datetime, now_datetime

import kamra.api as kamra_api
from kamra.authz import require_perm

# the kinds that matter; each starts with the department that normally handles it (the desk can change it)
KIND_DEPARTMENT = {
	"Wake-up call": "Front Desk",
	"Early breakfast": "F&B",
	"Airport pickup": "Transport",
}
KINDS = (*KIND_DEPARTMENT, "Other")

# which bell (module) a department's alert goes to
MODULE = {
	"Front Desk": "front-desk", "Housekeeping": "housekeeping", "F&B": "fnb",
	"Concierge": "operations", "Transport": "operations", "Maintenance": "operations", "Security": "operations",
}

SNOOZE_MINUTES = (5, 10, 15)
RING_WINDOW_HOURS = 12  # an alarm nobody answered for this long stops ringing (the request stays Open and flagged late)

# stage, minutes from the due time (negative = before)
STAGES = (("t15", -15), ("t10", -10), ("t0", 0), ("late", 10))


@frappe.whitelist()
@require_perm("Reservation", "follow_instructions")
def instructions(reservation: str):
	"""Kamra's instruction rows plus the kind and due time of each."""
	rows = kamra_api._stay_instruction_rows(reservation)
	extra = {r.name: r for r in frappe.get_all(
		"Stay Instruction", filters={"parent": reservation, "parenttype": "Reservation"},
		fields=["name", "sr_kind", "sr_due_at"])}
	for r in rows:
		e = extra.get(r["name"])
		r["kind"] = e.sr_kind if e else None
		r["due_at"] = str(e.sr_due_at)[:16] if e and e.sr_due_at else None
	return rows


@frappe.whitelist(methods=["POST"])
@require_perm("Reservation", "handle_stays")
def add_instruction(reservation: str, department: str, instruction: str, kind: str | None = None,
                    due_at: str | None = None):
	if kind and kind not in KINDS:
		frappe.throw(_("Unknown kind of request."))
	if kind in KIND_DEPARTMENT and not due_at:
		frappe.throw(_("Set the date and time for the {0}.").format(_(kind)))
	if due_at and get_datetime(due_at) < now_datetime() - timedelta(minutes=5):
		frappe.throw(_("That time has already passed."))
	kamra_api.add_stay_instruction(reservation, department, instruction)
	row = frappe.db.get_value(
		"Stay Instruction", {"parent": reservation, "parenttype": "Reservation"}, "name", order_by="idx desc")
	if row and (kind or due_at):
		frappe.db.set_value("Stay Instruction", row, {
			"sr_kind": kind or None, "sr_due_at": get_datetime(due_at) if due_at else None,
			"sr_alerts_sent": "",
		}, update_modified=False)
	return instructions(reservation)


def _line(stage: str, r) -> str:
	from kamra.notifications import room_no

	what = r.sr_kind or _("Request")
	where = f" - Room {room_no(r.room)}" if r.room else ""
	who = f" ({r.guest_name})" if r.guest_name else ""
	at = get_datetime(r.sr_due_at).strftime("%H:%M")
	note = f": {r.instruction}" if r.instruction and r.instruction != r.sr_kind else ""
	head = {
		"t15": f"In 15 min, {at}: {what}",
		"t10": f"In 10 min, {at}: {what}",
		"t0": f"NOW {at}: {what}",
		"late": f"NOT DONE, was due {at}: {what}",
	}[stage]
	return f"{head}{where}{who}{note}"[:240]


def _send(stage: str, r) -> None:
	from kamra.notifications import record

	route = f"/reservations?open={r.parent}"
	text = _line(stage, r)
	record(r.property, MODULE.get(r.department, "front-desk"), text, doctype="Reservation", name=r.parent, route=route)
	if stage == "late" and MODULE.get(r.department) != "front-desk":
		record(r.property, "front-desk", text, doctype="Reservation", name=r.parent, route=route)
	_whatsapp(stage, r, text)


def _whatsapp(stage: str, r, text: str) -> None:
	"""Staff WhatsApp: not connected yet (needs a Meta WhatsApp connection, an approved template and the
	department's phone numbers). Kept as one seam so the bell alerts above work without it."""
	return


def run(now=None) -> None:
	"""Every minute: send the alert each open timed request is due for."""
	now = get_datetime(now) if now else now_datetime()
	rows = frappe.db.sql(
		"""select si.name, si.parent, si.department, si.instruction, si.sr_kind, si.sr_due_at,
		          si.sr_alerts_sent, r.room, r.guest_name, r.property
		   from `tabStay Instruction` si join `tabReservation` r on r.name = si.parent
		   where si.parenttype = 'Reservation' and si.status = 'Open' and si.sr_due_at is not null
		     and si.sr_due_at between %s and %s and r.status in ('Confirmed', 'Checked In')""",
		(now - timedelta(minutes=60), now + timedelta(minutes=16)), as_dict=True)
	for r in rows:
		sent = {s for s in (r.sr_alerts_sent or "").split(",") if s}
		minutes = (now - get_datetime(r.sr_due_at)).total_seconds() / 60  # negative before the due time
		due_now = [k for k, off in STAGES if minutes >= off and k not in sent]
		if not due_now:
			continue
		# a stage the job was too late for (it was down, or the request was added late) is skipped
		# quietly: only the latest stage that is due rings
		frappe.db.set_value("Stay Instruction", r.name, "sr_alerts_sent", ",".join(sorted(sent | set(due_now))),
		                    update_modified=False)
		try:
			_send(due_now[-1], r)
		except Exception:
			frappe.log_error(title=f"Request alert failed: {r.parent}")
	if rows:
		frappe.db.commit()


@frappe.whitelist()
@require_perm("Reservation", "follow_instructions")
def ringing(property: str) -> list[dict]:
	"""The timed requests that are ringing now: Open, past their due time, not snoozed, on a live stay.

	The desk screen keeps asking; it sounds the alarm while this list is not empty. Stopping (Kamra's own
	"mark Done") or snoozing takes a request off the list."""
	from kamra.crs import assert_property_access
	from kamra.notifications import room_no

	if not (property or "").strip():
		frappe.throw(_("Property is required."))
	assert_property_access(property)
	now = now_datetime()
	rows = frappe.db.sql(
		"""select si.name as `row`, si.parent as reservation, si.department, si.instruction, si.sr_kind as kind,
		          si.sr_due_at as due_at, r.room, r.guest_name
		   from `tabStay Instruction` si join `tabReservation` r on r.name = si.parent
		   where si.parenttype = 'Reservation' and si.status = 'Open' and si.sr_due_at is not null
		     and si.sr_due_at <= %(now)s and si.sr_due_at >= %(since)s
		     and (si.sr_snooze_until is null or si.sr_snooze_until <= %(now)s)
		     and r.status in ('Confirmed', 'Checked In') and r.property = %(p)s
		   order by si.sr_due_at""",
		{"now": now, "since": now - timedelta(hours=RING_WINDOW_HOURS), "p": property}, as_dict=True)
	return [{
		"row": r.row, "reservation": r.reservation, "kind": r.kind or _("Request"), "department": r.department,
		"instruction": r.instruction if r.instruction and r.instruction != r.kind else "",
		"room": room_no(r.room) if r.room else "", "guest": r.guest_name or "",
		"due_at": str(r.due_at)[:16], "minutes_late": int((now - get_datetime(r.due_at)).total_seconds() // 60),
	} for r in rows]


@frappe.whitelist(methods=["POST"])
@require_perm("Reservation", "follow_instructions")
def snooze(reservation: str, row: str, minutes: int = 5) -> dict:
	"""Stop the alarm for a few minutes; it rings again when the time is up unless the request is Done."""
	minutes = int(minutes)
	if minutes not in SNOOZE_MINUTES:
		frappe.throw(_("Snooze for {0} minutes.").format(" or ".join(str(m) for m in SNOOZE_MINUTES)))
	from kamra.crs import assert_property_access

	assert_property_access(frappe.db.get_value("Reservation", reservation, "property") or "")
	if not frappe.db.exists("Stay Instruction", {"name": row, "parent": reservation, "parenttype": "Reservation",
	                                              "status": "Open"}):
		frappe.throw(_("That request is not open on this stay."))
	until = now_datetime() + timedelta(minutes=minutes)
	frappe.db.set_value("Stay Instruction", row, "sr_snooze_until", until, update_modified=False)
	return {"until": str(until)[:16]}
