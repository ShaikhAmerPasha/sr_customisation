"""Read an ID card from a photo, on this server only.

The desk camera takes one photo of a card. This module reads it without sending it anywhere:
1. a QR on the card (Aadhaar) or the two machine-readable lines of a passport go to Kamra's own readers
   (kamra.id_scan), which check their digits;
2. otherwise OCR (RapidOCR, runs on this server's CPU) turns the printed text into lines, and a parser
   per card type (Aadhaar, PAN, driving licence, voter ID) picks out the fields. Card numbers are checked
   (Aadhaar checksum, PAN, licence and voter ID patterns).

Nothing is stored here. The photo is read in memory and dropped. The desk checks the fields, then saves
the guest and the photo through Kamra's usual calls.
"""

from __future__ import annotations

import base64
import re
from datetime import date

import frappe
from frappe import _

from kamra.authz import require_perm

MAX_BYTES = 8 * 1024 * 1024
MAX_SIDE = 1800

_ocr = None

# Verhoeff checksum (the check digit of an Aadhaar number)
_D = (
	(0, 1, 2, 3, 4, 5, 6, 7, 8, 9), (1, 2, 3, 4, 0, 6, 7, 8, 9, 5), (2, 3, 4, 0, 1, 7, 8, 9, 5, 6),
	(3, 4, 0, 1, 2, 8, 9, 5, 6, 7), (4, 0, 1, 2, 3, 9, 5, 6, 7, 8), (5, 9, 8, 7, 6, 0, 4, 3, 2, 1),
	(6, 5, 9, 8, 7, 1, 0, 4, 3, 2), (7, 6, 5, 9, 8, 2, 1, 0, 4, 3), (8, 7, 6, 5, 9, 3, 2, 1, 0, 4),
	(9, 8, 7, 6, 5, 4, 3, 2, 1, 0),
)
_P = (
	(0, 1, 2, 3, 4, 5, 6, 7, 8, 9), (1, 5, 7, 6, 2, 8, 3, 0, 9, 4), (5, 8, 0, 3, 7, 9, 6, 1, 4, 2),
	(8, 9, 1, 6, 0, 4, 3, 5, 2, 7), (9, 4, 5, 3, 1, 2, 6, 8, 7, 0), (4, 2, 8, 6, 5, 7, 3, 9, 0, 1),
	(2, 7, 9, 3, 8, 0, 6, 4, 1, 5), (7, 0, 4, 6, 9, 1, 3, 2, 5, 8),
)

STATE_CODES = {
	"AN", "AP", "AR", "AS", "BR", "CH", "CG", "DD", "DL", "DN", "GA", "GJ", "HP", "HR", "JH", "JK", "KA",
	"KL", "LA", "LD", "MH", "ML", "MN", "MP", "MZ", "NL", "OD", "OR", "PB", "PY", "RJ", "SK", "TN", "TR",
	"TS", "UK", "UP", "UA", "WB",
}


def verhoeff_ok(number: str) -> bool:
	c = 0
	for i, ch in enumerate(reversed(number)):
		c = _D[c][_P[i % 8][int(ch)]]
	return c == 0


def _age(dob: str | None) -> int | None:
	if not dob:
		return None
	d, today = date.fromisoformat(dob), date.today()
	return today.year - d.year - ((today.month, today.day) < (d.month, d.day))


def _date(text: str) -> str | None:
	m = re.search(r"\b(\d{1,2})[/\-. ](\d{1,2})[/\-. ](\d{4})\b", text)
	if not m:
		return None
	try:
		return date(int(m.group(3)), int(m.group(2)), int(m.group(1))).isoformat()
	except ValueError:
		return None


def _name(text: str) -> str:
	text = re.sub(r"[^A-Za-z .'-]", " ", text)
	return " ".join(w for w in text.split() if w).title()


def _is_name(text: str) -> bool:
	letters = re.sub(r"[^A-Za-z]", "", text)
	return len(letters) >= 3 and len(letters) >= 0.8 * len(re.sub(r"\s", "", text))


# --- image ------------------------------------------------------------------------------------------

