"""Typed ID numbers must be valid before they are kept: Aadhaar (12 digits, Verhoeff check digit) and PAN.

Kamra only checks that the ID *type* is allowed. The camera path already flags a wrong number; this closes the
typed path. An already-masked value (••••1234) is left alone: it was checked when it was first stored.
"""

import re

import frappe
from frappe import _

PAN_ENTITY = "PCHFATBLJG"


def clean(id_type: str | None, value: str | None) -> str | None:
	"""The number in its stored form, or None when it is blank/masked. Throws when it is not valid."""
	v = (value or "").strip()
	if not v or "•" in v or "*" in v:
		return None
	if id_type == "Aadhaar":
		digits = re.sub(r"[\s-]", "", v)
		if not re.fullmatch(r"[2-9]\d{11}", digits):
			frappe.throw(_("An Aadhaar number has 12 digits and does not start with 0 or 1."), title=_("Aadhaar number"))
		from sr_customisation.id_reader import verhoeff_ok
		if not verhoeff_ok(digits):
			frappe.throw(_("This Aadhaar number is not valid: its check digit does not match. Check the number."), title=_("Aadhaar number"))
		return digits
	if id_type == "PAN":
		pan = v.upper()
		if not re.fullmatch(r"[A-Z]{5}\d{4}[A-Z]", pan) or pan[3] not in PAN_ENTITY:
			frappe.throw(_("A PAN looks like ABCPE1234F: 5 letters, 4 digits, 1 letter (the 4th letter is the holder type)."), title=_("PAN"))
		return pan
	return None
