"""The bill as the guest sees it: no separate meal price when the agreed rate includes the meal.

Kamra posts a room night and a meal-plan night as two lines. When the booking has an agreed rate that covers
the meal, the guest was never charged for a meal on its own, so the bill shows one line: the room line with
the meal added in, marked "meal included". The stored folio keeps both lines (so the books, the GST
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
	r = frappe.db.get_value("Reservation", reservation, ["meal_plan", "sr_agreed_rate_typed"], as_dict=True)
	return bool(r and r.meal_plan and flt(r.sr_agreed_rate_typed) > 0)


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
				if MEAL_NOTE not in (room.get("description") or ""):
					room["description"] = f"{room.get('description') or ''}{MEAL_NOTE}"
				folded += 1
				continue
		out.append(r)
	return out, folded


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
