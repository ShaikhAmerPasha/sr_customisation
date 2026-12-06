"""A card payment needs the card's expiry (MM/YY), stored beside the network and the last 4 digits.

Two Kamra functions take a card payment: `kamra.api.add_folio_payment` (every folio payment: checkout, advance,
batch, walk-in, group) and `kamra.pos.pay_order`. `runtime_patches` wraps both. When a card network is given, the
wrapper reads the expiry from the request, checks it, and holds it while the original runs; `attach_folio` /
`attach` write it on the payment being saved. Refunds, payment-mode changes and callers that send no network are
not touched, as in Kamra.
"""

import json
import re
from datetime import date

import frappe
from frappe import _


def normalize(value: str | None) -> str:
	"""'8/27', '08 / 27', '0827' -> '08/27'. Throws when it is not a real, unexpired month."""
	v = re.sub(r"\s", "", value or "")
	m = re.fullmatch(r"(\d{1,2})[/-]?(\d{2})", v)
	if not m or not 1 <= int(m.group(1)) <= 12:
		frappe.throw(_("Enter the card's expiry as MM/YY, for example 08/27."), title=_("Card expiry"))
	month, year = int(m.group(1)), 2000 + int(m.group(2))
	today = date.today()
	if (year, month) < (today.year, today.month):
		frappe.throw(_("This card has expired ({0}). Take another card.").format(f"{month:02d}/{year % 100:02d}"), title=_("Card expiry"))
	if year > today.year + 25:
		frappe.throw(_("That expiry year is too far ahead. Check the card."), title=_("Card expiry"))
	return f"{month:02d}/{year % 100:02d}"


def _same(a, b) -> bool:
	return str(a or "").strip() == str(b or "").strip()


def from_request(folio=None, reference=None, amount=None, idempotency_key=None) -> str | None:
	"""The expiry sent with this card payment: the single value, or the matching row of a batch of payments."""
	fd = frappe.form_dict
	one = fd.get("card_expiry") or fd.get("payment_card_expiry")
	if one:
		return one
	rows = fd.get("payments")
	if isinstance(rows, str):
		try:
			rows = json.loads(rows)
		except ValueError:
			rows = None
	for r in rows if isinstance(rows, list) else []:
		if not isinstance(r, dict) or str(r.get("mode", "")).lower() != "card":
			continue
		if idempotency_key and _same(r.get("idempotency_key"), idempotency_key):
			return r.get("card_expiry")
		try:
			same_amount = abs(float(r.get("amount") or 0) - float(amount or 0)) < 0.005
		except (TypeError, ValueError):
			same_amount = False
		if _same(r.get("folio"), folio) and _same(r.get("reference"), reference) and same_amount:
			return r.get("card_expiry")
	return None


def hold(mode, network, **row) -> None:
	"""Before a card payment is saved: require and check the expiry, hold it for `attach*`."""
	if str(mode or "").lower() != "card" or not (network or "").strip():
		return
	raw = from_request(**row)
	if not (raw or "").strip():
		frappe.throw(_("Enter the card's expiry (MM/YY) for the Card payment."), title=_("Card expiry"))
	frappe.flags.sr_card_expiry = normalize(raw)


def release() -> None:
	frappe.flags.pop("sr_card_expiry", None)


def attach(doc, method=None) -> None:
	"""POS Order validate: write the held expiry on the order being paid."""
	exp = frappe.flags.get("sr_card_expiry")
	if exp and doc.meta.has_field("sr_card_expiry") and (doc.get("payment_mode") or "") == "Card":
		doc.sr_card_expiry = exp


def attach_folio(doc, method=None) -> None:
	"""Folio validate: a folio payment is a row of the folio; the held expiry goes on its newest Card row."""
	exp = frappe.flags.get("sr_card_expiry")
	if not exp:
		return
	rows = [r for r in doc.get("payments") or [] if (r.get("mode") or "") == "Card" and not r.get("sr_card_expiry")]
	if rows and rows[-1].is_new():
		rows[-1].sr_card_expiry = exp
