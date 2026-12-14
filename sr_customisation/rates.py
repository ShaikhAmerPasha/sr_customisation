"""Agreed rate for the booking screen.

The desk types a nightly agreed rate, before or after tax; when a meal plan is
picked it covers the meal too. It is stored in Reservation.agreed_rate, which
Kamra's own pricing honours (so it survives later changes to the stay). Policy:
the front desk may discount up to the property's `fd_max_discount_percent`
below the system rate. More needs a named approver and a reason. Revenue
Managers and admins are exempt.
"""

import frappe
from frappe import _
from frappe.utils import cint, date_diff, flt, add_days, today

import kamra.api as kamra_api

# Kamra lets only Revenue Managers and admins set a group (block) rate. create_group_with_rooming_list
# below checks the front desk discount policy first, then sets a flag for that one call.
_orig_can_set_rate = kamra_api._can_set_rate


def _can_set_rate_or_flag() -> bool:
	return bool(frappe.flags.get("sr_group_rate_ok")) or _orig_can_set_rate()


kamra_api._can_set_rate = _can_set_rate_or_flag

_EXTRA = ("agreed_rate", "agreed_rate_tax_mode", "rate_approved_by", "rate_discount_reason", "gst_number",
	"internal_remarks", "new_company", "complimentary", "sr_youth", "sr_title", "sr_comp_plan")


def _approvers(property: str) -> list[str]:
	raw = frappe.db.get_value("Property", property, "rate_approvers") or ""
	return [x.strip() for x in raw.splitlines() if x.strip()]


def _limit(property: str) -> float:
	v = frappe.db.get_value("Property", property, "fd_max_discount_percent")
	return 10.0 if v is None else flt(v)


def _exempt() -> bool:
	return _orig_can_set_rate()


def _meal_per_night(property, meal_plan, adults, children):
	"""(net, gross) price of the meal plan per night. Gross adds the F&B tax."""
	if not meal_plan:
		return 0.0, 0.0
	from kamra.folio import _fnb_gst
	from kamra.pricing import rates_include_tax
	mp = frappe.get_cached_doc("Meal Plan", meal_plan)
	price = flt(mp.price_per_adult) * int(adults or 0) + flt(mp.price_per_child) * int(children or 0)
	f = flt(_fnb_gst(property))
	net = price / (1 + f / 100) if rates_include_tax(property) else price
	return net, net * (1 + f / 100)


def _system_net_total(property, room_type, check_in, check_out, adults, children, company=None):
	"""Room total before tax at the rate card (no voucher, no plan, no typed nights)."""
	from kamra.pricing import quote
	q = quote(property, room_type, check_in, check_out, int(adults or 2), int(children or 0),
	          None, None, None, company=company or None)
	return flt(q["room_total"]), q


def _convert(property, room_type, typed: float, mode: str):
	"""(net per night, price in the property's own basis)."""
	from kamra.pricing import room_net_rate, room_displayed_rate
	rt = frappe.get_cached_doc("Room Type", room_type)
	net, gst = room_net_rate(property, rt, typed, tax_included=(mode == "Included"))
	return net, room_displayed_rate(property, net, gst)


@frappe.whitelist()
def rate_context(property, room_type, check_in_date, check_out_date, adults=2, children=0, company=None, meal_plan=None):
	"""What the screen needs: system rate in both bases, the limit, the approvers."""
	from kamra.pricing import rates_include_tax, room_net_rate, room_displayed_rate
	nights = max(date_diff(check_out_date, check_in_date), 1)
	total, _q = _system_net_total(property, room_type, check_in_date, check_out_date, adults, children, company)
	net = total / nights
	rt = frappe.get_cached_doc("Room Type", room_type)
	# tax % for this price: read it by treating the net as an excluded price
	_n, gst = room_net_rate(property, rt, net, tax_included=False)
	m_net, m_gross = _meal_per_night(property, meal_plan, adults, children)
	return {
		"system_net": round(net + m_net, 2),
		"system_incl": round(float(room_displayed_rate(property, net, gst, tax_included=True)) + m_gross, 2),
		"meal_net": round(m_net, 2),
		"meal_incl": round(m_gross, 2),
		"tax_percent": float(gst),
		"property_includes_tax": bool(rates_include_tax(property)),
		"limit_percent": _limit(property),
		"approvers": _approvers(property),
		"exempt": bool(_exempt()),
	}


