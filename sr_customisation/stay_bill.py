"""The in-house stay desk: what the reservation page shows a checked-in guest about money.

- rate by night: every night of the stay with its rate (agreed rate, meal included), and whether the night has
  been posted to the bill yet. Nights are posted one at a time by the night audit, so the bill shows only what
  is posted; the whole stay's room total is shown beside it, never mixed in.
- the bill: each folio with its posted lines (the meal folded into the room line), payments, and outlet bills
  not on the room yet.
Read only: every change goes through Kamra's own calls (post a charge, take payment, post to room...).
"""

import frappe
from frappe.utils import add_days, date_diff, flt, getdate

import kamra.api as kamra_api
from kamra.authz import require_perm
from kamra.business_date import get_business_date
from kamra.localization import pack_for, services_tax_rate
from sr_customisation import folio_view

CHARGE_FIELDS = ["name", "charge_type", "description", "amount", "gst_amount", "gst_rate", "total",
                 "posting_date", "stay_date", "is_alcohol", "reversal_of", "corrects_row"]


@frappe.whitelist()
@require_perm("Reservation", "view_stays")
def stay_bill(reservation: str):
	res = frappe.get_doc("Reservation", reservation)
	ctx = kamra_api.checkout_context(reservation)
	bd = str(get_business_date(res.property))
	meal_in = folio_view.meal_included(reservation)

	folios = []
	for f in ctx["folios"]:
		if f["side"] == "group":
			continue
		rows = frappe.get_all("Folio Charge", filters={"parent": f["folio"]}, fields=CHARGE_FIELDS, order_by="idx asc")
		voided = {r.reversal_of for r in rows if r.reversal_of}
		lines = [dict(r) for r in rows]
		for ln in lines:
			ln["posting_date"] = str(ln["posting_date"])
			ln["voided"] = ln["name"] in voided or bool(ln["reversal_of"])
		from sr_customisation import pos_view
		lines = pos_view.split_fb(lines)
		if meal_in:
			lines, _n = folio_view.fold(lines)
		for ln in lines:
			closed = getdate(ln["posting_date"]) < getdate(bd)
			ln["closed_day"] = closed
			ln["can_void"] = (not closed and not ln["voided"] and ln["charge_type"] not in
			                  ("Room", "Meal Plan", "Room Levy", "Rate Adjustment", "Allowance", "Discount") and f["status"] == "Open")
		pays = frappe.get_all("Folio Payment", filters={"parent": f["folio"]},
		                      fields=["name", "posting_date", "payment_kind", "mode", "amount", "reference"], order_by="idx asc")
		folios.append({"folio": f["folio"], "folio_type": f["folio_type"], "status": f["status"], "side": f["side"],
		               "invoice_number": f.get("invoice_number"), "balance": f["balance"],
		               "company": f.get("city_ledger_company_name"),
		               "lines": lines, "payments": [dict(p, posting_date=str(p.posting_date)) for p in pays]})

	# every night of the stay, and whether its room line is on a bill yet
	all_folios = [f["folio"] for f in folios]
	posted = set()
	if all_folios:
		undone = {r.reversal_of for r in frappe.get_all("Folio Charge", filters={"parent": ["in", all_folios], "reversal_of": ["is", "set"]},
		                                                  fields=["reversal_of"])}
		for r in frappe.get_all("Folio Charge", filters={"parent": ["in", all_folios], "charge_type": "Room",
		                                                  "reversal_of": ["is", "not set"]},
		                        fields=["name", "stay_date", "posting_date"]):
			if r.name not in undone:  # a room line that was voided is not on the bill
				posted.add(str(r.stay_date or r.posting_date))
	nr = {str(n.stay_date): n for n in frappe.get_all(
		"Reservation Night Rate", filters={"parent": reservation}, fields=["stay_date", "rate", "meal_amount", "gst_rate"])}
	nights = []
	for i in range(max(0, date_diff(res.check_out_date, res.check_in_date))):
		d = str(add_days(res.check_in_date, i))
		n = nr.get(d)
		total = round((flt(n.rate) + flt(n.meal_amount)) * (1 + flt(n.gst_rate) / 100), 2) if n else None
		nights.append({"date": d, "total": total, "posted": d in posted, "today": d == bd})
	return {
		"business_date": bd, "nights": nights, "meal_included": meal_in, "folios": folios,
		"pending_bills": ctx["pending_bills"], "totals": ctx["totals"], "collect": ctx["collect"],
		"till": ctx["till"], "payment_modes": ctx["payment_modes"], "till_open": ctx["till_open"],
		"company": ctx["reservation"].get("company"), "company_name": ctx["reservation"].get("company_name"),
		"currency_symbol": ctx["currency_symbol"],
		"services_gst": services_tax_rate(pack_for(res.property), res.property),  # the rate a Laundry, Spa or Misc charge carries
	}
