"""Shared status codes and result contracts for identity & GST verification."""

from dataclasses import dataclass, field
from enum import Enum


class VerificationStatus(str, Enum):
	NOT_VERIFIED = "NOT_VERIFIED"
	OCR_ONLY = "OCR_ONLY"
	QR_UNREADABLE = "QR_UNREADABLE"
	UNSUPPORTED_FORMAT = "UNSUPPORTED_FORMAT"
	INVALID_SIGNATURE = "INVALID_SIGNATURE"
	TRUST_UNAVAILABLE = "TRUST_UNAVAILABLE"
	DOCUMENT_VERIFIED = "DOCUMENT_VERIFIED"
	DATA_MISMATCH = "DATA_MISMATCH"
	IDENTITY_CONFIRMED = "IDENTITY_CONFIRMED"
	MANUAL_CHECK = "MANUAL_CHECK"
	CONSENT_REVOKED = "CONSENT_REVOKED"


@dataclass
class VerificationResult:
	status: VerificationStatus
	attributes: dict = field(default_factory=dict)
	field_sources: dict = field(default_factory=dict)
	dob_precision: str = "unknown"  # exact | year | unknown
	warnings: list[str] = field(default_factory=list)
	error_code: str | None = None
	error_message: str | None = None
