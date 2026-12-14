"""Front-desk rules that Kamra leaves open: a payment reference on every non-cash payment, and a signed
registration card before check-in.

Both are checked on the server, so the booking screen, the API and an agent cannot skip them.
`runtime_patches` wraps the Kamra functions that call these.
"""

import json
import re

import frappe
from frappe import _

from kamra.authz import require_perm

# modes that must carry the slip / UTR / transaction number. Cash needs none; OTA Prepaid has the OTA reference,
# Company Credit goes on the company's account and Payment Link carries the gateway's link id.
REFERENCE_MODES = {"card", "upi", "qris", "bank transfer"}
MIN_REFERENCE = 4


# Kamra fills these in when the desk typed nothing: they are no reference
_FILLER = ("deposit:", "trip:", "security-deposit:")
# the restaurant's own bill reference on a room-posted or corrected POS payment: Kamra writes it, not the desk
_SYSTEM = ("pos ",)


def _clean(reference) -> str:
	ref = (reference or "").strip()
	return "" if ref.lower().startswith(_FILLER) else ref


def require_reference(mode, reference, kind=None, idempotency_key=None) -> None:
	"""A card, UPI, QR or bank transfer payment needs its reference, and one reference pays once."""
	if str(mode or "").strip().lower() not in REFERENCE_MODES or (kind or "") == "Refund":
		return
	if idempotency_key and frappe.db.exists("Folio Payment", {"idempotency_key": idempotency_key}):
		return  # a retry of a payment already saved is replayed by Kamra
	ref = _clean(reference)
	if ref.lower().startswith(_SYSTEM):
		return
	if len(re.sub(r"\W", "", ref)) < MIN_REFERENCE:
		frappe.throw(
			_("Enter the {0} reference number (card slip / approval code, UPI transaction ID or bank UTR, at least {1} characters).").format(mode, MIN_REFERENCE),
			title=_("Payment reference"))
	if frappe.db.exists("Folio Payment", {"mode": mode, "reference": ref, "payment_kind": ("!=", "Refund")}):
		frappe.throw(_("{0} reference {1} is already recorded on another payment. Check the number.").format(mode, ref),
		             title=_("Payment reference"))


def registration_card_signed(res) -> bool:
	"""Signed on screen (image saved) or on the printed card (step recorded by the desk)."""
	if str(res.get("precheckin_signature") or "").startswith("data:image"):
		return True
	try:
		steps = json.loads(res.get("checkin_steps") or "{}")
	except ValueError:
		steps = {}
	return (steps.get("registration_card") or {}).get("state") == "done"


def card_signed(reservation) -> bool:
	res = frappe.db.get_value("Reservation", reservation, ["precheckin_signature", "checkin_steps"], as_dict=True)
	return bool(res and registration_card_signed(res))


def main_guest_has_id(reservation) -> bool:
	res = frappe.db.get_value("Reservation", reservation, ["guest", "id_document"], as_dict=True)
	guest = frappe.db.get_value("Guest", res.guest, ["id_number", "id_file"], as_dict=True) if res and res.guest else None
	return bool(guest and (guest.id_number or guest.id_file) or (res and res.id_document))


def check_in_problem(reservation) -> str | None:
	"""What stops a booked stay checking in, or None. Only the main guest (the one the room is booked under) needs
	name, phone and ID; the other guests are optional. The registration card must be signed."""
	if frappe.flags.get("kamra_checkin_steps_off"):
		return None
	res = frappe.db.get_value("Reservation", reservation,
		["status", "guest", "guest_name", "precheckin_signature", "checkin_steps", "id_document"], as_dict=True)
	if not res or res.status != "Confirmed":
		return None
	guest = frappe.db.get_value("Guest", res.guest, ["full_name", "phone", "id_number", "id_file"], as_dict=True) if res.guest else None
	missing = []
	if not (res.guest_name or (guest and guest.full_name)):
		missing.append(_("name"))
	if not (guest and (guest.phone or "").strip()):
		missing.append(_("phone number"))
	if not (guest and (guest.id_number or guest.id_file) or res.id_document):
		missing.append(_("ID"))
	if missing:
		return _("The main guest {0} needs: {1}. The other guests are optional.").format(res.guest_name or "", ", ".join(missing))
	if not registration_card_signed(res):
		return _("{0} has not signed the registration card. Have the guest sign on screen (or tick that they signed the printed card), then check in.").format(res.guest_name)
	return None


def require_check_in_ready(reservation) -> None:
	problem = check_in_problem(reservation)
	if problem:
		frappe.throw(problem, title=_("Check-in not ready"))


# ── guest title (Mr, Mrs, ...) ────────────────────────────────────────────────────────────────────────────────
TITLES = ("Mr", "Mrs", "Ms", "Miss", "Master", "Dr", "Prof", "Capt", "Col", "Rev")


def title_of(guest) -> str:
	return (frappe.db.get_value("Guest", guest, "sr_title") or "") if guest else ""


def titled(name, title) -> str:
	"""'Mrs' + 'Asha Rao' -> 'Mrs Asha Rao'; a name that already starts with the title is left alone."""
	name = (name or "").strip()
	return f"{title} {name}".strip() if title and not name.lower().startswith(title.lower() + " ") else name


def _with_title(out, guest):
	if isinstance(out, dict):
		out.setdefault("guest", {})
		if isinstance(out["guest"], dict):
			out["guest"]["sr_title"] = title_of(guest)
	return out


@frappe.whitelist()
def reservation_detail(**kw):
	"""Kamra's reservation page data, with the guest's title."""
	import kamra.api as kamra_api
	kw.pop("cmd", None)
	return _with_title(kamra_api.reservation_detail(**kw), frappe.db.get_value("Reservation", kw.get("reservation"), "guest"))


@frappe.whitelist()
def checkin_flow(**kw):
	"""Kamra's guided check-in data, with the guest's title."""
	import kamra.checkin as kamra_checkin
	kw.pop("cmd", None)
	return _with_title(kamra_checkin.checkin_flow(**kw), frappe.db.get_value("Reservation", kw.get("reservation"), "guest"))


@frappe.whitelist(methods=["POST"])
@require_perm("Reservation", "guided_check_in")
def set_title(reservation: str, title: str | None = None):
	"""Set (or clear) the title of the booking's main guest at check-in."""
	title = (title or "").strip()
	if title and title not in TITLES:
		frappe.throw(_("Title must be one of: {0}.").format(", ".join(TITLES)))
	guest = frappe.db.get_value("Reservation", reservation, "guest")
	if not guest:
		frappe.throw(_("This booking has no guest record yet."))
	frappe.db.set_value("Guest", guest, "sr_title", title or None, update_modified=False)
	return {"sr_title": title}
