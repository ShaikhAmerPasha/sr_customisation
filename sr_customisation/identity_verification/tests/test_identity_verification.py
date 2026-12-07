"""Unit, security, and performance tests for Kamra Smart ID & GST Verification."""

import datetime
import time
import unittest
import zlib
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.x509.oid import NameOID

from sr_customisation.identity_verification.providers.base import VerificationStatus
from sr_customisation.identity_verification.providers.gst_provider import normalize_and_validate_gstin
from sr_customisation.identity_verification.providers.uidai_offline import verify_secure_qr_payload
from sr_customisation.identity_verification.security import (
	consume_verification_session,
	create_verification_session,
	decode_bounded_image,
)


class _MemCache:
	def __init__(self):
		self.store = {}

	def set_value(self, k, v, expires_in_sec=300):
		self.store[k] = v

	def get_value(self, k):
		return self.store.get(k)

	def delete_value(self, k):
		self.store.pop(k, None)


def _make_test_cert_and_key():
	key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
	subject = issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "QA Test UIDAI")])
	now = datetime.datetime.now(datetime.timezone.utc)
	cert = (
		x509.CertificateBuilder()
		.subject_name(subject)
		.issuer_name(issuer)
		.public_key(key.public_key())
		.serial_number(x509.random_serial_number())
		.not_valid_before(now - datetime.timedelta(days=1))
		.not_valid_after(now + datetime.timedelta(days=30))
		.sign(key, hashes.SHA256())
	)
	return key, cert.public_bytes(serialization.Encoding.PEM)


def _build_secure_qr(key, fields: list[bytes]) -> str:
	signed_data = b"\xff".join(fields)
	sig = key.sign(signed_data, padding.PKCS1v15(), hashes.SHA256())
	compressed = zlib.compress(signed_data + sig)
	return str(int.from_bytes(compressed, "big"))


class TestIdentityVerification(unittest.TestCase):
	@classmethod
	def setUpClass(cls):
		cls.key, cls.cert_pem = _make_test_cert_and_key()
		cls.sample_fields = [
			b"V2", b"0", b"999900001234", b"Ramesh Kumar Singh", b"12-05-1990", b"M",
			b"S/O Suresh Singh", b"12 MG Road", b"Kalaburagi", b"", b"", b"585101", b"Karnataka",
		]

	def test_a04_valid_signed_qr_and_benchmark(self):
		qr = _build_secure_qr(self.key, self.sample_fields)
		t0 = time.perf_counter()
		res = verify_secure_qr_payload(qr, trusted_certs_pem=[self.cert_pem])
		elapsed_ms = (time.perf_counter() - t0) * 1000
		self.assertEqual(res.status, VerificationStatus.DOCUMENT_VERIFIED)
		self.assertEqual(res.attributes["full_name"], "Ramesh Kumar Singh")
		self.assertEqual(res.attributes["masked_reference"], "••••••••1234")
		self.assertEqual(res.dob_precision, "exact")
		self.assertLess(elapsed_ms, 2000.0)

	def test_a05_tampered_payload_rejected(self):
		qr = _build_secure_qr(self.key, self.sample_fields)
		tampered = str(int(qr) ^ 1)
		res = verify_secure_qr_payload(tampered, trusted_certs_pem=[self.cert_pem])
		self.assertIn(res.status, (VerificationStatus.INVALID_SIGNATURE, VerificationStatus.UNSUPPORTED_FORMAT))

	def test_a06_arbitrary_url_rejected(self):
		res = verify_secure_qr_payload("https://evil.example/aadhaar", trusted_certs_pem=[self.cert_pem])
		self.assertEqual(res.status, VerificationStatus.UNSUPPORTED_FORMAT)
		self.assertEqual(res.error_code, "ARBITRARY_QR_URL")

	def test_a07_missing_trust_store_fails_closed(self):
		qr = _build_secure_qr(self.key, self.sample_fields)
		res = verify_secure_qr_payload(qr, trusted_certs_pem=None)
		self.assertEqual(res.status, VerificationStatus.TRUST_UNAVAILABLE)

	def test_a14_session_replay_and_cross_property_blocked(self):
		cache = _MemCache()
		tok = create_verification_session(cache, "user1@example.com", "PropA", {"full_name": "Test"})
		self.assertIsNone(consume_verification_session(cache, tok, "user2@example.com", "PropA"))
		tok2 = create_verification_session(cache, "user1@example.com", "PropA", {"full_name": "Test"})
		self.assertIsNotNone(consume_verification_session(cache, tok2, "user1@example.com", "PropA"))
		self.assertIsNone(consume_verification_session(cache, tok2, "user1@example.com", "PropA"))

	def test_a15_oversized_image_rejected(self):
		with self.assertRaises(ValueError):
			decode_bounded_image(b"x" * (8 * 1024 * 1024 + 1))

	def test_g01_gstin_stdnum_validation(self):
		ok_bad, _, _ = normalize_and_validate_gstin("29ABCDE1234F1Z9")
		self.assertFalse(ok_bad)
		ok_good, norm, err = normalize_and_validate_gstin(" 27aapfu0939f1zv ")
		self.assertTrue(ok_good)
		self.assertEqual(norm, "27AAPFU0939F1ZV")
		self.assertIsNone(err)


if __name__ == "__main__":
	unittest.main()
