"""Settlement summary: how a stay's bill was paid, in one view.

Reads the stay's folios (guest, company, extra) and their payments. Nothing here posts or changes money.
"""

import frappe
from frappe.utils import cint, flt

from kamra.authz import require_perm

_PAID_BY_GUEST = {"Cash", "Foreign Cash", "Card", "UPI", "QRIS", "Bank Transfer", "Payment Link"}


@frappe.whitelist()
@require_perm("Folio", "bill")
def settlement_summary(reservation: str) -> dict:
	res = frappe.db.get_value("Reservation", reservation,
	                          ["name", "status", "property", "company", "channel", "source", "ota_ref", "guest_name"], as_dict=True)
	if not res:
		frappe.throw(frappe._("Reservation not found."))
	folios = frappe.get_all("Folio", filters={"reservation": reservation},
	                        fields=["name", "folio_type", "status", "bill_to_name", "invoice_number", "grand_total",
	                                "payments_total", "balance"], order_by="creation")
	payments = []
	for f in folios:
		for p in frappe.get_all("Folio Payment", filters={"parent": f.name, "parenttype": "Folio"},
		                        fields=["posting_date", "payment_kind", "mode", "amount", "reference", "card_network", "card_last4"],
		                        order_by="idx"):
			payments.append({**p, "folio": f.name, "folio_type": f.folio_type, "posting_date": str(p.posting_date),
			                 "amount": flt(p.amount)})
	# money in minus refunds, by way of paying; Kamra stores a refund as a negative amount, so a plain sum is right
	by_mode: dict[str, float] = {}
	for p in payments:
		by_mode[p["mode"]] = by_mode.get(p["mode"], 0.0) + p["amount"]
	# what this stay's own lines put on a company or group master folio (a group member's folio is the lead's,
	# so the lines are matched on the stay, not on the folio)
	routed = flt(frappe.db.sql(
		"""SELECT SUM(fc.total) FROM `tabFolio Charge` fc JOIN `tabFolio` f ON f.name = fc.parent
		WHERE fc.reservation = %s AND f.folio_type IN ('Company', 'Group')""", reservation)[0][0])
	own = sum(flt(f.grand_total) for f in folios if f.folio_type not in ("Company", "Group"))
	total_billed = own + routed
	company_billed = routed
	company = res.company or (frappe.db.get_value("Group Booking", frappe.db.get_value("Reservation", reservation, "group_booking"), "company")
	                          if frappe.db.get_value("Reservation", reservation, "group_booking") else None)
	company_credit = by_mode.pop("Company Credit", 0.0)
	ota_prepaid = by_mode.pop("OTA Prepaid", 0.0)
	# a group master folio is shared by the whole group, so its balance is not this stay's
	balance = round(sum(flt(f.balance) for f in folios if f.folio_type != "Group"), 2)
	if res.status != "Checked Out":
		state = "In progress"
	elif balance > 0.5:
		state = "Balance due"
	elif balance < -0.5:
		state = "Credit on account"
	else:
		state = "Settled"
	return {
		"reservation": res.name, "status": res.status, "state": state, "balance": balance,
		"total_billed": round(total_billed, 2),
		"company": company, "company_billed": round(company_billed, 2), "company_credit": round(company_credit, 2),
		"channel": res.channel or (res.source if res.source == "OTA" else None), "ota_ref": res.ota_ref,
		"ota_prepaid": round(ota_prepaid, 2),
		"by_mode": [{"mode": m, "amount": round(a, 2)} for m, a in by_mode.items() if abs(a) > 0.004],
		"paid_by_guest": round(sum(a for m, a in by_mode.items() if m in _PAID_BY_GUEST), 2),
		"payments": payments,
		"folios": [{"name": f.name, "type": f.folio_type, "status": f.status, "invoice": f.invoice_number,
		            "total": flt(f.grand_total), "balance": flt(f.balance), "bill_to": f.bill_to_name} for f in folios],
	}
