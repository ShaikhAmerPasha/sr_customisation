"""The guest's bill or tax invoice as a PDF, for printing, downloading and sending on WhatsApp.

It is built from the same data as Kamra's folio screen (folio_view.folio_invoice), so it shows exactly what the
screen shows: one room line with the meal included, never a separate meal price.
"""

import re

import frappe
from frappe import _
from frappe.utils import escape_html as h
from frappe.utils import flt
from frappe.utils.pdf import get_pdf

from kamra.authz import require_perm
from sr_customisation import folio_view


def _m(n) -> str:
	return f"{flt(n):,.2f}"


def _summarise(lines: list) -> list:
	"""The guest's invoice shows restaurant orders as one line per outlet, day and group (Food, Soft drinks &
	beverages), not one per order. The dishes are not on the invoice."""
	out, seen = [], {}
	for ln in lines:
		g = ln.get("sr_group")
		if not g:
			out.append(ln)
			continue
		outlet = ln.get("sr_outlet") or (ln.get("description") or "").split(" (")[0]
		key = (str(ln.get("posting_date")), outlet, g, flt(ln.get("gst_rate")))
		if key in seen:
			for k in ("amount", "gst_amount", "total"):
				seen[key][k] = round(flt(seen[key].get(k)) + flt(ln.get(k)), 2)
			continue
		row = dict(ln, description=f"{g} · {outlet}", charge_type=g)
		seen[key] = row
		out.append(row)
	return out


def _code(x: str | None) -> str:
	"""SR Continental-SPRM -> SPRM"""
	return (x or "").split("-")[-1]