def _agreed_info(prop, rt, cin, cout, adults, children, meal_plan, company, agreed, mode):
	"""Price one room's agreed rate. The agreed rate covers the room and, when a meal plan is
	picked, the meal. Returns the audit values, including `shown`: the room price in the
	property's own tax basis, which is what Reservation.agreed_rate holds."""
	mode = mode or "Excluded"
	if mode not in ("Included", "Excluded"):
		frappe.throw(_("Agreed rate must be Included or Excluded of tax."))
	nights = date_diff(cout, cin)
	if nights < 1:
		frappe.throw(_("An agreed rate needs an overnight stay."))
	m_net, m_gross = _meal_per_night(prop, meal_plan, adults, children)
	room_typed = agreed - (m_gross if mode == "Included" else m_net)
	if room_typed <= 0:
		frappe.throw(_("The agreed rate must be more than the meal plan, which it includes."))
	net, shown = _convert(prop, rt, room_typed, mode)
	sys_total, _q = _system_net_total(prop, rt, cin, cout, adults, children, company)
	sys_net = sys_total / nights + m_net
	pct = (1 - (float(net) + m_net) / sys_net) * 100 if sys_net else 0
	return {"typed": agreed, "mode": mode, "meal": bool(m_net), "system_net": round(sys_net, 2),
	        "discount_pct": round(pct, 2), "shown": float(shown)}


def _enforce(prop: str, infos: list, extra: dict):
	"""The front desk policy for a booking: the largest discount among its rooms decides, and one
	approver and reason cover them all. Returns (approver, reason) to record."""
	approver = (extra.get("rate_approved_by") or "").strip()
	reason = (extra.get("rate_discount_reason") or "").strip()
	worst = max((i["discount_pct"] for i in infos), default=0)
	if worst > _limit(prop) + 1e-9 and not _exempt():
		if approver not in _approvers(prop):
			frappe.throw(_("A discount of {0}% is above the {1}% front desk limit. Pick who approved it.")
			             .format(round(worst, 1), _limit(prop)))
		if not reason:
			frappe.throw(_("Give the reason for the {0}% discount.").format(round(worst, 1)))
	return approver or None, reason or None


def _room_values(info, approver, reason, common):
	"""The Reservation fields (and the audit comment) for one room with an agreed rate."""
	from frappe.utils import fmt_money

	text = _("Agreed rate {0} per night, tax {1}{2}, against system rate {3} before tax ({4}% below).").format(
		fmt_money(info["typed"]), _(info["mode"].lower()), _(", meal included") if info["meal"] else "",
		fmt_money(info["system_net"]), info["discount_pct"])
	if approver:
		text += " " + _("Approved by {0}: {1}").format(approver, reason or "-")
	return {
		"values": {"agreed_rate": info["shown"], "sr_system_rate": info["system_net"],
		           "sr_rate_tax_mode": info["mode"], "sr_agreed_rate_typed": info["typed"],
		           "sr_discount_percent": info["discount_pct"], "rate_approved_by": approver,
		           "rate_discount_reason": reason, **common},
		"comment": text,
	}


def _common(extra: dict) -> dict:
	out = {}
	if (extra.get("gst_number") or "").strip():
		out["gst_number"] = extra["gst_number"].strip().upper()
	if (extra.get("internal_remarks") or "").strip():
		out["internal_remarks"] = extra["internal_remarks"].strip()
	if cint(extra.get("sr_youth")) > 0:
		out["sr_youth"] = cint(extra["sr_youth"])
	return out


def _sig(room_type, meal_plan, adults, children):
	return (room_type, meal_plan or "", int(adults or 0), int(children or 0))


