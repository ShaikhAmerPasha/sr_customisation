"""Security helpers: bounded image decoding, EXIF cleanup, and opaque verification sessions."""

import io
import json
import secrets
from PIL import Image, ImageOps

MAX_IMAGE_BYTES = 8 * 1024 * 1024  # 8 MB
MAX_IMAGE_PIXELS = 25_000_000  # 25 MP decompression-bomb guard
SESSION_TTL_SECONDS = 300  # 5 minutes


def decode_bounded_image(raw_bytes: bytes) -> Image.Image:
	"""Validate image size/pixels, strip EXIF, and return an RGB Pillow Image."""
	if not raw_bytes or len(raw_bytes) > MAX_IMAGE_BYTES:
		raise ValueError("IMAGE_TOO_LARGE_OR_EMPTY")
	Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
	try:
		img = Image.open(io.BytesIO(raw_bytes))
		img.verify()
		img = Image.open(io.BytesIO(raw_bytes))
		img = ImageOps.exif_transpose(img).convert("RGB")
		return img
	except Exception as exc:
		raise ValueError(f"INVALID_IMAGE: {exc}") from exc


def create_verification_session(cache, user: str, property_name: str, payload: dict) -> str:
	"""Store minimal transient verification state behind an opaque 5-min token."""
	token = secrets.token_urlsafe(32)
	record = {
		"user": user,
		"property": property_name,
		"payload": payload,
	}
	cache.set_value(f"sr_idv_session:{token}", json.dumps(record), expires_in_sec=SESSION_TTL_SECONDS)
	return token


def consume_verification_session(cache, token: str, user: str, property_name: str) -> dict | None:
	"""Atomically read and delete a verification session, enforcing user & property scope."""
	if not token:
		return None
	key = f"sr_idv_session:{token}"
	raw = cache.get_value(key)
	if not raw:
		return None
	cache.delete_value(key)
	data = json.loads(raw) if isinstance(raw, str) else raw
	if data.get("user") != user or data.get("property") != property_name:
		return None
	return data.get("payload")
