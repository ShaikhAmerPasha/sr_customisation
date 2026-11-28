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
		if not meal_included((data.get("stay") or {}).get("reservation")):
			return data
		data["lines"], n_lines = fold(data["lines"])
		charges = data["folio"].get("charges") or []
		data["folio"]["charges"], _n = fold(charges)
		if n_lines:
			data["statement"] = kamra_api._folio_statement(data["lines"], data["payments"])
			heads = {h["head"]: h for h in data.get("summary_by_head", [])}
			meal, room = heads.get("Meal Plan"), heads.get("Room")
			if meal and room and meal["lines"] == n_lines:
				for k in ("amount", "tax", "total"):
					room[k] += meal[k]
				data["summary_by_head"] = [h for h in data["summary_by_head"] if h is not meal]
		data["sr_meal_included"] = True
	except Exception:
		frappe.log_error(title=f"Meal fold failed for {folio}")
	return data
