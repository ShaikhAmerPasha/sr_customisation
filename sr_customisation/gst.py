"""GSTIN check, company lookup and company creation for the booking screen.

Order: offline format + checksum, then a Corporate Account with that GSTIN,
then the gstinapi.in lookup (key in site_config `gstinapi_key`). A lookup
failure never blocks a booking: the screen falls back to typing the details.
"""

import re

import frappe
import requests
from frappe import _
from frappe.utils import cint, flt

API_URL = "https://www.gstinapi.in/v1/gstin/{}"
TEST_GSTIN = "00AAAAA0000A1ZT"  # the provider's sandbox record, never billed
_FORMAT = re.compile(r"^\d{2}[A-Z]{5}\d{4}[A-Z][A-Z0-9]Z[A-Z0-9]$")
_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"

STATES = {
	"01": "Jammu and Kashmir", "02": "Himachal Pradesh", "03": "Punjab", "04": "Chandigarh",
	"05": "Uttarakhand", "06": "Haryana", "07": "Delhi", "08": "Rajasthan", "09": "Uttar Pradesh",
	"10": "Bihar", "11": "Sikkim", "12": "Arunachal Pradesh", "13": "Nagaland", "14": "Manipur",
	"15": "Mizoram", "16": "Tripura", "17": "Meghalaya", "18": "Assam", "19": "West Bengal",
	"20": "Jharkhand", "21": "Odisha", "22": "Chhattisgarh", "23": "Madhya Pradesh", "24": "Gujarat",
	"26": "Dadra and Nagar Haveli and Daman and Diu", "27": "Maharashtra", "28": "Andhra Pradesh (old)",
	"29": "Karnataka", "30": "Goa", "31": "Lakshadweep", "32": "Kerala", "33": "Tamil Nadu",
	"34": "Puducherry", "35": "Andaman and Nicobar Islands", "36": "Telangana", "37": "Andhra Pradesh",
	"38": "Ladakh", "97": "Other Territory", "99": "Centre Jurisdiction",
}


def _cache():
	"""Frappe v15 first offered `frappe.cache()`, later `frappe.cache`; v16 has only the object."""
	c = frappe.cache
	return c if hasattr(c, "get_value") else c()


def checksum_char(first14: str) -> str:
	"""Mod-36 check character of the first 14 characters."""
	total = 0
	for i, ch in enumerate(first14):
		v = _CHARS.index(ch) * (1 if i % 2 == 0 else 2)
		total += v // 36 + v % 36
	return _CHARS[(36 - total % 36) % 36]


def check(gstin: str) -> str | None:
	"""None when the number is sound, else the reason it is not."""
	g = (gstin or "").strip().upper()
	if g == TEST_GSTIN:
		return None
	if len(g) != 15 or not _FORMAT.match(g):
		return _("GST number format is not valid.")
	if g[:2] not in STATES:
		return _("{0} is not a GST state code.").format(g[:2])
	if checksum_char(g[:14]) != g[14]:
		return _("GST number check character does not match.")
	return None


def _local(gstin: str):
	return frappe.db.get_value("Corporate Account", {"gstin": gstin}, "name")


def _company_payload(name: str) -> dict:
	d = frappe.db.get_value(
		"Corporate Account", name,
		["name", "company_name", "gstin", "contact_name", "contact_phone", "contact_email", "credit_allowed",
		 "address_line", "city", "state", "pincode", "gst_status", "gst_registered_on", "disabled"], as_dict=True)
	return d