def _image(data: str):
	import cv2
	import numpy as np

	if "," in data[:100]:
		data = data.split(",", 1)[1]
	try:
		raw = base64.b64decode(data, validate=False)
	except Exception:
		frappe.throw(_("That is not a picture."))
	if len(raw) > MAX_BYTES:
		frappe.throw(_("That picture is too big."))
	img = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
	if img is None:
		frappe.throw(_("That is not a picture."))
	h, w = img.shape[:2]
	if max(h, w) > MAX_SIDE:
		k = MAX_SIDE / max(h, w)
		img = cv2.resize(img, (int(w * k), int(h * k)), interpolation=cv2.INTER_AREA)
	return img


def _qr_text(img) -> str | None:
	import cv2

	det = cv2.QRCodeDetector()
	for variant in (img, cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)):
		try:
			text, _pts, _raw = det.detectAndDecode(variant)
		except cv2.error:
			text = ""
		if text:
			return text
	return None


def _run_ocr(img) -> list[str]:
	global _ocr
	if _ocr is None:
		from rapidocr_onnxruntime import RapidOCR

		_ocr = RapidOCR()
	result, _t = _ocr(img)
	if not result:
		return []
	# top to bottom, then left to right; boxes on the same text line share a y within a few pixels
	rows = sorted(result, key=lambda r: (round(min(p[1] for p in r[0]) / 12), min(p[0] for p in r[0])))
	return [r[1].strip() for r in rows if r[1].strip()]


def _ocr_lines(img) -> list[str]:
	"""OCR the photo; when it finds little, try again with cleaned-up copies (webcam photos of a card in poor
	light, light text on a dark card). Stops at the first copy that gives enough text."""
	import cv2

	lines = _run_ocr(img)
	if len(lines) >= 3:
		return lines
	gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
	clahe = cv2.createCLAHE(3.0, (8, 8)).apply(gray)
	best = lines
	for variant in (clahe, cv2.resize(clahe, None, fx=1.6, fy=1.6, interpolation=cv2.INTER_CUBIC), 255 - gray):
		got = _run_ocr(variant)
		if len(got) > len(best):
			best = got
		if len(best) >= 3:
			break
	return best


# --- card parsers -----------------------------------------------------------------------------------

def _after_label(lines: list[str], label: re.Pattern, skip: re.Pattern | None = None) -> str | None:
	"""The text on the same line after a label, else the next line."""
	for i, ln in enumerate(lines):
		if skip and skip.search(ln):
			continue
		m = label.search(ln)
		if not m:
			continue
		rest = ln[m.end():].strip(" :-/")
		if rest and _is_name(rest):
			return rest
		if i + 1 < len(lines) and _is_name(lines[i + 1]):
			return lines[i + 1]
	return None


def _address(lines: list[str]) -> tuple[str, str]:
	"""Text after "Address" up to the 6-digit pincode; the pincode is returned as the second value."""
	start = next((i for i, ln in enumerate(lines) if re.search(r"\baddress\b", ln, re.I)), None)
	if start is None:
		return "", ""
	parts = []
	for ln in lines[start:start + 8]:
		ln = re.sub(r"^.*?\baddress\b\s*[:\-]?", "", ln, count=1, flags=re.I).strip() if not parts else ln
		if ln:
			parts.append(ln)
		pin = re.search(r"\b(\d{6})\b", ln)
		if pin:
			break
	text = re.sub(r",(\s*,)+", ",", ", ".join(parts))
	pin = re.search(r"\b(\d{6})\b", text)
	return text, pin.group(1) if pin else ""


def _city(address: str, pin: str = "") -> str:
	"""The part before "State - PIN" in "..., City, State - 585101"; empty when the address does not end that way."""
	parts = [x.strip() for x in (address or "").split(",") if x.strip()]
	if len(parts) < 3 or not re.search(r"\b\d{6}\b", parts[-1]):
		return ""
	city = parts[-2]
	return city if re.fullmatch(r"[A-Za-z][A-Za-z .'-]{1,40}", city) else ""


