"""Restaurant bills on a folio: Food and Soft drinks & beverages as two short lines, dishes on request.

Kamra posts one Food & Beverage charge per restaurant order, with every dish in its description. That charge,
its ledger entries, the night audit, the reports and Move room bill all depend on it staying one line. So it is
left alone. What the desk and the guest see is built from it:
- the line is shown as two (Food, Soft drinks & beverages), split by the order's dish categories; amounts and
  tax are shared in proportion so the two add back to the posted line to the paisa;
- the dishes are not in the line: "Show items" reads them from the order, and "Print slip" prints them as a
  restaurant bill slip.
A Void or a Move on either line acts on the one posted charge.
"""

import html
import re

import frappe
from frappe import _
from frappe.utils import flt

from kamra.authz import require_perm

ORDER_REF = re.compile(r"\((ORD-[^()]+)\)\s*$")
DEFAULT_BEVERAGE_CATEGORIES = "Beverages\nJuices\nTea\nCoffee\nMocktails\nSoft Drinks"
FOOD, BEV = "Food", "Soft drinks & beverages"


def beverage_categories(prop: str | None) -> set[str]:
	raw = (frappe.db.get_value("Property", prop, "sr_beverage_categories") if prop else None) or DEFAULT_BEVERAGE_CATEGORIES
	return {c.strip().lower() for c in raw.splitlines() if c.strip()}


def _order_info(order: str, cache: dict) -> dict | None:
	if order in cache:
		return cache[order]
	o = frappe.db.get_value("POS Order", order, ["property", "outlet", "levy_label"], as_dict=True)
	if not o:
		cache[order] = None
		return None
	cats = beverage_categories(o.property)
	food = bev = 0.0
	for i in frappe.get_all("POS Order Item", filters={"parent": order, "voided": 0},
	                        fields=["amount", "menu_item"]):
		cat = (frappe.db.get_value("Menu Item", i.menu_item, "category") or "") if i.menu_item else ""
		if cat.strip().lower() in cats:
			bev += flt(i.amount)
		else:
			food += flt(i.amount)
	cache[order] = {"food": food, "bev": bev, "levy": o.levy_label,
	                "outlet": (frappe.db.get_value("POS Outlet", o.outlet, "outlet_name") or o.outlet or "").strip()}
	return cache[order]


def split_fb(rows: list, money=("amount", "gst_amount", "total")) -> list:
	"""Rows of a bill with each restaurant order's main charge shown as a Food line and a Soft drinks &
	beverages line. Other rows pass through. Each new row carries sr_order and sr_group."""
	cache: dict = {}
	out = []
	for r in rows:
		m = ORDER_REF.search(r.get("description") or "") if r.get("charge_type") == "Food & Beverage" else None
		info = _order_info(m.group(1), cache) if m else None
		if not m or not info or r.get("reversal_of") or r.get("corrects_row") or str(r.get("description", "")).startswith("VOID"):
			out.append(r)
			continue
		order = m.group(1)
		if info["levy"] and info["levy"] in (r.get("description") or ""):
			# the service charge line: its own name, not "Food & Beverage"
			out.append({**r, "sr_order": order, "sr_type": r.get("charge_type"), "charge_type": "Service charge",
			            "description": f"{info['outlet']} ({order})"})
			continue
		total = info["food"] + info["bev"]
		parts = []
		if total <= 0 or info["bev"] <= 0:
			parts = [(FOOD, 1.0)]
		elif info["food"] <= 0:
			parts = [(BEV, 1.0)]
		else:
			share = info["food"] / total
			parts = [(FOOD, share), (BEV, 1 - share)]
		left = {k: flt(r.get(k)) for k in money if k in r}
		for i, (grp, share) in enumerate(parts):
			row = dict(r)
			for k in left:
				row[k] = round(left[k] * share, 2) if i < len(parts) - 1 else round(left[k] - sum(
					round(left[k] * s, 2) for _g, s in parts[:-1]), 2)
			if "rate" in row:
				row["rate"] = row.get("amount")
			# the bill names the section (Food, Soft drinks & beverages), never "Food & Beverage"
			row["sr_type"], row["charge_type"] = r.get("charge_type"), grp
			row["description"] = f"{info['outlet']} ({order})"
			row["sr_order"], row["sr_group"], row["sr_outlet"] = order, grp, info["outlet"]
			out.append(row)
	return out