def _html(d: dict) -> str:
	"""The invoice in the same design as Kamra's Billing page print: header, guest and stay block, lines with CGST and
	SGST columns, summary, tax summary, totals, payments, footer. Lines come from folio_view.folio_invoice, so the PDF,
	the screen and the print show the same lines (Food and Soft drinks & beverages apart, no meal price)."""
	from sr_customisation.stay_rules import titled
	p, doc, stay, guest = d["property"], d["document"], d.get("stay") or {}, d.get("guest") or {}
	bill_to = d.get("bill_to") or {}
	tax_label = p.get("tax_label") or "GST"
	split = any(len(t.get("parts") or []) > 1 for t in d.get("tax_summary", []))
	rows = []
	for ln in d["lines"]:
		detail = re.sub(r"\s*\((ORD|LND)-[^)]*\)", "", ln.get("description") or "")
		gst = flt(ln.get("gst_amount"))
		taxcols = (f"<td class=r>{_m(gst / 2)}</td><td class=r>{_m(gst / 2)}</td>" if split else f"<td class=r>{_m(gst)}</td>")
		rows.append(
			f"<tr><td class=mut>{h(str(ln.get('posting_date') or ''))}</td>"
			f"<td><b>{h(ln.get('charge_type') or '')}</b>{(' <span class=mut>- ' + h(detail) + '</span>') if detail else ''}</td>"
			f"<td class=mono>{h(str(ln.get('service_code') or ''))}</td>"
			f"<td class=r>{_m(ln.get('amount'))}</td><td class=r>{flt(ln.get('gst_rate')):g}%</td>{taxcols}"
			f"<td class=r><b>{_m(ln.get('total'))}</b></td></tr>")
	heads = []
	for x in d.get("summary_by_head", []):
		heads.append(f"<tr><td>{h(x['head'])} <span class=tiny>{x['lines']} line{'s' if x['lines'] != 1 else ''}</span></td>"
		             f"<td class=r mut>₹{_m(x['amount'])}</td><td class=r mut>+ ₹{_m(x['tax'])} {h(tax_label.lower())}</td>"
		             f"<td class=r><b>₹{_m(x['total'])}</b></td></tr>")
	tax = []
	for t in d.get("tax_summary", []):
		parts = t.get("parts") or [{"label": tax_label, "rate": t["rate"], "amount": t["total_tax"]}]
		for i, x in enumerate(parts):
			tax.append(f"<tr><td>{(str(flt(t['rate']).__format__('g')) + '%') if i == 0 else ''}</td>"
			           f"<td class=mut>{('taxable ₹' + _m(t['taxable'])) if i == 0 else ''}</td>"
			           f"<td class=r>{h(x['label'])} @ {flt(x.get('rate')):g}% ₹{_m(x['amount'])}</td></tr>")
	pays = []
	for x in d.get("payments", []):
		if flt(x.get("amount")) == 0:
			continue
		pays.append(f"<tr><td>{h(str(x.get('posting_date') or ''))} · {h(x.get('mode') or '')}"
		            f"{' · <span class=mut>' + h(x['reference']) + '</span>' if x.get('reference') else ''}</td><td class=r>₹{_m(x.get('amount'))}</td></tr>")
	f = d["folio"]
	total = flt(f.get("grand_total"))
	paid = sum(flt(x.get("amount")) for x in d.get("payments", []))
	room_no = (frappe.db.get_value("Room", stay.get("room"), "room_number") if stay.get("room") else None) or "-"
	name = bill_to.get("name") or guest.get("name") or f.get("guest_name") or ""
	arr, dep = str(stay.get("arrival") or "")[:16], str(stay.get("departure") or "")[:16]
	# who is billed, and the address chosen for the invoice (the company's or the guest's own)
	buyer = d.get("sr_buyer") or {}
	cell = 'style="padding:2px 0"'
	addr = ("<br><span class=mut>" + h(buyer["address"]) + "</span>") if buyer.get("address") else ""
	if buyer.get("kind") == "Company":
		gst = ("<br><span class=mut>GSTIN: " + h(buyer["gstin"]) + "</span>") if buyer.get("gstin") else ""
		bill_rows = (f'<tr><td class=mut style="width:70px;padding:2px 0">Bill to</td><td {cell}><b>{h(buyer.get("name") or "")}</b>{addr}{gst}</td></tr>'
		             f'<tr><td class=mut {cell}>Guest</td><td {cell}><b>{h(titled(guest.get("name") or f.get("guest_name") or "", guest.get("sr_title")))}</b></td></tr>')
	else:
		bill_rows = f'<tr><td class=mut style="width:70px;padding:2px 0">Guest</td><td {cell}><b>{h(titled(name, guest.get("sr_title") if name == (guest.get("name") or f.get("guest_name")) else None))}</b>{addr}</td></tr>'
	right = [("Room", f"{room_no} · {_code(stay.get('room_type'))}"),
	         ("Pax / plan", f"{stay.get('pax') or ''} · {_code(stay.get('meal_plan'))}"),
	         ("Nationality", guest.get("nationality") or "")]
	return f"""<html><head><meta charset="utf-8"><style>
@page{{margin:12mm}}
body{{font-family:Helvetica,Arial,sans-serif;font-size:13px;color:#18181b;margin:0}}
table{{width:100%;border-collapse:collapse}} td,th{{padding:5px 6px;vertical-align:top}}
th{{font-size:10px;text-transform:uppercase;letter-spacing:.06em;color:#71717a;text-align:left;border-bottom:1px solid #d4d4d8}}
.r{{text-align:right}} .mut{{color:#71717a}} .tiny{{font-size:10px;color:#a1a1aa}} .mono{{font-family:monospace;font-size:11px;color:#a1a1aa}}
.lines td{{border-bottom:1px solid #f0f0f1}}
h1{{font-size:21px;margin:0}} .no{{font-family:monospace;font-size:19px;font-weight:bold}}
.tag{{text-align:center;font-size:10px;letter-spacing:.2em;color:#71717a;font-weight:bold}}
.chip{{display:inline-block;border:1px solid #86efac;background:#f0fdf4;color:#15803d;font-size:10px;padding:1px 7px;border-radius:5px}}
.box{{background:#fafafa;border-radius:8px;padding:6px 10px;margin:14px 0}}
h3{{font-size:10px;text-transform:uppercase;letter-spacing:.08em;color:#71717a;margin:0 0 4px}}
</style></head><body>
<div class=tag>{h((doc.get('title') or 'Tax invoice').upper())}</div>
<table style="margin-top:8px"><tr><td style="padding:0"><h1>{h(p.get('legal_name') or p.get('name') or '')}</h1>
<div class=mut>{h(p.get('name') or '')}<br>{h(p.get('address') or '')}<br>{h(p.get('tax_id_label') or 'GSTIN')}: <b>{h(p.get('gstin') or '-')}</b> · {h(p.get('phone') or '')}</div></td>
<td class=r style="padding:0"><div class=no>{h(str(doc.get('number') or ''))}</div><div class=mut>{h(str(doc.get('date') or ''))}</div>
<div class=tiny>Place of supply: {h(p.get('place_of_supply') or '')}</div>{'<div class=chip>Closed</div>' if doc.get('is_final') else ''}</td></tr></table>
<hr style="border:0;border-top:1px solid #e4e4e7;margin:12px 0">
<table><tr><td style="width:55%;padding:0"><table>
{bill_rows}
<tr><td class=mut style="padding:2px 0">Stay</td><td style="padding:2px 0">{h(str(stay.get('check_in') or ''))} → {h(str(stay.get('check_out') or ''))} · {stay.get('nights') or ''} night(s)</td></tr>
<tr><td class=mut style="padding:2px 0">In / out</td><td style="padding:2px 0">{h(arr)} → {h(dep)}</td></tr></table></td>
<td style="padding:0"><table>{''.join(f'<tr><td class=mut style="width:90px;padding:2px 0">{a}</td><td style="padding:2px 0"><b>{h(str(b))}</b></td></tr>' for a, b in right)}</table></td></tr></table>
<table class=lines style="margin-top:14px"><tr><th>Date</th><th>Item</th><th>{h(doc.get('service_code_label') or 'SAC')}</th><th class=r>Amount ₹</th><th class=r>{h(tax_label)} %</th>
{('<th class=r>CGST ₹</th><th class=r>SGST ₹</th>') if split else ('<th class=r>' + h(tax_label) + ' ₹</th>')}<th class=r>Total ₹</th></tr>
{''.join(rows)}</table>
<div class=box><h3>Summary</h3><table>{''.join(heads)}</table></div>
<table><tr><td style="width:50%;padding:0"><h3>{h(tax_label)} summary</h3><table>{''.join(tax)}</table></td>
<td class=r style="padding:0"><div class=mut>Charges: <span style="color:#18181b">₹{_m(f.get('charges_total'))}</span></div>
<div class=mut>{h(tax_label)}: <span style="color:#18181b">₹{_m(f.get('tax_total'))}</span></div>
<div style="font-size:17px;font-weight:bold;margin-top:3px">Grand total: ₹{_m(total)}</div>
<div class=mut style="font-style:italic;font-size:11px">{h(doc.get('amount_in_words') or '')}</div>
<div class=mut style="margin-top:3px">Paid: ₹{_m(paid)} · Balance: <b style="color:#15803d">₹{_m(total - paid)}</b></div></td></tr></table>
{('<h3 style="margin-top:12px">Payments</h3><table class=lines>' + ''.join(pays) + '</table>') if pays else ''}
<table style="margin-top:28px;border-top:1px solid #e4e4e7"><tr><td class=mut style="font-size:11px">{h(doc.get('footer') or '')} {h(p.get('tax_note') or '')}</td>
<td class="r mut" style="font-size:11px">For {h(p.get('legal_name') or '')}<br>Authorised signatory</td></tr></table>
</body></html>"""


