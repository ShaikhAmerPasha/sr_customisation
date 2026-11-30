"""The guest's bill or tax invoice as a PDF, for printing, downloading and sending on WhatsApp.

It is built from the same data as Kamra's folio screen (folio_view.folio_invoice), so it shows exactly what the
screen shows: one room line with the meal included, never a separate meal price.
"""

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


def _html(d: dict) -> str:
	p, doc, stay, guest = d["property"], d["document"], d.get("stay") or {}, d.get("guest") or {}
	bill_to = d.get("bill_to") or {}
	tax_label = p.get("tax_label") or "GST"
	rows = []
	for ln in _summarise(d["lines"]):
		rows.append(
			f"<tr><td>{h(str(ln.get('stay_date') or ln.get('posting_date') or ''))}</td>"
			f"<td>{h(ln.get('description') or ln.get('charge_type') or '')}</td>"
			f"<td class=c>{h(str(ln.get('service_code') or ''))}</td>"
			f"<td class=r>{_m(ln.get('amount'))}</td><td class=r>{flt(ln.get('gst_rate')):g}%</td>"
			f"<td class=r>{_m(ln.get('gst_amount'))}</td><td class=r>{_m(ln.get('total'))}</td></tr>")
	tax = []
	for t in d.get("tax_summary", []):
		parts = t.get("parts") or [{"label": tax_label, "rate": t["rate"], "amount": t["total_tax"]}]
		for i, x in enumerate(parts):
			tax.append(f"<tr><td>{flt(t['rate']):g}%</td><td class=r>{_m(t['taxable']) if i == 0 else ''}</td>"
			           f"<td>{h(x['label'])} @ {flt(x.get('rate')):g}%</td><td class=r>{_m(x['amount'])}</td></tr>")
	pays = []
	for x in d.get("payments", []):
		if flt(x.get("amount")) == 0:
			continue
		pays.append(f"<tr><td>{h(str(x.get('posting_date') or ''))}</td><td>{h(x.get('payment_kind') or '')} {h(x.get('mode') or '')}"
		            f"{' · ' + h(x['reference']) if x.get('reference') else ''}</td><td class=r>{_m(x.get('amount'))}</td></tr>")
	f = d["folio"]
	room_no = (frappe.db.get_value("Room", stay.get("room"), "room_number") if stay.get("room") else None) or "-"
	total = flt(f.get("grand_total"))
	paid = sum(flt(x.get("amount")) for x in d.get("payments", []))
	company = bill_to.get("name") or guest.get("name") or f.get("guest_name") or ""
	addr = ", ".join(filter(None, [p.get("address_line"), p.get("city"), p.get("state"), p.get("pincode")]))
	return f"""<html><head><meta charset="utf-8"><style>
body{{font-family:Helvetica,Arial,sans-serif;font-size:11px;color:#111;margin:0}}
h1{{font-size:20px;margin:0}} h2{{font-size:13px;margin:14px 0 4px}}
table{{width:100%;border-collapse:collapse}} th,td{{padding:4px 5px;border-bottom:1px solid #ddd;text-align:left}}
th{{background:#f1f1f1}} th,td{{font-size:10px}} .r{{text-align:right}} .c{{text-align:center}}
.top{{display:flex;justify-content:space-between}} .muted{{color:#555}} .tot td{{font-weight:bold;border-top:2px solid #111}}
</style></head><body>
<div class=top><div><h1>{h(p.get('legal_name') or p.get('name') or '')}</h1>
<div class=muted>{h(addr)}<br>{h(tax_label)}: {h(p.get('gstin') or '-')} · {h(p.get('phone') or '')}</div></div>
<div style="text-align:right"><h1>{h(doc.get('title') or '')}</h1>
<div>No: <b>{h(str(doc.get('number') or ''))}</b><br>Date: {h(str(doc.get('date') or ''))}</div></div></div>
<h2>Billed to</h2><div><b>{h(company)}</b>{('<br>' + h(tax_label) + ': ' + h(bill_to['gstin'])) if bill_to.get('gstin') else ''}</div>
<div class=muted>Room {h(str(room_no))} · {h(str(stay.get('check_in') or ''))} to {h(str(stay.get('check_out') or ''))} · {stay.get('nights') or ''} night(s)</div>
<h2>Charges</h2>
<table><tr><th>Date</th><th>Description</th><th class=c>{h(doc.get('service_code_label') or 'SAC')}</th><th class=r>Amount</th><th class=r>{h(tax_label)} %</th><th class=r>{h(tax_label)}</th><th class=r>Total</th></tr>
{''.join(rows)}</table>
<h2>{h(tax_label)} summary</h2>
<table><tr><th>Rate</th><th class=r>Taxable</th><th>Tax</th><th class=r>Amount</th></tr>{''.join(tax)}</table>
{('<h2>Payments</h2><table>' + ''.join(pays) + '</table>') if pays else ''}
<table style="margin-top:12px;width:50%;margin-left:50%"><tr class=tot><td>Total</td><td class=r>{_m(total)}</td></tr>
<tr><td>Paid</td><td class=r>{_m(paid)}</td></tr><tr><td>Balance</td><td class=r>{_m(total - paid)}</td></tr></table>
<p class=muted>Amount in words: {h(doc.get('amount_in_words') or '')}</p>
<p class=muted>{h(doc.get('invoice_footer') or '')}</p>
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