def inject_agreed_rate(doc, method=None):
	"""Reservation.before_validate: a new booking made through our wrappers takes its agreed rate,
	GST number and remarks. A group names its rooms by type, meal plan and guests; each new
	reservation takes the first unused entry that matches."""
	plan = frappe.flags.get("sr_booking")
	if not plan or not doc.is_new():
		return
	entries = plan["rooms"]
	sig = _sig(doc.room_type, doc.meal_plan, doc.adults, doc.children)
	hit = next((i for i, e in enumerate(entries) if e["sig"] in (None, sig)), None)
	if hit is not None:
		e = entries.pop(hit)
		doc.update(e["values"])
		doc.flags.sr_comment = e["comment"]
	elif plan["common"]:
		doc.update(plan["common"])


def keep_youth_within_adults(doc, method=None):
	"""Reservation.validate: youth are some of the adults, so there is always one adult left (a later edit
	of adults, or a room-type change, can otherwise leave more youth than adults)."""
	if cint(doc.get("sr_youth")):
		doc.sr_youth = max(0, min(cint(doc.sr_youth), cint(doc.adults) - 1))


def add_comment_after_insert(doc, method=None):
	text = doc.flags.get("sr_comment")
	if text:
		doc.add_comment("Comment", text)


def _plan(rooms: list, common: dict):
	frappe.flags.sr_booking = {"rooms": rooms, "common": common}


def _finish():
	frappe.flags.sr_booking = None


def _create_company(extra: dict, kw: dict):
	if extra.get("new_company"):
		from sr_customisation.gst import create_company

		kw["company"] = create_company(extra["new_company"])


def _single(kw: dict, enforce: bool):
	"""Shared start of get_quote / create_booking / walk_in. Returns (extra, info or None)."""
	kw.pop("cmd", None)  # Frappe puts the method path in the form dict
	_finish()
	extra = {k: kw.pop(k, None) for k in _EXTRA}
	# Kamra's `adults` counts everyone priced as an adult (18+ and youth 12-17); sr_youth says how many of them are youth
	if not 0 <= cint(extra.get("sr_youth")) < cint(kw.get("adults") or 2):
		frappe.throw(_("At least one guest must be an adult (18 or older)."))
	if enforce:
		_create_company(extra, kw)
	if cint(extra.get("complimentary")):
		return extra, _complimentary(kw, extra, enforce)
	agreed = flt(extra.get("agreed_rate"))
	if agreed <= 0:
		if enforce and _common(extra):
			_plan([{"sig": None, "values": _common(extra), "comment": None}], {})
		return extra, None
	cin = kw.get("check_in_date") or today()
	info = _agreed_info(kw["property"], kw["room_type"], cin, kw.get("check_out_date"), kw.get("adults", 2),
	                    kw.get("children", 0), kw.get("meal_plan"), kw.get("company"), agreed,
	                    extra.get("agreed_rate_tax_mode"))
	if enforce:
		approver, reason = _enforce(kw["property"], [info], extra)
		v = _room_values(info, approver, reason, _common(extra))
		_plan([{"sig": None, **v}], {})
	return extra, info


# what a complimentary stay includes, and the meal plan code that carries it (EP, CP, MAP, AP)
COMP_PLANS = {
	"Room Only": "EP",
	"Room + Breakfast": "CP",
	"Room + Breakfast + Lunch or Dinner": "MAP",
	"Room + All Meals": "AP",
}


def _comp_plan(kw: dict, extra: dict) -> str:
	"""The chosen complimentary plan, checked. The booking's meal plan is set to the one that matches it, so the
	kitchen, the bill and the report all say the same thing."""
	plan = (extra.get("sr_comp_plan") or "").strip()
	if plan not in COMP_PLANS:
		frappe.throw(_("Choose what the complimentary stay includes: {0}.").format(", ".join(COMP_PLANS)))
	code = COMP_PLANS[plan]
	meal = frappe.db.get_value("Meal Plan", {"property": kw.get("property"), "code": code, "disabled": 0}, "name")
	if not meal:
		frappe.throw(_("This property has no {0} meal plan. Add it under Meal Plans, then book again.").format(code))
	kw["meal_plan"] = meal
	return plan