def render(folio: str) -> tuple[bytes, dict]:
	d = folio_view.folio_invoice(folio)
	return get_pdf(_html(d)), d


@frappe.whitelist()
@require_perm("Folio", "bill")
def download(folio: str):
	"""The bill as a PDF download."""
	pdf, d = render(folio)
	frappe.local.response.filename = f"{d['document']['number']}.pdf"
	frappe.local.response.filecontent = pdf
	frappe.local.response.type = "pdf"


@frappe.whitelist()
@require_perm("Folio", "bill")
def whatsapp_info(folio: str):
	"""Who to send the bill to: the guest's phone, a message line, and whether Kamra can send it by itself."""
	res = frappe.db.get_value("Folio", folio, "reservation")
	guest = frappe.db.get_value("Reservation", res, "guest") if res else None
	phone = frappe.db.get_value("Guest", guest, "phone") if guest else None
	prop = frappe.db.get_value("Folio", folio, "property")
	number = frappe.db.get_value("Folio", folio, "invoice_number") or folio
	from kamra import whatsapp
	return {
		"phone": phone, "number": number, "auto": bool(whatsapp.has_connection(prop)),
		"message": _("Thank you for staying with us. Your invoice {0} is attached.").format(number),
	}


@frappe.whitelist()
@require_perm("Reservation", "view_stays")
def invoices(reservation: str):
	"""The invoices of a stay, for the reservation page."""
	return frappe.get_all(
		"Folio", filters={"reservation": reservation, "status": "Closed", "invoice_number": ["is", "set"]},
		fields=["name as folio", "folio_type", "invoice_number", "grand_total"], order_by="creation asc")
