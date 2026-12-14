"""The bill as the guest sees it: no separate meal price when the agreed rate includes the meal.

Kamra posts a room night and a meal-plan night as two lines. The guest was never charged for a meal on its
own, so the bill shows one line: the room line with the meal added in, marked "meal included". The stored folio keeps both lines (so the books, the GST
split and the night audit stay as Kamra makes them). Only lines of the same night and the same tax rate are
folded, so a differently taxed meal is never hidden.
"""

import frappe
from frappe.utils import flt

import kamra.api as kamra_api

MEAL_NOTE = " · meal included"


def meal_included(reservation: str | None) -> bool:
	if not reservation:
		return False
	# the guest's bill never shows a meal price of its own: with any meal plan it is part of the room line
	return bool(frappe.db.get_value("Reservation", reservation, "meal_plan"))


def _day(row) -> str:
	return str(row.get("stay_date") or row.get("posting_date") or "")


def fold(rows: list, money=("amount", "gst_amount", "total")) -> tuple[list, int]:
	"""Rows of one bill with each Meal Plan line added into the Room line of its night. Returns the new list and
	how many meal lines were folded."""
	rooms = {}
	for r in rows:
		if r.get("charge_type") == "Room" and not r.get("reversal_of") and not r.get("corrects_row"):
			rooms.setdefault((_day(r), flt(r.get("gst_rate"))), r)
	out, folded = [], 0
	for r in rows:
		if r.get("charge_type") == "Meal Plan" and not r.get("reversal_of") and not r.get("corrects_row"):
			room = rooms.get((_day(r), flt(r.get("gst_rate"))))
			if room is not None:
				for k in money:
					if k in room and k in r:
						room[k] = round(flt(room[k]) + flt(r[k]), 2)
				if "rate" in room:
					room["rate"] = room.get("amount")
				folded += 1
				continue
		out.append(r)
	return out, folded


def merge_orders(rows: list) -> list:
	"""An invoice shows restaurant orders as one line per outlet, day, group (Food, Soft drinks & beverages) and tax
	rate, not one per order. The line keeps the order numbers (sr_orders) so the dishes can still be shown."""
	out, seen = [], {}
	for ln in rows:
		g = ln.get("sr_group")
		if not g:
			out.append(ln)
			continue
		outlet = ln.get("sr_outlet") or (ln.get("description") or "").split(" (")[0]
		key = (str(ln.get("posting_date")), outlet, g, flt(ln.get("gst_rate")))
		if key in seen:
			for k in ("amount", "gst_amount", "total", "rate"):
				if k in ln:
					seen[key][k] = round(flt(seen[key].get(k)) + flt(ln.get(k)), 2)
			seen[key]["sr_orders"].append(ln.get("sr_order"))
			continue
		row = dict(ln, description=outlet, charge_type=g, sr_orders=[ln.get("sr_order")])
		seen[key] = row
		out.append(row)
	return out


def split_heads(data: dict) -> None:
	"""The summary says Food and Soft drinks & beverages apart, not one Food & Beverage head."""
	heads = data.get("summary_by_head") or []
	fb = next((h for h in heads if h["head"] == "Food & Beverage"), None)
	if not fb:
		return
	mine: dict = {}
	for ln in data["lines"]:
		if ln.get("sr_order"):
			h = mine.setdefault(ln["charge_type"], {"head": ln["charge_type"], "amount": 0.0, "tax": 0.0, "total": 0.0,
			                                        "lines": 0, "service_code": ln.get("service_code") or fb.get("service_code")})
			h["amount"] += flt(ln.get("amount"))
			h["tax"] += flt(ln.get("gst_amount"))
			h["total"] += flt(ln.get("total"))
			h["lines"] += 1
	if not mine:
		return
	rest = {k: round(fb[k] - sum(h[k] for h in mine.values()), 2) for k in ("amount", "tax", "total")}
	new = []
	for h in heads:
		if h is not fb:
			new.append(h)
			continue
		new += [{**x, "amount": round(x["amount"], 2), "tax": round(x["tax"], 2), "total": round(x["total"], 2)} for x in mine.values()]
		if rest["amount"] > 0.004 or rest["total"] > 0.004:
			new.append({**fb, **rest, "lines": max(1, fb["lines"] - sum(x["lines"] for x in mine.values()))})
	data["summary_by_head"] = new


@frappe.whitelist()
def folio_invoice(folio: str):
	data = kamra_api.folio_invoice(folio)
	try:
		from sr_customisation import pos_view

		# restaurant bills: Food and Soft drinks & beverages, dishes on request
		data["lines"] = pos_view.split_fb(data["lines"])
		data["folio"]["charges"] = pos_view.split_fb(data["folio"].get("charges") or [])
		n_lines = 0
		if meal_included((data.get("stay") or {}).get("reservation")):
			data["lines"], n_lines = fold(data["lines"])
			data["folio"]["charges"], _n = fold(data["folio"]["charges"])
		split_heads(data)
		res_name = (data.get("stay") or {}).get("reservation")
		if res_name:
			from sr_customisation.stay_rules import title_of
			data.setdefault("guest", {})["sr_title"] = title_of(frappe.db.get_value("Reservation", res_name, "guest"))
			from sr_customisation.invoice_address import buyer
			data["sr_buyer"] = buyer(res_name)
		if data["folio"].get("status") == "Closed":
			data["lines"] = merge_orders(data["lines"])
			data["folio"]["charges"] = merge_orders(data["folio"]["charges"])
			shown = {}
			for ln in data["lines"]:
				if ln.get("sr_orders"):
					shown[ln["charge_type"]] = shown.get(ln["charge_type"], 0) + 1
			for h in data.get("summary_by_head", []):
				if h["head"] in shown:
					h["lines"] = shown[h["head"]]
		data["statement"] = kamra_api._folio_statement(data["lines"], data["payments"])
		if n_lines:
			heads = {h["head"]: h for h in data.get("summary_by_head", [])}
			meal, room = heads.get("Meal Plan"), heads.get("Room")
			if meal and room and meal["lines"] == n_lines:
				for k in ("amount", "tax", "total"):
					room[k] += meal[k]
				data["summary_by_head"] = [h for h in data["summary_by_head"] if h is not meal]
			data["sr_meal_included"] = True
	except Exception:
		frappe.log_error(title=f"Bill display change failed for {folio}")
	return data


@frappe.whitelist()
def checkout_context(**kw):
	"""Kamra's checkout data with restaurant bills shown as Food and Soft drinks & beverages."""
	kw.pop("cmd", None)
	ctx = kamra_api.checkout_context(**kw)
	try:
		from sr_customisation import pos_view

		for g in ctx.get("groups", {}).values():
			g["lines"] = pos_view.split_fb(g.get("lines") or [])
		for f in ctx.get("folios", []):
			f["charges"] = pos_view.split_fb(f.get("charges") or [])
	except Exception:
		frappe.log_error(title="Checkout bill display change failed")
	return ctx