@frappe.whitelist()
@require_perm("Folio", "bill")
def order_items(order: str):
	"""The dishes of one restaurant order, grouped, for Show items."""
	from kamra.pos import bill_data

	b = bill_data(order)
	cats = beverage_categories(frappe.db.get_value("POS Order", order, "property"))
	cat_of = {i.item_name: (frappe.db.get_value("Menu Item", i.menu_item, "category") or "")
	          for i in frappe.get_all("POS Order Item", filters={"parent": order, "voided": 0}, fields=["item_name", "menu_item"])
	          if i.menu_item}
	items = [{"item_name": i["item_name"], "qty": i["qty"], "rate": i["rate"], "amount": i["amount"],
	          "group": BEV if cat_of.get(i["item_name"], "").strip().lower() in cats else FOOD} for i in b.get("items", [])]
	return {"order": order, "outlet": b.get("outlet_name"), "items": items, "subtotal": b.get("subtotal"),
	        "tax_parts": b.get("tax_parts"), "grand_total": b.get("grand_total"), "levy": b.get("levy")}


@frappe.whitelist()
@require_perm("Folio", "bill")
def slip_html(order: str):
	"""The restaurant-style slip of one order (80 mm, narrow and long) for printing from the browser."""
	from kamra.pos import bill_data

	b = bill_data(order)
	d = order_items(order)
	esc = html.escape
	m = lambda n: f"{flt(n):,.2f}"  # noqa: E731
	room = frappe.db.get_value("Room", frappe.db.get_value("POS Order", order, "room"), "room_number") if frappe.db.get_value("POS Order", order, "room") else None
	rows = []
	for grp in (FOOD, BEV):
		its = [i for i in d["items"] if i["group"] == grp]
		if not its:
			continue
		rows.append(f"<tr><td colspan=3 class=g>{esc(grp)}</td></tr>")
		for i in its:
			rows.append(f"<tr><td>{esc(i['item_name'])}</td><td class=q>{flt(i['qty']):g}</td><td class=a>{m(i['amount'])}</td></tr>")
		rows.append(f"<tr class=sub><td colspan=2>Subtotal</td><td class=a>{m(sum(flt(i['amount']) for i in its))}</td></tr>")
	tax = "".join(f"<tr><td colspan=2>{esc(p['label'])} {flt(p['rate']):g}%</td><td class=r>{m(p['amount'])}</td></tr>" for p in (b.get("tax_parts") or []))
	disc = f"<tr><td colspan=2>Discount</td><td class=r>-{m(b['discount_amount'])}</td></tr>" if flt(b.get("discount_amount")) else ""
	levy = f"<tr><td colspan=2>{esc(b['levy']['label'])} {flt(b['levy']['percent']):g}%</td><td class=r>{m(b['levy']['amount'])}</td></tr>" if b.get("levy") else ""
	return f"""<!doctype html><html><head><meta charset=utf-8><title>{esc(order)}</title><style>
@page{{size:80mm auto;margin:3mm}} body{{width:72mm;margin:0 auto;font:12px/1.35 'Courier New',monospace;color:#000}}
h1{{font-size:15px;text-align:center;margin:0}} .c{{text-align:center}} .r{{text-align:right}} table{{width:100%;border-collapse:collapse}}
td{{padding:1px 0;vertical-align:top}} .g{{font-weight:bold;padding-top:6px}} .q{{width:30px;text-align:right;padding-right:8px}} .a{{width:72px;text-align:right}} .sub td{{border-top:1px dotted #000}}
hr{{border:0;border-top:1px dashed #000;margin:5px 0}} .t td{{font-weight:bold;font-size:14px;border-top:1px solid #000}}
</style></head><body>
<h1>{esc(b.get('property_name') or '')}</h1><div class=c>{esc(b.get('outlet_name') or '')}</div><hr>
<div>Order: {esc(order)}{('   Table: ' + esc(str(b['table_no']))) if b.get('table_no') else ''}</div>
<div>Date : {esc(str(b.get('created') or '')[:16])}</div>
{('<div>Room : ' + esc(str(room)) + ('   Guest: ' + esc(b['customer_name']) if b.get('customer_name') else '') + '</div>') if room else ''}<hr>
<table><tr><td><b>Item</b></td><td class=q><b>Qty</b></td><td class=a><b>Amt</b></td></tr>{''.join(rows)}</table><hr>
<table><tr><td colspan=2>Subtotal</td><td class=r>{m(b.get('subtotal'))}</td></tr>{disc}{levy}{tax}
<tr class=t><td colspan=2>TOTAL</td><td class=r>{m(b.get('grand_total'))}</td></tr></table>
{('<p class=c>Posted to room ' + esc(str(room)) + '</p>') if room else ''}
</body></html>"""


def sync_pos_order_room(doc, method=None):
	"""Keep open POS Orders synced to the guest's current room after an in-house room move."""
	if doc.status != "Checked In" or not doc.room or not doc.has_value_changed("room"):
		return
	open_orders = frappe.get_all(
		"POS Order",
		filters={"reservation": doc.name, "status": ["not in", ["Settled", "Cancelled", "Void"]]},
		pluck="name",
	)
	for order_name in open_orders:
		frappe.db.set_value("POS Order", order_name, "room", doc.room, update_modified=False)