def _complimentary(kw: dict, extra: dict, enforce: bool):
	"""A complimentary room: the room, its meal plan and extra guests are free. Who approved it and why are
	required, and are kept on the booking. The prices are set to zero on save (apply_complimentary), after
	Kamra has priced the stay, so the value given away is known."""
	approver = (extra.get("rate_approved_by") or "").strip()
	reason = (extra.get("rate_discount_reason") or "").strip()
	if enforce:
		plan = _comp_plan(kw, extra)
		if not approver:
			frappe.throw(_("Pick who approved the complimentary room."))
		if not reason:
			frappe.throw(_("Give the reason the room is complimentary."))
		text = _("Complimentary room ({0}), approved by {1}: {2}").format(plan, approver, reason)
		values = {**_common(extra), "sr_is_comp": 1, "sr_comp_plan": plan, "sr_comp_by": approver, "sr_comp_reason": reason,
		          "rate_approved_by": approver, "rate_discount_reason": reason}
		_plan([{"sig": None, "values": values, "comment": text}], {})
	return None


def apply_complimentary(doc, method=None):
	"""Reservation.validate (after Kamra priced the stay): a complimentary booking posts nothing. The nights' room
	rate, meal and extra-guest charge go to zero; the value they would have had is kept in sr_comp_value."""
	if not cint(doc.get("sr_is_comp")):
		return
	rows = doc.get("night_rates") or []
	value = sum((flt(r.rate) + flt(r.meal_amount)) * (1 + flt(r.gst_rate) / 100) for r in rows)
	value += flt(doc.get("over_capacity_charge")) * len(rows)
	if value > 0.009:
		doc.sr_comp_value = round(value, 2)
	for r in rows:
		r.rate = 0
		r.meal_amount = 0
	doc.over_capacity_charge = 0
	doc.amount_before_tax = doc.tax_amount = doc.amount_after_tax = 0
	doc.discount_amount = 0


@frappe.whitelist()
def get_quote(**kw):
	info = _single(kw, enforce=False)[1]
	if not info:
		return kamra_api.get_quote(**kw)
	from kamra.pricing import quote

	p, rt = kw["property"], kw["room_type"]
	q = quote(
		p, rt, kw["check_in_date"], kw["check_out_date"], int(kw.get("adults") or 2), int(kw.get("children") or 0),
		kw.get("meal_plan") or None, kw.get("rate_plan") or None, kw.get("voucher_code") or None,
		over_capacity_charge=float(kw.get("over_capacity_charge") or 0), pets=int(kw.get("pets") or 0),
		company=kw.get("company") or None, check_in_time=kw.get("check_in_time") or None,
		check_out_time=kw.get("check_out_time") or None, agreed_rate=info["shown"])
	if isinstance(q, dict):
		q["cancellation"] = kamra_api.cancellation_outlook(p, rt, kw["check_in_date"], kw["check_out_date"])
	return q


def _set_title(result, title):
	from sr_customisation.stay_rules import TITLES

	"""Save the title the desk chose (Mr, Mrs, ...) on the booking's guest. A blank title leaves the guest's own."""
	title = (title or "").strip()
	if not title:
		return result
	if title not in TITLES:
		frappe.throw(_("Title must be one of: {0}.").format(", ".join(TITLES)))
	ref = result.get("reservation") if isinstance(result, dict) else None
	guest = result.get("guest") if isinstance(result, dict) else None
	guest = guest or (ref and frappe.db.get_value("Reservation", ref, "guest"))
	if guest:
		frappe.db.set_value("Guest", guest, "sr_title", title, update_modified=False)
	return result


@frappe.whitelist(methods=["POST"])
def create_booking(**kw):
	extra, _info = _single(kw, enforce=True)
	try:
		return _set_title(kamra_api.create_booking(**kw), extra.get("sr_title"))
	finally:
		_finish()