def _parse_aadhaar(lines: list[str], flat: str) -> dict | None:
	m = re.search(r"\b([2-9]\d{3})\s?(\d{4})\s?(\d{4})\b", flat)
	has_word = re.search(r"aadhaar|uidai|unique identification|government of india", flat, re.I)
	if not m:
		return None
	number = "".join(m.groups())
	valid = verhoeff_ok(number)
	if not valid and not has_word:
		return None
	dob_i = next((i for i, ln in enumerate(lines) if re.search(r"\b(dob|date of birth|year of birth|yob)\b|\d{2}/\d{2}/\d{4}", ln, re.I)), None)
	name, dob = "", None
	if dob_i is not None:
		dob = _date(lines[dob_i])
		if not dob:
			y = re.search(r"\b(19|20)\d{2}\b", lines[dob_i])
			dob = f"{y.group(0)}-01-01" if y else None
		for ln in reversed(lines[:dob_i]):
			if _is_name(ln) and not re.search(r"government|india|aadhaar|male|female", ln, re.I):
				name = _name(ln)
				break
	gender = "Female" if re.search(r"\bfemale\b", flat, re.I) else "Male" if re.search(r"\bmale\b", flat, re.I) else None
	address, pin = _address(lines)
	out = {"id_type": "Aadhaar", "id_number": number, "full_name": name, "date_of_birth": dob,
	       "gender": gender, "address": address, "number_ok": valid, "source": "ocr"}
	if pin:
		out["pincode"] = pin
	return out


def _parse_pan(lines: list[str], flat: str) -> dict | None:
	m = re.search(r"\b([A-Z]{5}\d{4}[A-Z])\b", flat.upper())
	if not m:
		return None
	number = m.group(1)
	name = _after_label(lines, re.compile(r"^\s*name\b", re.I), re.compile(r"father", re.I))
	if not name:
		i = next((i for i, ln in enumerate(lines) if "INCOME TAX" in ln.upper()), -1)
		name = next((ln for ln in lines[i + 1:] if _is_name(ln) and not re.search(r"govt|india|permanent|account|number|card", ln, re.I)), "")
	return {"id_type": "PAN", "id_number": number, "full_name": _name(name or ""),
	        "date_of_birth": _date(flat), "number_ok": number[3] in "PCHFATBLJG", "source": "ocr"}


def _parse_dl(lines: list[str], flat: str) -> dict | None:
	m = re.search(r"\b([A-Z]{2})[\s\-]?(\d{2})[\s\-]?((?:19|20)\d{2})[\s\-]?(\d{7})\b", flat.upper())
	words = re.search(r"driving\s*licen[cs]e|licen[cs]ing\s*authority|val[i1]?d\s*thro\w*|\bd\.?l\.?\s*no\b", flat, re.I)
	if not m and not words:
		return None
	number = f"{m.group(1)}{m.group(2)}{m.group(3)}{m.group(4)}" if m else ""
	name = _after_label(lines, re.compile(r"^\s*name\b", re.I), re.compile(r"father|s/o|w/o|d/o|guardian|relation", re.I))
	address, _pin = _address(lines)
	if not address:
		# a photo too blurry for the "Address" label can still have the address lines: take the lines
		# that end at the 6-digit pincode
		pin_i = next((i for i, ln in enumerate(lines) if re.search(r"\b\d{6}\b", ln)), None)
		if pin_i is not None:
			address = ", ".join(lines[max(0, pin_i - 2):pin_i + 1])
	dob_line = next((ln for ln in lines if re.search(r"\b(dob|d\.?o\.?b|birth)\b", ln, re.I)), flat)
	return {"id_type": "Driving License", "id_number": number, "full_name": _name(name or ""),
	        "date_of_birth": _date(dob_line), "address": address,
	        "number_ok": bool(m) and m.group(1) in STATE_CODES, "source": "ocr"}


def _parse_voter(lines: list[str], flat: str) -> dict | None:
	m = re.search(r"\b([A-Z]{3}\d{7})\b", flat.upper())
	if not m or not re.search(r"election|elector|epic|voter", flat, re.I):
		return None
	name = _after_label(lines, re.compile(r"elector'?s?\s*name\b|^\s*name\b", re.I), re.compile(r"father|husband|mother|relation", re.I))
	address, _pin = _address(lines)
	return {"id_type": "Voter ID", "id_number": m.group(1), "full_name": _name(name or ""),
	        "date_of_birth": _date(flat), "address": address, "number_ok": True, "source": "ocr"}


