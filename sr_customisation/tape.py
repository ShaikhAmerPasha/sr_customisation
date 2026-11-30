"""Tape chart bars carry what the desk wants to see when the mouse rests on one: the details of the booking
(guests, nights, rate, company, phone, requests, open instructions, group) in one go, so the chart needs no
call per bar."""

import frappe
from frappe.utils import flt

import kamra.api as kamra_api


@frappe.whitelist()
def tape_chart(**kw):
	kw.pop("cmd", None)
	data = kamra_api.tape_chart(**kw)
	bars = [b for r in data.get("rooms", []) for b in r.get("bookings", [])]
	names = [b["name"] for b in bars]
	if not names:
		return data
	res = {r.name: r for r in frappe.get_all(
		"Reservation", filters={"name": ["in", names]},
		fields=["name", "guest", "children", "nights", "meal_plan", "special_requests", "internal_remarks",
		        "sr_agreed_rate_typed", "sr_rate_tax_mode", "sr_is_comp", "sr_comp_by", "advance_paid", "amount_after_tax", "channel",
		        "company", "group_booking"])}
	phones = {g.name: g.phone for g in frappe.get_all(
		"Guest", filters={"name": ["in", [r.guest for r in res.values() if r.guest]]}, fields=["name", "phone"])}
	companies = {c.name: c.company_name for c in frappe.get_all(
		"Corporate Account", filters={"name": ["in", [r.company for r in res.values() if r.company]]},
		fields=["name", "company_name"])}
	groups = {g.name: g.group_name for g in frappe.get_all(
		"Group Booking", filters={"name": ["in", [r.group_booking for r in res.values() if r.group_booking]]},
		fields=["name", "group_name"])}
	group_rooms = dict(frappe.db.sql(
		"""select group_booking, count(*) from `tabReservation`
		   where group_booking in %s and status not in ('Cancelled', 'No Show') group by group_booking""",
		(list({r.group_booking for r in res.values() if r.group_booking}) or ["-"],)))
	open_req = {}
	for i in frappe.get_all(
			"Stay Instruction", filters={"parent": ["in", names], "parenttype": "Reservation", "status": "Open"},
			fields=["parent", "department", "instruction", "sr_kind", "sr_due_at"], order_by="idx asc"):
		open_req.setdefault(i.parent, []).append({
			"department": i.department, "text": i.instruction, "kind": i.sr_kind,
			"due_at": str(i.sr_due_at)[:16] if i.sr_due_at else None})
	for b in bars:
		r = res.get(b["name"])
		if not r:
			continue
		b["tip"] = {
			"children": r.children, "nights": r.nights,
			"meal_plan": (r.meal_plan or "").split("-")[-1] or None,
			"comp": r.sr_comp_by if r.sr_is_comp else None,
			"agreed_rate": flt(r.sr_agreed_rate_typed) or None, "tax_mode": r.sr_rate_tax_mode,
			"advance_paid": flt(r.advance_paid), "total": flt(r.amount_after_tax),
			"phone": phones.get(r.guest), "company": companies.get(r.company),
			"channel": r.channel, "special_requests": r.special_requests,
			"internal_remarks": r.internal_remarks,
			"group": groups.get(r.group_booking), "group_rooms": group_rooms.get(r.group_booking),
			"requests": open_req.get(b["name"], []),
		}
	return data
