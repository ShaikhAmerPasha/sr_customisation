"""QR-first UIDAI Secure QR decoder and fail-closed signature verifier."""

import zlib
import zxingcpp
from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding
from PIL import Image

from .base import VerificationResult, VerificationStatus

MAX_DECOMPRESSED_BYTES = 64 * 1024  # 64 KB decompression-bomb guard
SIGNATURE_LEN = 256  # 2048-bit RSA signature


def decode_qr_from_image(img: Image.Image) -> list[str]:
	"""Decode QR codes from a Pillow image using ZXing-C++."""
	results = zxingcpp.read_barcodes(img, formats=zxingcpp.BarcodeFormat.QRCode)
	return [r.text for r in results if r.text]


def _decompress_bounded(data: bytes) -> bytes:
	"""Decompress zlib payload with strict output size bound."""
	d = zlib.decompressobj()
	out = d.decompress(data, MAX_DECOMPRESSED_BYTES + 1)
	if len(out) > MAX_DECOMPRESSED_BYTES:
		raise ValueError("DECOMPRESSION_BOMB")
	return out


def verify_secure_qr_payload(
	qr_text: str,
	trusted_certs_pem: list[bytes] | None = None,
) -> VerificationResult:
	"""Parse and cryptographically verify a UIDAI Secure QR payload (fail-closed)."""
	if not qr_text or not qr_text.strip():
		return VerificationResult(status=VerificationStatus.QR_UNREADABLE, error_code="EMPTY_QR")

	raw = qr_text.strip()
	if raw.lower().startswith(("http://", "https://", "upi://")):
		return VerificationResult(
			status=VerificationStatus.UNSUPPORTED_FORMAT,
			error_code="ARBITRARY_QR_URL",
			error_message="Generic QR URLs are not accepted as identity documents.",
		)

	if not raw.isdigit():
		return VerificationResult(
			status=VerificationStatus.UNSUPPORTED_FORMAT,
			error_code="NON_SECURE_QR",
			error_message="Only numeric UIDAI Secure QR payloads are supported.",
		)

	try:
		big_int = int(raw)
		byte_len = (big_int.bit_length() + 7) // 8
		compressed = big_int.to_bytes(byte_len, "big")
		decompressed = _decompress_bounded(compressed)
	except Exception as exc:
		return VerificationResult(
			status=VerificationStatus.UNSUPPORTED_FORMAT,
			error_code="MALFORMED_QR_PAYLOAD",
			error_message=str(exc),
		)

	if len(decompressed) <= SIGNATURE_LEN:
		return VerificationResult(
			status=VerificationStatus.UNSUPPORTED_FORMAT,
			error_code="PAYLOAD_TOO_SHORT",
		)

	if not trusted_certs_pem:
		return VerificationResult(
			status=VerificationStatus.TRUST_UNAVAILABLE,
			error_code="NO_TRUSTED_UIDAI_CERTS",
			error_message="Trusted UIDAI public certificates are not configured; failing closed.",
		)

	signed_data = decompressed[:-SIGNATURE_LEN]
	signature = decompressed[-SIGNATURE_LEN:]

	verified = False
	for pem in trusted_certs_pem:
		try:
			cert = x509.load_pem_x509_certificate(pem)
			cert.public_key().verify(signature, signed_data, padding.PKCS1v15(), hashes.SHA256())
			verified = True
			break
		except Exception:
			continue

	if not verified:
		return VerificationResult(
			status=VerificationStatus.INVALID_SIGNATURE,
			error_code="SIGNATURE_VERIFICATION_FAILED",
			error_message="UIDAI Secure QR signature did not verify against trusted certificates.",
		)

	fields = signed_data.split(b"\xff")
	def _s(idx: int) -> str:
		if idx < len(fields):
			return fields[idx].decode("utf-8", errors="replace").strip()
		return ""

	dob_raw = _s(4)
	dob_precision = "exact" if len(dob_raw) == 10 else ("year" if len(dob_raw) == 4 else "unknown")
	ref_id = _s(2)
	last4 = ref_id[-4:] if len(ref_id) >= 4 else ""

	attrs = {
		"full_name": _s(3),
		"dob": dob_raw,
		"gender": _s(5),
		"document_address": ", ".join(p for p in [_s(6), _s(7), _s(8), _s(9), _s(10)] if p),
		"district": _s(8),
		"state": _s(12),
		"pin": _s(11),
		"masked_reference": f"••••••••{last4}" if last4 else "",
	}
	sources = {k: "uidai_secure_qr" for k, v in attrs.items() if v}
	return VerificationResult(
		status=VerificationStatus.DOCUMENT_VERIFIED,
		attributes=attrs,
		field_sources=sources,
		dob_precision=dob_precision,
	)
