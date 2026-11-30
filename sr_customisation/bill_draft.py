"""A draft bill for a guest who has not checked out yet: print it, download it, send it on WhatsApp.

It shows what the check-out screen shows (room, restaurant as Food and Soft drinks & beverages, laundry, other
charges, CGST and SGST, paid, balance) and is marked as a draft with no invoice number. No separate meal price
when the agreed rate includes the meal. The final invoice replaces it after check-out.
"""

import frappe
from frappe import _
from frappe.utils import escape_html as h
from frappe.utils import flt
from frappe.utils.pdf import get_pdf

from kamra.authz import require_perm
from sr_customisation import folio_view, invoice_pdf

GROUPS = ["Room", "Restaurant", "Laundry", "Spa", "Damages", "Discounts", "Extras"]


def _words(x: dict) -> tuple[str, str]:
	"""The kind of charge and the detail under it: no order numbers, no meal wording."""
	import re
	detail = re.sub(r"\s*\((ORD|LND)-[^)]*\)", "", x.get("description") or "")
	detail = re.sub(r"\s*·\s*meal included", "", detail, flags=re.I).strip()
	kind = x.get("charge_type") or ""
	if detail.lower().startswith(kind.lower() + " · "):
		detail = detail[len(kind) + 3:]
	same = re.sub(r"[\s-]", "", detail.lower()) == re.sub(r"[\s-]", "", kind.lower())
	return kind, ("" if same else detail)


def _lines(reservation: str) -> tuple[dict, list]:
	ctx = folio_view.checkout_context(reservation=reservation)
	rows = []
	for g in GROUPS:
		rows += (ctx.get("groups", {}).get(g) or {}).get("lines") or []
	if folio_view.meal_included(reservation):
		rows, _n = folio_view.fold(rows)
	return ctx, invoice_pdf._summarise(rows)


def _html(reservation: str) -> str:
	ctx, rows = _lines(reservation)
	r = ctx["reservation"]
	guest_folio = next((f["folio"] for f in ctx["folios"] if f["folio_type"] == "Guest"), None)
	prop = (folio_view.folio_invoice(guest_folio).get("property") if guest_folio else {}) or {}
	m = invoice_pdf._m
	body, tax = [], 0.0
	for g in GROUPS:
		grp = [x for x in rows if (x.get("group") or "") == g]
		if not grp:
			continue
		sub = sum(flt(x.get("amount")) for x in grp)
		body.append(f"<tr class=g><td colspan=2>{h(g)}</td><td class=r>{m(sub)}</td></tr>")
		for x in grp:
			tax += flt(x.get("gst_amount"))
			kind, detail = _words(x)
			body.append(f"<tr><td><b>{h(kind)}</b>{('<br><span class=muted>' + h(detail) + '</span>') if detail else ''}</td>"
			            f"<td class=muted>{h(str(x.get('posting_date') or ''))}</td><td class=r>{m(x.get('amount'))}</td></tr>")
	t = ctx["totals"]
	addr = ", ".join(filter(None, [prop.get("address_line"), prop.get("city"), prop.get("state"), prop.get("pincode")]))
	return f"""<html><head><meta charset="utf-8"><style>
body{{font-family:Helvetica,Arial,sans-serif;font-size:15px;color:#111;margin:0}}
h1{{font-size:26px;margin:0}} table{{width:100%;border-collapse:collapse}} td{{padding:7px 6px;border-bottom:1px solid #ddd}}
.r{{text-align:right}} .g td{{background:#f1f1f1;font-weight:bold}} .muted{{color:#555}} .tot td{{font-weight:bold;border-top:2px solid #111}}
.mark{{border:2px solid #b45309;color:#b45309;padding:6px 10px;font-weight:bold;display:inline-block}}
</style></head><body>
<table style="border:0"><tr><td style="border:0"><h1>{h(prop.get('legal_name') or prop.get('name') or '')}</h1>
<div class=muted>{h(addr)}</div></td>
<td style="border:0;text-align:right"><div class=mark>DRAFT BILL · not an invoice</div></td></tr></table>
<p><b>{h(r.get('guest_name') or '')}</b><br><span class=muted>Room {h(str(r.get('room_number') or '-'))} · {h(str(r.get('check_in_date')))} to {h(str(r.get('check_out_date')))}</span></p>
<table>{''.join(body)}
<tr><td class=muted colspan=2>CGST</td><td class=r>{m(tax / 2)}</td></tr><tr><td class=muted colspan=2>SGST</td><td class=r>{m(tax / 2)}</td></tr>
<tr class=tot><td colspan=2>Total</td><td class=r>{m(t['charges'])}</td></tr>
<tr><td colspan=2>Paid so far</td><td class=r>{m(t['paid'])}</td></tr>
<tr><td colspan=2><b>Balance</b></td><td class=r><b>{m(t['balance'])}</b></td></tr></table>
<p class=muted>This is a draft for your review. Amounts may change until check-out. Your tax invoice follows after check-out.</p>
</body></html>"""


@frappe.whitelist()
@require_perm("Folio", "bill")
def download(reservation: str):
	"""The draft bill as a PDF."""
	frappe.local.response.filename = f"Draft-bill-{reservation}.pdf"
	frappe.local.response.filecontent = get_pdf(_html(reservation))
	frappe.local.response.type = "pdf"


@frappe.whitelist()
@require_perm("Folio", "bill")
def whatsapp_info(reservation: str):
	"""The guest's phone and the message for the draft bill."""
	guest = frappe.db.get_value("Reservation", reservation, "guest")
	phone = frappe.db.get_value("Guest", guest, "phone") if guest else None
	return {"phone": phone, "message": _(
		"Draft bill for your stay. Amounts may change until check-out. Your final invoice follows after check-out.")}