@frappe.whitelist(methods=["POST"])
def walk_in(**kw):
	kw.pop("payment_card_expiry", None)  # read from the request by card_expiry; Kamra's walk_in does not take it
	extra, _info = _single(kw, enforce=True)
	kw["defer_check_in"] = 1  # the registration card is signed in the guided check-in; the guest is checked in there
	try:
		return _set_title(kamra_api.walk_in(**kw), extra.get("sr_title"))
	finally:
		_finish()


@frappe.whitelist(methods=["POST"])
def create_group_booking(**kw):
	"""Kamra's group booking, with an agreed rate per room row (`agreed_rate` on a row of `rooms`)."""
	kw.pop("cmd", None)
	_finish()
	extra = {k: kw.pop(k, None) for k in _EXTRA}
	_create_company(extra, kw)
	rooms = frappe.parse_json(kw["rooms"]) if isinstance(kw.get("rooms"), str) else kw.get("rooms") or []
	prop, cin, cout = kw["property"], kw["check_in_date"], kw["check_out_date"]
	infos = []  # one per row, None for a row without an agreed rate
	for spec in rooms:
		agreed = flt(spec.pop("agreed_rate", 0))
		infos.append(_agreed_info(prop, spec["room_type"], cin, cout, spec.get("adults", 2), spec.get("children", 0),
		                          spec.get("meal_plan") or kw.get("meal_plan"), kw.get("company"), agreed,
		                          extra.get("agreed_rate_tax_mode")) if agreed > 0 else None)
	priced = [i for i in infos if i]
	approver, reason = _enforce(prop, priced, extra) if priced else (None, None)
	extra.pop("sr_youth", None)  # youth are per room: a `sr_youth` on each row of `rooms`
	youth = []
	for spec in rooms:
		y = cint(spec.pop("sr_youth", 0))  # Kamra's own row does not take it
		if not 0 <= y < cint(spec.get("adults", 2)):
			frappe.throw(_("At least one guest in each room must be an adult (18 or older)."))
		youth.append({"sr_youth": y} if y else {})
	common = _common(extra)
	# every room is listed, in the order Kamra books them, so two rooms of one type
	# cannot swap an agreed rate with a room that has none
	entries = []
	for spec, info, y in zip(rooms, infos, youth, strict=True):
		meal = spec.get("meal_plan") or kw.get("meal_plan")
		sig = _sig(spec["room_type"], meal, spec.get("adults", 2), spec.get("children", 0))
		item = _room_values(info, approver, reason, common) if info else {"values": common, "comment": None}
		item = {**item, "values": {**item["values"], **y}}
		entries.extend({"sig": sig, **item} for _n in range(int(spec.get("count", 1))))
	_plan(entries, common)
	kw["rooms"] = rooms
	try:
		return kamra_api.create_group_booking(**kw)
	finally:
		_finish()


@frappe.whitelist(methods=["POST"])
def add_approver(property: str, name: str):
	"""Add a name to the property's rate approver list. Managers only: if the
	front desk could add names, it could approve its own discounts."""
	allowed = {"Hotel Admin", "Revenue Manager", "System Manager", "Administrator"}
	if not set(frappe.get_roles()) & allowed:
		frappe.throw(_("Only a manager can add an approver."), frappe.PermissionError)
	name = " ".join((name or "").split())
	if not name or len(name) > 60:
		frappe.throw(_("Enter the approver's name (up to 60 characters)."))
	have = _approvers(property)
	if name.lower() not in (x.lower() for x in have):
		have.append(name)
		frappe.db.set_value("Property", property, "rate_approvers", "\n".join(have), update_modified=False)
	return have


_GROUP_EXTRA = ("agreed_rate_tax_mode", "rate_approved_by", "rate_discount_reason")


def _group_blocks(kw: dict):
	"""Turn the typed group rate of each block row into the property's own tax basis.
	Returns (extra, infos, prop)."""
	from kamra.booking_refs import resolve_room_type

	kw.pop("cmd", None)
	extra = {k: kw.pop(k, None) for k in _GROUP_EXTRA}
	prop, cin, cout = kw["property"], kw["check_in_date"], kw["check_out_date"]
	blocks = frappe.parse_json(kw["blocks"]) if isinstance(kw.get("blocks"), str) else kw.get("blocks") or []
	infos = []
	for b in blocks:
		typed = flt(b.get("block_rate"))
		if typed > 0:
			rt = resolve_room_type(prop, b.get("room_type"))
			info = _agreed_info(prop, rt, cin, cout, 2, 0, None, kw.get("company"), typed, extra.get("agreed_rate_tax_mode"))
			b["block_rate"] = info["shown"]
			infos.append(info)
	kw["blocks"] = blocks
	return extra, infos, prop


