"""The always-on ID desk: a camera at the front desk reads cards as guests show them; check-in picks them up.

The desk page (a browser that stays open on the front-desk PC) sends each photo here. The card is read at once,
and the result waits in a short inbox so the receptionist can press "Use scanned card" on whichever check-in
is open. The inbox is the server cache (Redis), never the database: an entry is gone after INBOX_MINUTES, or
as soon as it is used or discarded. No video is stored, only one still per card, and only while it waits.

Check-in and check-out stay Kamra's own: using a scanned card puts the same fields on the same form as the
camera on the check-in screen did.
"""

from __future__ import annotations

import time
import uuid

import frappe
from frappe import _

from kamra.authz import require_perm

INBOX_MINUTES = 15
MAX_WAITING = 20
MAX_IMAGE_CHARS = 11_000_000  # a base64 photo of up to about 8 MB, as the card reader accepts
_KEY = "sr_id_desk:{}"  # one hash per property: a field per waiting card, so each write is atomic
_IMG = "sr_id_desk_img:{}"  # the photo of one waiting card, apart from the list so a poll does not carry it


def _cache():
	"""Frappe v15 first offered `frappe.cache()`, later `frappe.cache`; v16 has only the object."""
	c = frappe.cache
	return c if hasattr(c, "get_value") else c()


def _mask(number: str) -> str:
	"""What a list may show: the last four characters only."""
	n = "".join(str(number or "").split())
	return f"{'•' * max(len(n) - 4, 0)}{n[-4:]}" if n else ""


def _load(property: str) -> list[dict]:
	"""The entries still within their time, oldest first. Expired ones are dropped on the way."""
	cache = _cache()
	rows = cache.hgetall(_KEY.format(property)) or {}
	cutoff = time.time() - INBOX_MINUTES * 60
	old = [k for k, r in rows.items() if r.get("at", 0) < cutoff]
	for k in old:  # one key at a time: the v15 wrapper takes a single key
		cache.hdel(_KEY.format(property), k)
	return sorted((r for k, r in rows.items() if k not in old), key=lambda r: r["at"])


def _summary(r: dict) -> dict:
	read = r["read"]
	return {
		"id": r["id"], "id_type": read.get("id_type"), "number": _mask(read.get("id_number")),
		"full_name": read.get("full_name") or "", "number_ok": read.get("number_ok"),
		"warnings": read.get("warnings") or [], "seconds_ago": int(time.time() - r["at"]),
		"seconds_left": max(int(r["at"] + INBOX_MINUTES * 60 - time.time()), 0),
	}


def _guard(property: str) -> None:
	if not (property or "").strip():  # Kamra's property check lets an empty name through
		frappe.throw(_("Property is required."))
	from kamra.crs import assert_property_access

	assert_property_access(property)


def _same_card(a: dict, b: dict) -> bool:
	"""The same card: same type and number; or, when a number could not be read, same type and name."""
	if a.get("id_type") != b.get("id_type"):
		return False
	if a.get("id_number") and b.get("id_number"):
		return a["id_number"] == b["id_number"]
	return bool(a.get("full_name")) and a.get("full_name") == b.get("full_name")


@frappe.whitelist(methods=["POST"])
@require_perm("Guest", "handle_guests")
def scan(property: str, image: str) -> dict:
	"""Read one photo from the desk camera and put the card in the inbox.

	A card that is already waiting stays as it is (its 15 minutes are not renewed by showing it again)."""
	_guard(property)
	if len(image or "") > MAX_IMAGE_CHARS:
		frappe.throw(_("That picture is too large."))
	from sr_customisation.id_reader import read_image

	read = read_image(property, image)
	rows = _load(property)
	for r in rows:
		if _same_card(r["read"], read):
			return {**_summary(r), "waiting": len(rows)}
	if len(rows) >= MAX_WAITING:
		frappe.throw(_("{0} cards are waiting. Use or remove some before scanning more.").format(MAX_WAITING))
	entry = {"id": uuid.uuid4().hex[:12], "at": time.time(), "read": read}
	_cache().set_value(_IMG.format(entry["id"]), image, expires_in_sec=INBOX_MINUTES * 60)
	_cache().hset(_KEY.format(property), entry["id"], entry)
	_cache().expire_key(_KEY.format(property), INBOX_MINUTES * 60 + 60)
	return {**_summary(entry), "waiting": len(rows) + 1}


@frappe.whitelist()
@require_perm("Guest", "handle_guests")
def inbox(property: str) -> list[dict]:
	"""The cards waiting, newest first. No photo and no full number: those come only when a card is picked."""
	_guard(property)
	return [_summary(r) for r in reversed(_load(property))]


@frappe.whitelist(methods=["POST"])
@require_perm("Guest", "handle_guests")
def get(property: str, entry: str) -> dict:
	"""One waiting card in full, to fill the check-in form. It stays in the inbox until `done`."""
	_guard(property)
	r = _cache().hget(_KEY.format(property), entry)
	image = _cache().get_value(_IMG.format(entry))
	if not r or not image or r.get("at", 0) < time.time() - INBOX_MINUTES * 60:
		frappe.throw(_("This scanned card has expired or was already used. Scan it again."))
	return {"read": r["read"], "image": image}


@frappe.whitelist(methods=["POST"])
@require_perm("Guest", "handle_guests")
def done(property: str, entry: str) -> dict:
	"""Take a card out of the inbox: it was used, or the desk threw it away."""
	_guard(property)
	_cache().hdel(_KEY.format(property), entry)
	_cache().delete_value(_IMG.format(entry))
	return {"waiting": len(_load(property))}
