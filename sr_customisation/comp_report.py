"""Complimentary report: what was given free, its value at the normal price, who approved it and why.

Three sources, all already recorded by Kamra and sr_customisation:
- Rooms: stays marked complimentary on the booking (value = what the room, meal and extra guests would have cost);
- Food: restaurant bills marked NC (value = the bill total; split into Food and Soft drinks & beverages by dish);
- Laundry: laundry orders marked complimentary.
Only Finance, Hotel Admin, the F&B and Revenue managers and administrators may read it.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate, today

ROLES = {"Finance", "Hotel Admin", "F&B Manager", "Revenue Manager", "System Manager", "Administrator"}


def _allowed():
	if not ROLES & set(frappe.get_roles()):
		frappe.throw(_("Only Finance, Hotel Admin and the managers can see the complimentary report."), frappe.PermissionError)


@frappe.whitelist()
def report(property: str, from_date: str | None = None, to_date: str | None = None):
	_allowed()
	from kamra.authz import assert_property_access
	from sr_customisation import pos_view

	assert_property_access(property)
	to_date = to_date or today()
	from_date = from_date or str(getdate(to_date).replace(day=1))
	rows = []
	for r in frappe.get_all(
			"Reservation",
			filters={"property": property, "sr_is_comp": 1, "check_in_date": ["between", [from_date, to_date]],
			         "status": ["not in", ["Cancelled", "No Show"]]},
			fields=["name", "guest_name", "room", "check_in_date", "nights", "sr_comp_value", "sr_comp_by", "sr_comp_reason", "sr_comp_plan"]):
		rows.append({"date": str(r.check_in_date), "department": "Rooms", "ref": r.name, "guest": r.guest_name,
		             "room": frappe.db.get_value("Room", r.room, "room_number") if r.room else None,
		             "detail": f"{r.nights} night(s)" + (f" · {r.sr_comp_plan}" if r.sr_comp_plan else ""), "value": flt(r.sr_comp_value), "approved_by": r.sr_comp_by,
		             "reason": r.sr_comp_reason})
	cache: dict = {}
	for o in frappe.get_all(
			"POS Order",
			filters={"property": property, "nc": 1, "status": ["!=", "Cancelled"]},
			fields=["name", "outlet", "business_date", "creation", "nc_authorized_by", "nc_note", "reservation", "room",
			        "guest", "table_no"]):
		# an NC bill has its total set to zero, so the value is worked out from the dishes on it;
		# the business date is only set when the bill closes, so an open NC bill uses the day it was taken
		day = str(o.business_date or o.creation)[:10]
		if not (str(from_date) <= day <= str(to_date)):
			continue
		info = pos_view._order_info(o.name, cache) or {}
		food, bev = flt(info.get("food")), flt(info.get("bev"))
		total = food + bev
		parts = [("Food", total)] if not (food and bev) else [
			("Food", round(total * food / (food + bev), 2)), ("Soft drinks & beverages", 0.0)]
		if len(parts) == 2:
			parts[1] = ("Soft drinks & beverages", round(total - parts[0][1], 2))
		elif bev and not food:
			parts = [("Soft drinks & beverages", total)]
		who = frappe.db.get_value("Reservation", o.reservation, "guest_name") if o.reservation else None
		for dept, val in parts:
			rows.append({"date": day, "department": dept, "ref": o.name, "guest": who or o.guest,
			             "room": frappe.db.get_value("Room", o.room, "room_number") if o.room else None,
			             "detail": f"{info.get('outlet') or o.outlet}" + (f" · table {o.table_no}" if o.table_no else ""),
			             "value": val, "approved_by": o.nc_authorized_by, "reason": o.nc_note})
	for l in frappe.get_all(
			"Laundry Order", filters={"property": property, "complimentary": 1,
			                          "creation": ["between", [f"{from_date} 00:00:00", f"{to_date} 23:59:59"]]},
			fields=["name", "total", "creation", "reservation", "room", "sr_comp_by", "sr_comp_reason"]):
		who = frappe.db.get_value("Reservation", l.reservation, "guest_name") if l.reservation else None
		rows.append({"date": str(l.creation)[:10], "department": "Laundry", "ref": l.name, "guest": who,
		             "room": frappe.db.get_value("Room", l.room, "room_number") if l.room else None,
		             "detail": "", "value": flt(l.total), "approved_by": l.sr_comp_by, "reason": l.sr_comp_reason})
	rows.sort(key=lambda r: (r["date"], r["department"]))
	by_dept, by_who = {}, {}
	for r in rows:
		by_dept[r["department"]] = round(by_dept.get(r["department"], 0) + r["value"], 2)
		k = r["approved_by"] or "-"
		by_who[k] = round(by_who.get(k, 0) + r["value"], 2)
	return {"from_date": from_date, "to_date": to_date, "rows": rows, "by_department": by_dept, "by_approver": by_who,
	        "total": round(sum(r["value"] for r in rows), 2)}


@frappe.whitelist()
def approvers(property: str):
	"""The people who may approve a complimentary (the property's rate approvers: MD Sir, GM Sir)."""
	from sr_customisation.rates import _approvers
	return _approvers(property)


@frappe.whitelist(methods=["POST"])
def collect_laundry(**kw):
	"""Free laundry for a guest needs an approver from the list and a reason; both are kept on the order."""
	import kamra.laundry as kl
	kw.pop("cmd", None)
	order = kw.get("order")
	comp = cint(kw.get("complimentary")) or (cint(frappe.db.get_value("Laundry Order", order, "complimentary")) if order else 0)
	by = (kw.pop("sr_comp_by", None) or "").strip()
	reason = (kw.pop("sr_comp_reason", None) or "").strip()[:140]
	is_house = (kw.get("order_type") == "House")
	if comp and not is_house:
		prop = kw.get("property") or frappe.db.get_value("Laundry Order", order, "property")
		if by not in approvers(prop):
			frappe.throw(_("A complimentary needs an approver: {0}.").format(", ".join(approvers(prop))))
		if not reason:
			frappe.throw(_("Write the reason it is complimentary."))
	res = kl.collect_laundry(**kw)
	if comp and not is_house and isinstance(res, dict) and res.get("order"):
		frappe.db.set_value("Laundry Order", res["order"], {"sr_comp_by": by, "sr_comp_reason": reason})
	return res
