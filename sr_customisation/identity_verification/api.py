"""Authenticated API endpoints for Smart ID Scanner & GST Verification."""

import base64
import frappe
from frappe import _

from .providers.base import VerificationStatus
from .providers.gst_provider import lookup_gstin
from .providers.uidai_offline import decode_qr_from_image, verify_secure_qr_payload
from .security import consume_verification_session, create_verification_session, decode_bounded_image


def _require_guest_permission(property_name: str):
	if not property_name:
		frappe.throw(_("Property is required."), frappe.ValidationError)
	if not frappe.has_permission("Guest", "write"):
		frappe.throw(_("Not permitted to verify guest identity."), frappe.PermissionError)


@frappe.whitelist()
def scan_identity(property_name: str, consent_given: int | bool = 0, image_b64: str | None = None, qr_text: str | None = None):
	"""Decode and verify a guest ID (QR-first, fail-closed) into a 5-min opaque session."""
	_require_guest_permission(property_name)
	if not int(consent_given or 0):
		return {"status": VerificationStatus.CONSENT_REVOKED.value, "error_code": "CONSENT_REQUIRED"}

	if qr_text:
		res = verify_secure_qr_payload(qr_text)
	elif image_b64:
		raw_b64 = image_b64.split(",", 1)[-1]
		raw_bytes = base64.b64decode(raw_b64, validate=True)
		img = decode_bounded_image(raw_bytes)
		qrs = decode_qr_from_image(img)
		if not qrs:
			return {"status": VerificationStatus.QR_UNREADABLE.value, "error_code": "NO_QR_FOUND"}
		if len(qrs) > 1:
			return {"status": VerificationStatus.QR_UNREADABLE.value, "error_code": "MULTIPLE_QR_AMBIGUOUS"}
		res = verify_secure_qr_payload(qrs[0])
	else:
		return {"status": VerificationStatus.QR_UNREADABLE.value, "error_code": "NO_INPUT"}

	token = None
	if res.status == VerificationStatus.DOCUMENT_VERIFIED:
		token = create_verification_session(
			frappe.cache(),
			frappe.session.user,
			property_name,
			{"attributes": res.attributes, "field_sources": res.field_sources, "dob_precision": res.dob_precision},
		)

	return {
		"status": res.status.value,
		"session_token": token,
		"attributes": res.attributes,
		"field_sources": res.field_sources,
		"dob_precision": res.dob_precision,
		"error_code": res.error_code,
		"error_message": res.error_message,
	}


@frappe.whitelist()
def confirm_identity(property_name: str, session_token: str, guest: str):
	"""Atomically apply verified attributes from an opaque session to a Guest record."""
	_require_guest_permission(property_name)
	payload = consume_verification_session(frappe.cache(), session_token, frappe.session.user, property_name)
	if not payload:
		frappe.throw(_("Verification session expired, invalid, or belongs to another user/property."), frappe.ValidationError)

	attrs = payload.get("attributes") or {}
	doc = frappe.get_doc("Guest", guest)
	doc.check_permission("write")
	if attrs.get("full_name"):
		doc.full_name = attrs["full_name"]
	if attrs.get("gender"):
		doc.gender = attrs["gender"]
	if attrs.get("masked_reference"):
		doc.id_number = attrs["masked_reference"]
	doc.save()
	return {"ok": True, "status": VerificationStatus.IDENTITY_CONFIRMED.value, "guest": doc.name}


@frappe.whitelist()
def verify_gstin(gstin: str, property_name: str | None = None):
	"""Validate and look up a GSTIN."""
	if not frappe.has_permission("Reservation", "write"):
		frappe.throw(_("Not permitted to verify GSTIN."), frappe.PermissionError)
	return lookup_gstin(gstin, property_name=property_name)
