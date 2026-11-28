"""Agreed rate for the booking screen.

The desk types a nightly agreed rate, before or after tax. Kamra already
prices nights from `night_prices` (property tax basis), so the wrappers here
convert the typed rate and pass it on. Policy: the front desk may discount up
to the property's `fd_max_discount_percent` below the system rate. More needs
a named approver and a reason. Revenue Managers and admins are exempt.
"""

import frappe
from frappe import _
from frappe.utils import cint, date_diff, flt, add_days, today

import kamra.api as kamra_api

# Kamra lets only Revenue Managers and admins set nightly prices. Our wrappers
# below check the front desk discount policy first and then raise this flag
# for that one call, so the front desk may use an agreed rate.
_orig_can_set_rate = kamra_api._can_set_rate


def _can_set_rate_or_flag() -> bool:
	return bool(frappe.flags.get("rate_override_allowed")) or _orig_can_set_rate()


kamra_api._can_set_rate = _can_set_rate_or_flag

_EXTRA = ("agreed_rate", "agreed_rate_tax_mode", "rate_approved_by", "rate_discount_reason", "gst_number",
	"internal_remarks", "new_company")


def _approvers(property: str) -> list[str]:
	raw = frappe.db.get_value("Property", property, "rate_approvers") or ""
	return [x.strip() for x in raw.splitlines() if x.strip()]


def _limit(property: str) -> float:
	v = frappe.db.get_value("Property", property, "fd_max_discount_percent")
	return 10.0 if v is None else flt(v)


def _exempt() -> bool:
	return kamra_api._can_set_rate()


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
	from kamra.pricing import room_net_rate, room_displayed_rate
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
		"limit_percent": _limit(property),
		"approvers": _approvers(property),
		"exempt": bool(_exempt()),
	}


def _apply(kw: dict, extra: dict, enforce: bool):
	"""Turn the agreed rate into night_prices. The agreed rate covers room and, when a
	meal plan is picked, the meal. Returns the audit values, or None without an agreed rate."""
	agreed = flt(extra.get("agreed_rate"))
	if agreed <= 0:
		return None
	mode = extra.get("agreed_rate_tax_mode") or "Excluded"
	if mode not in ("Included", "Excluded"):
		frappe.throw(_("Agreed rate must be Included or Excluded of tax."))
	prop, rt = kw["property"], kw["room_type"]
	cin, cout = kw.get("check_in_date") or today(), kw.get("check_out_date")
	nights = date_diff(cout, cin)
	if nights < 1:
		frappe.throw(_("An agreed rate needs an overnight stay."))
	m_net, m_gross = _meal_per_night(prop, kw.get("meal_plan"), kw.get("adults", 2), kw.get("children", 0))
	meal_in_mode = m_gross if mode == "Included" else m_net
	room_typed = agreed - meal_in_mode
	if room_typed <= 0:
		frappe.throw(_("The agreed rate must be more than the meal plan, which it includes."))
	net, shown = _convert(prop, rt, room_typed, mode)
	sys_total, _q = _system_net_total(prop, rt, cin, cout, kw.get("adults", 2), kw.get("children", 0), kw.get("company"))
	sys_net = sys_total / nights + m_net
	agreed_net = float(net) + m_net
	pct = (1 - agreed_net / sys_net) * 100 if sys_net else 0
	info = {"typed": agreed, "mode": mode, "system_net": round(sys_net, 2),
	        "discount_pct": round(pct, 2), "approver": None, "reason": None}
	approver = (extra.get("rate_approved_by") or "").strip()
	reason = (extra.get("rate_discount_reason") or "").strip()
	if enforce and pct > _limit(prop) + 1e-9 and not _exempt():
		if approver not in _approvers(prop):
			frappe.throw(_("A discount of {0}% is above the {1}% front desk limit. Pick who approved it.")
			             .format(round(pct, 1), _limit(prop)))
		if not reason:
			frappe.throw(_("Give the reason for the {0}% discount.").format(round(pct, 1)))
		info["approver"], info["reason"] = approver, reason
	elif enforce:
		info["approver"], info["reason"] = approver or None, reason or None
	kw["night_prices"] = [{"date": str(add_days(cin, i)), "price": str(round(shown, 2))} for i in range(nights)]
	frappe.flags.rate_override_allowed = True
	return info


def _save(res, info, extra, company=None):
	name = (res or {}).get("reservation") if isinstance(res, dict) else None
	if not name:
		return
	vals = {}
	if info:
		vals.update(sr_system_rate=info["system_net"], sr_rate_tax_mode=info["mode"],
		            sr_agreed_rate_typed=info["typed"], rate_approved_by=info["approver"],
		            rate_discount_reason=info["reason"])
	gst = (extra.get("gst_number") or "").strip().upper()
	if gst:
		vals["gst_number"] = gst
	if (extra.get("internal_remarks") or "").strip():
		vals["internal_remarks"] = extra["internal_remarks"].strip()
	if vals:
		frappe.db.set_value("Reservation", name, vals, update_modified=False)


def _prepare(kw: dict, enforce: bool):
	kw.pop("cmd", None)  # Frappe puts the method path in the form dict
	extra = {k: kw.pop(k, None) for k in _EXTRA}
	if enforce and extra.get("new_company"):
		from sr_customisation.gst import create_company
		kw["company"] = create_company(extra["new_company"])
	return extra, _apply(kw, extra, enforce)


@frappe.whitelist()
def get_quote(**kw):
	_prepare(kw, enforce=False)
	return kamra_api.get_quote(**kw)


@frappe.whitelist(methods=["POST"])
def create_booking(**kw):
	extra, info = _prepare(kw, enforce=True)
	res = kamra_api.create_booking(**kw)
	_save(res, info, extra)
	return res


@frappe.whitelist(methods=["POST"])
def walk_in(**kw):
	extra, info = _prepare(kw, enforce=True)
	res = kamra_api.walk_in(**kw)
	_save(res, info, extra)
	return res