@frappe.whitelist()
def lookup(gstin: str):
	"""Returns {ok, error?, source, company?, details?}. Never raises for a failed lookup."""
	frappe.only_for(("Front Desk", "Hotel Admin", "Kamra Agent", "System Manager"))
	g = (gstin or "").strip().upper()
	problem = check(g)
	local = _local(g) if len(g) == 15 else None
	if local:  # an existing company is used even if its stored number fails the checksum
		return {"ok": True, "source": "local", "company": local, "details": _company_payload(local)}
	if problem:
		return {"ok": False, "error": problem}
	cache_key = f"sr_gst_lookup:{g}"
	hit = _cache().get_value(cache_key)
	if hit:
		return hit
	key = frappe.conf.get("gstinapi_key")
	if not key:
		return {"ok": False, "error": _("GST lookup is not set up. Type the company details."), "manual": 1}
	try:
		r = requests.get(API_URL.format(g), headers={"x-api-key": key}, timeout=12)
		body = r.json()
	except Exception:
		return {"ok": False, "error": _("GST lookup is not reachable now. Type the company details."), "manual": 1}
	if r.status_code != 200 or not body.get("success"):
		msg = (body or {}).get("error") or (body or {}).get("message") or ""
		if (body or {}).get("code") == "email_unverified_credits_held":
			msg = _("GST lookup is on hold: the gstinapi.in account email is not confirmed yet. Type the company details.")
		elif r.status_code in (402, 403) or "credit" in str(msg).lower():
			msg = _("GST lookup has no credits left. Type the company details.")
		elif r.status_code == 404:
			msg = _("This GST number was not found.")
		else:
			msg = _("GST lookup failed. Type the company details.")
		return {"ok": False, "error": msg, "manual": 1}
	d = body.get("data") or {}
	code = (d.get("state_code") or g[:2])
	out = {"ok": True, "source": "api", "details": {
		"company_name": d.get("legal_name") or d.get("trade_name") or "",
		"trade_name": d.get("trade_name") or "",
		"gstin": g,
		"address_line": d.get("address") or "",
		"city": d.get("city") or "",
		"state": STATES.get(code, ""),
		"pincode": d.get("pincode") or "",
		"gst_status": d.get("status") or "",
		"gst_registered_on": d.get("registration_date") or "",
		"credit_allowed": 1 if (d.get("status") or "").lower() == "active" else 0,
	}}
	_cache().set_value(cache_key, out, expires_in_sec=24 * 3600)
	return out


def create_company(spec) -> str:
	"""Create the Corporate Account from the booking screen's panel. An existing GSTIN is reused."""
	if isinstance(spec, str):
		spec = frappe.parse_json(spec)
	if not set(frappe.get_roles()) & {"Front Desk", "Hotel Admin", "Kamra Agent", "System Manager"}:
		frappe.throw(_("Not permitted to create a company."), frappe.PermissionError)
	g = (spec.get("gstin") or "").strip().upper()
	if g:
		existing = _local(g)
		if existing:
			return existing
		problem = check(g)
		if problem:
			frappe.throw(problem)
	name = (spec.get("company_name") or "").strip()
	if not name:
		frappe.throw(_("Company name is required to create the company."))
	if frappe.db.exists("Corporate Account", name):
		frappe.throw(_("A company named {0} already exists. Pick it in Company, or change the name.").format(name))
	status = spec.get("gst_status") or ""
	doc = frappe.get_doc({
		"doctype": "Corporate Account", "company_name": name, "gstin": g or None,
		"contact_name": spec.get("contact_name"), "contact_phone": spec.get("contact_phone"),
		"contact_email": spec.get("contact_email"),
		"credit_allowed": 0 if status.lower() == "cancelled" else cint(spec.get("credit_allowed", 1)),
		"address_line": spec.get("address_line"), "city": spec.get("city"), "state": spec.get("state"),
		"pincode": spec.get("pincode"), "pan_number": g[2:12] if len(g) >= 12 else None,
		"gst_status": status or None, "gst_registered_on": spec.get("gst_registered_on") or None,
	}).insert(ignore_permissions=True)
	return doc.name


def corporate_validate(doc, method=None):
	"""PAN is characters 3-12 of the GSTIN, so it is always derived, never typed."""
	g = (doc.get("gstin") or "").strip().upper()
	doc.gstin = g or None
	doc.pan_number = g[2:12] if len(g) >= 12 else None


@frappe.whitelist()
def company_info(company: str):
	"""Details of one company, for filling the booking screen when it is picked from the list."""
	frappe.only_for(("Front Desk", "Hotel Admin", "Kamra Agent", "System Manager"))
	return _company_payload(company) if frappe.db.exists("Corporate Account", company) else None
