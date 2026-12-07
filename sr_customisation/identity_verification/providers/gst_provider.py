"""GSTIN normalization, local checksum (python-stdnum), and provider adapter."""

from stdnum.in_ import gstin as stdnum_gstin


def normalize_and_validate_gstin(raw: str) -> tuple[bool, str, str | None]:
	"""Normalize GSTIN and validate format/checksum via python-stdnum."""
	cleaned = (raw or "").strip().upper()
	if not cleaned:
		return False, "", "GSTIN is required."
	if not stdnum_gstin.is_valid(cleaned):
		return False, cleaned, "Invalid GSTIN format or check character."
	return True, cleaned, None


def lookup_gstin(raw: str, property_name: str | None = None) -> dict:
	"""Validate GSTIN locally first, then delegate to India Compliance or configured provider."""
	ok, norm, err = normalize_and_validate_gstin(raw)
	if not ok:
		return {"ok": False, "gstin": norm, "error": err, "source": "local_stdnum"}

	# Reuse existing sr_customisation.gst.lookup if running inside Frappe
	try:
		from sr_customisation.gst import lookup as sr_gst_lookup
		return sr_gst_lookup(norm, property=property_name)
	except Exception as exc:
		return {"ok": False, "gstin": norm, "error": str(exc), "source": "provider_error"}