@frappe.whitelist()
def group_price_preview(**kw):
	_group_blocks(kw)
	out = kamra_api.group_price_preview(**kw)
	if isinstance(out, dict):
		out["can_set_rate"] = True  # the policy is enforced when the group is saved
	return out


@frappe.whitelist(methods=["POST"])
def create_group_with_rooming_list(**kw):
	extra, infos, prop = _group_blocks(kw)
	approver = reason = None
	if infos:
		approver, reason = _enforce(prop, infos, extra)
		frappe.flags.sr_group_rate_ok = True
	try:
		out = kamra_api.create_group_with_rooming_list(**kw)
	finally:
		frappe.flags.sr_group_rate_ok = None
	if infos and isinstance(out, dict) and out.get("group_booking"):
		from frappe.utils import fmt_money

		g = out["group_booking"]
		worst = max(i["discount_pct"] for i in infos)
		frappe.db.set_value("Group Booking", g, {
			"sr_rate_tax_mode": infos[0]["mode"], "rate_approved_by": approver, "rate_discount_reason": reason})
		text = _("Group rate typed {0}, tax {1}; largest discount {2}% against the system rate.").format(
			", ".join(fmt_money(i["typed"]) for i in infos), _(infos[0]["mode"].lower()), round(worst, 1))
		if approver:
			text += " " + _("Approved by {0}: {1}").format(approver, reason or "-")
		frappe.get_doc("Group Booking", g).add_comment("Comment", text)
	return out


@frappe.whitelist(methods=["POST"])
def save_group_blocks(**kw):
	"""Kamra's save of a group's room blocks, where a row edited on screen carries `typed_rate`
	(with or without tax, per `agreed_rate_tax_mode`). Checked against the front desk limit."""
	kw.pop("cmd", None)
	extra = {k: kw.pop(k, None) for k in _GROUP_EXTRA}
	gb = frappe.db.get_value("Group Booking", kw["group_booking"],
	                         ["property", "check_in_date", "check_out_date", "company"], as_dict=True)
	blocks = frappe.parse_json(kw["blocks"]) if isinstance(kw.get("blocks"), str) else kw.get("blocks") or []
	infos = []
	for b in blocks:
		typed = flt(b.pop("typed_rate", 0))
		if typed > 0 and b.get("room_type"):
			info = _agreed_info(gb.property, b["room_type"], str(gb.check_in_date), str(gb.check_out_date), 2, 0, None,
			                    gb.company, typed, extra.get("agreed_rate_tax_mode"))
			b["block_rate"] = info["shown"]
			infos.append(info)
	kw["blocks"] = blocks
	approver = reason = None
	if infos:
		approver, reason = _enforce(gb.property, infos, extra)
		frappe.flags.sr_group_rate_ok = True
	try:
		out = kamra_api.save_group_blocks(**kw)
	finally:
		frappe.flags.sr_group_rate_ok = None
	if infos:
		from frappe.utils import fmt_money

		frappe.db.set_value("Group Booking", kw["group_booking"], {
			"sr_rate_tax_mode": infos[0]["mode"], "rate_approved_by": approver, "rate_discount_reason": reason})
		text = _("Group rate changed to {0}, tax {1}; largest discount {2}% against the system rate.").format(
			", ".join(fmt_money(i["typed"]) for i in infos), _(infos[0]["mode"].lower()),
			round(max(i["discount_pct"] for i in infos), 1))
		if approver:
			text += " " + _("Approved by {0}: {1}").format(approver, reason or "-")
		frappe.get_doc("Group Booking", kw["group_booking"]).add_comment("Comment", text)
	return out
