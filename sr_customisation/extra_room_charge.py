"""Extra room charges: a room charge posted after the nights are already on the folio.

"Post room charge now" posts tonight's night once. This is for the other cases: the guest keeps the room past
check-out time (another night), or the desk and the guest agree an amount (an early arrival, a damaged item that
is billed with the room). Every charge needs a reason and the cashier PIN, goes on the folio as its own Room line
tagged "extra", and is written on the reservation's comment trail.
"""

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate

from kamra.authz import require_perm

MAX_NIGHTS = 30
MIN_REASON = 5


def _stay_night(res, night):
	"""A date that lies inside the stay, so the booking's locked rate and tax for that night can be read."""
	last = add_days(getdate(res.check_out_date), -1)
	return min(max(getdate(night), getdate(res.check_in_date)), last)


def _rates(res):
	from kamra.business_date import get_business_date
	from kamra.folio import _nightly_gst, _nightly_room_rate

	night = _stay_night(res, get_business_date(res.property))
	return flt(_nightly_room_rate(res, night)), flt(_nightly_gst(res, night))


def _room_lines(folio_name):
	# a line routed to the company's folio is still this stay's room line
	return frappe.db.sql(
		"""SELECT fc.posting_date, fc.description, fc.amount, fc.auto_posted
		FROM `tabFolio Charge` fc
		WHERE fc.parent = %s AND fc.charge_type = 'Room'
		  AND IFNULL(fc.reversal_of, '') = ''
		  AND NOT EXISTS (SELECT 1 FROM `tabFolio Charge` r WHERE r.reversal_of = fc.name)
		ORDER BY fc.posting_date, fc.idx""", (folio_name,), as_dict=True)


def _levy(res, total, nights, gst):
	"""The room levy (city / tourism tax) Kamra's night posting adds to every night, for the extra charge: a % levy
	on the amount, or a fixed levy for each extra night. Returns (amount, description, gst rate) or None."""
	from kamra.pricing import fixed_levy_night, levy_digits, levy_is_percent, levy_people

	if res.get("levy_exempt"):
		return None
	prop = frappe.get_cached_doc("Property", res.property)
	label = prop.get("room_levy_label") or "Room levy"
	taxed = cint(prop.get("room_levy_taxable") if prop.get("room_levy_taxable") is not None else 1)
	if levy_is_percent(prop):
		pct = flt(prop.get("room_levy_percent"))
		amount = round(total * pct / 100, levy_digits(res.property)) if pct else 0
		desc = f"{label} {pct:g}%"
	elif nights:
		children = res.billable_children()
		per_night = flt(fixed_levy_night(prop, res.adults, children, False, res.room_type, res.levy_free_children()))
		amount = round(per_night * nights, 2)
		desc = label
		if prop.get("room_levy_basis") == "Per person per night":
			desc = f"{label} × {levy_people(prop, res.adults, children, res.levy_free_children())}"
		desc += f" · {nights} extra night(s)"
	else:
		return None  # a fixed levy is per night: a set amount carries none
	return (amount, desc, gst if taxed else 0) if amount > 0 else None


@frappe.whitelist()
@require_perm("Folio", "bill")
def extra_room_charge_info(reservation: str) -> dict:
	"""What the extra-charge form shows: the nightly rate, and the room lines already on the folio."""
	res = frappe.get_doc("Reservation", reservation)
	lines = [x for f in frappe.get_all("Folio", filters={"reservation": reservation}, pluck="name") for x in _room_lines(f)]
	rate, gst = _rates(res)
	return {
		"status": res.status,
		"complimentary": bool(cint(res.get("sr_is_comp"))),
		"stay_nights": cint(res.nights),
		"nightly_rate": rate,
		"gst_rate": gst,
		"posted_nights": sum(1 for x in lines if cint(x.auto_posted)),
		"lines": [{"date": str(x.posting_date), "description": x.description, "amount": flt(x.amount),
		           "extra": not cint(x.auto_posted)} for x in lines],
	}


@frappe.whitelist(methods=["POST"])
@require_perm("Folio", "bill")
def post_extra_room_charge(reservation: str, kind: str, reason: str, nights: int = 1,
                           amount: float | None = None, pin: str | None = None) -> dict:
	"""Post an extra room charge. kind "night": `nights` more nights at the stay's nightly rate. kind "amount":
	one line for `amount` (before tax), taxed at the stay's room rate. A checked-in stay only."""
	from kamra.api import _check_charge_amount_and_tax, _post_folio_charge
	from kamra.authz import require_cashier_pin
	from kamra.folio import target_folio

	res = frappe.get_doc("Reservation", reservation)
	if res.status != "Checked In":
		frappe.throw(_("An extra room charge can be posted for a guest who is checked in."))
	reason = " ".join((reason or "").split())
	if len(reason) < MIN_REASON:
		frappe.throw(_("Give the reason for the extra room charge."))
	if cint(res.get("sr_is_comp")):
		frappe.throw(_("This room is complimentary. Post the charge as a different charge type if the guest must pay."))
	require_cashier_pin(res.property, pin)
	rate, gst = _rates(res)
	room_no = (res.room or "").split("-")[-1]
	if kind == "night":
		n = cint(nights)
		if not 1 <= n <= MAX_NIGHTS:
			frappe.throw(_("Choose 1 to {0} nights.").format(MAX_NIGHTS))
		if rate <= 0:
			frappe.throw(_("This stay has no nightly rate to repeat. Post a custom amount instead."))
		total = round(rate * n, 2)
		label = _("{0} extra night(s)").format(n)
	elif kind == "amount":
		total = flt(amount)
		label = _("extra amount")
	else:
		frappe.throw(_("Choose extra night or custom amount."))
	_check_charge_amount_and_tax(res.property, total, gst)
	# the same routing night audit uses: a company that pays the room is billed for the extra night too
	folio_name = target_folio(res, "Room")
	# Kamra picks the tax from the words of the description ("breakfast" = restaurant tax), so the line is posted
	# with fixed words and the reason is written on it afterwards
	doc = _post_folio_charge(folio_name, "Room", f"Room {room_no} · {label}", total, gst, None, 0, res.name)
	row = next(c for c in reversed(doc["charges"]) if c["charge_type"] == "Room" and not cint(c.get("auto_posted")))
	frappe.db.set_value("Folio Charge", row["name"], "description", f"Room {room_no} · {label} · {reason}"[:140], update_modified=False)
	levy = _levy(res, total, cint(nights) if kind == "night" else 0, gst)
	if levy:
		_post_folio_charge(target_folio(res, "Room Levy"), "Room Levy", levy[1], levy[0], levy[2], None, 0, res.name)
	res.add_comment("Info", _("Extra room charge {0} ({1}) posted: {2}").format(total, label, reason))
	folio = frappe.get_doc("Folio", folio_name)
	return {"folio": folio_name, "amount": total, "gst_rate": gst, "balance": folio.balance}