_TO_DIGIT = str.maketrans("OQDISBZ", "0001582")
_TO_LETTER = str.maketrans("0158", "OISB")


def _parse_mrz_from_lines(lines: list[str]) -> dict | None:
	"""A passport's two lines (44 characters each). Line 2 carries the check digits, so it is trusted after
	fixing look-alike characters (O and 0, S and 5). Line 1 has no check digits and often loses "<" in a
	blurry photo, so it is rebuilt from the country code found on line 2."""
	from kamra.id_scan import parse_mrz

	cand = [re.sub(r"[^A-Z0-9<]", "", ln.upper().replace("«", "<")) for ln in lines]
	cand = [c for c in cand if len(c) >= 26 and c.count("<") >= 2]
	for i in range(1, len(cand)):
		l2, l1 = cand[i], cand[i - 1]
		if not (42 <= len(l2) <= 46):
			continue
		l2 = l2[:44].ljust(44, "<")
		nat = l2[10:13].translate(_TO_LETTER)
		num = lambda t: t.translate(_TO_DIGIT)  # noqa: E731
		l2 = l2[:9] + num(l2[9]) + nat + num(l2[13:20]) + l2[20] + num(l2[21:28]) + l2[28:42] + num(l2[42:44])
		start = l1.find(nat, 1, 8)
		rest = l1[start + 3:] if start > 0 else l1[5:]
		if "<<" not in rest.rstrip("<"):
			rest = rest.rstrip("<").replace("<", "<<", 1)
		first = ("P<" + nat + rest)[:44].ljust(44, "<")
		try:
			out = parse_mrz(f"{first}\n{l2}")
		except Exception:
			continue
		if out:
			return out
	return None


def _warnings(out: dict) -> list[str]:
	"""Things OCR often gets wrong: the desk should look at these fields."""
	w = []
	if out.get("source") != "ocr":
		return w
	name = out.get("full_name") or ""
	if not name:
		w.append("full_name")
	elif " " not in name and len(name) >= 9:
		w.append("full_name")  # words ran together in a blurry photo
	if out.get("address") and re.search(r"\S{25,}", out["address"]):
		w.append("address")
	if not out.get("number_ok", True):
		w.append("id_number")
	return w


# --- entry ------------------------------------------------------------------------------------------

def read_image(property: str, data: str) -> dict:
	from kamra.id_scan import read as read_code

	img = _image(data)
	# 1. a code on the card: Kamra's own readers check it
	qr = _qr_text(img)
	if qr:
		try:
			out = read_code(property, qr)
			out["number_ok"] = True
			return out
		except Exception:
			pass  # not a code we know; fall through to the printed text
	# 2. the printed text
	lines = _ocr_lines(img)
	if not lines:
		frappe.throw(_("No text found on this picture. Hold the card flat and steady, then try again."))
	mrz = _parse_mrz_from_lines(lines)
	if mrz:
		out = mrz
		out["number_ok"] = True
	else:
		flat = "\n".join(lines)
		out = None
		for parser in (_parse_aadhaar, _parse_pan, _parse_dl, _parse_voter):
			out = parser(lines, flat)
			if out:
				break
		if not out:
			frappe.throw(_("This does not look like an Aadhaar, PAN, driving licence, voter ID or passport. "
			               "Show the front of the card, or type the details in."))
	code = out.pop("nationality_code", None)
	if code and not out.get("nationality"):
		from kamra import localization as loc

		pack = loc.pack_for(property)
		out["nationality"] = loc.default_nationality(pack) if code == loc.home_country_iso3(pack) else code
	out.setdefault("nationality", None)
	if not out.get("city") and out.get("address"):
		out["city"] = _city(out["address"])
	out["age"] = _age(out.get("date_of_birth"))
	out.setdefault("full_name", "")
	out["warnings"] = _warnings(out)
	return out


@frappe.whitelist(methods=["POST"])
@require_perm("Guest", "handle_guests")
def read_id_image(property: str, image: str) -> dict:
	"""Read one photo of an ID card into guest fields. Read only; the photo is not kept."""
	return read_image(property, image)
