"""Does the installed Kamra still offer what sr_customisation relies on?

Run after upgrading Kamra:
    bench --site <site> execute sr_customisation.compat.check
"""

import inspect

import frappe


def _params(fn):
	return set(inspect.signature(getattr(fn, "__wrapped__", fn)).parameters)


def check():
	problems = []

	def need(ok, msg):
		if not ok:
			problems.append(msg)

	import kamra
	import kamra.api as api
	import kamra.pricing as pricing
	from kamra import folio

	for name, args in {
		"get_quote": {"property", "room_type", "check_in_date", "check_out_date", "meal_plan", "voucher_code"},
		"create_booking": {"property", "room_type", "check_in_date", "check_out_date", "guest_name", "company"},
		"create_group_booking": {"property", "group_name", "check_in_date", "check_out_date", "rooms", "guest_name", "group_type", "master_index", "master_pays"},
		"create_group_with_rooming_list": {"property", "group_name", "check_in_date", "check_out_date", "blocks", "guests", "master_pays", "quotation_only"},
		"save_group_blocks": {"group_booking", "blocks", "cutoff_date", "status", "attrition_pct", "deposit_due"},
		"group_price_preview": {"property", "check_in_date", "check_out_date", "blocks"},
		"walk_in": {"property", "room_type", "room", "check_out_date", "guest_name"},
	}.items():
		fn = getattr(api, name, None)
		need(fn, f"kamra.api.{name} is gone")
		if fn:
			need(args <= _params(fn) or any(p.kind == p.VAR_KEYWORD for p in inspect.signature(fn).parameters.values()),
			     f"kamra.api.{name} lost parameters: {sorted(args - _params(fn))}")
	need(callable(getattr(api, "_can_set_rate", None)), "kamra.api._can_set_rate is gone (rates.py wraps it for group rates)")
	need("agreed_rate" in _params(pricing.quote), "kamra.pricing.quote lost its agreed_rate parameter")
	need(callable(getattr(api, "cancellation_outlook", None)), "kamra.api.cancellation_outlook is gone")
	# runtime_patches.py wraps these two in place
	need(callable(getattr(api, "_move_price", None)) and "rate_mode" in _params(api._move_price),
	     "kamra.api._move_price changed (runtime_patches.py keeps the agreed rate on a same-type room move)")
	need(callable(getattr(api, "movable_rooms", None)) and "reservation" in _params(api.movable_rooms),
	     "kamra.api.movable_rooms changed (room_ready.py marks dirty rooms in its list)")
	need("housekeeping_status" in {f.fieldname for f in frappe.get_meta("Room").fields}, "Room lost housekeeping_status (room_ready.py)")
	from kamra import localization as _loc
	need(callable(getattr(_loc, "store_id_number", None)), "kamra.localization.store_id_number is gone (runtime_patches.py checks typed ID numbers)")
	for name in ("room_net_rate", "room_displayed_rate", "quote", "room_gst_rate"):
		need(callable(getattr(pricing, name, None)), f"kamra.pricing.{name} is gone")
	need(callable(getattr(folio, "_fnb_gst", None)), "kamra.folio._fnb_gst is gone")

	from kamra import crs
	need(callable(getattr(crs, "assert_property_access", None)), "kamra.crs.assert_property_access is gone (hk_report.py uses it)")
	from kamra.www import kamra as page

	need(callable(getattr(page, "_with_meta", None)), "kamra.www.kamra._with_meta is gone (renderer.py uses it)")

	for dt, fields in {
		"Corporate Account": {"company_name", "gstin", "credit_allowed", "contact_name", "contact_phone", "contact_email"},
		"Meal Plan": {"price_per_adult", "price_per_child"},
		"Property": {"rates_include_tax"},
		"Reservation": {"agreed_rate", "night_rates", "meal_plan", "company"},
	}.items():
		have = {f.fieldname for f in frappe.get_meta(dt).fields}
		need(fields <= have, f"{dt} lost fields: {sorted(fields - have)}")

	from kamra import erpnext_bridge

	need(callable(getattr(erpnext_bridge, "journal_lines", None)), "kamra.erpnext_bridge.journal_lines is gone")
	need(callable(getattr(erpnext_bridge, "account_map", None)), "kamra.erpnext_bridge.account_map is gone")

	from sr_customisation.home_page import KAMRA_ROLES

	have = set(frappe.get_all("Role", pluck="name"))
	need(KAMRA_ROLES <= have, f"home_page.KAMRA_ROLES names roles that are gone: {sorted(KAMRA_ROLES - have)}")

	stamp = frappe.get_app_path("sr_customisation", "public", "frontend", "built_against.json")
	import json, os

	if os.path.exists(stamp):
		built = json.load(open(stamp)).get("kamra_version")
		need(built == kamra.__version__,
		     f"SR screens were built against Kamra {built} but {kamra.__version__} is installed - "
		     "Kamra's own screens are being served. Run: bash scripts/build_frontend.sh")
	else:
		problems.append("SR screens are not built - Kamra's own screens are being served.")

	print("Kamra", kamra.__version__)
	if problems:
		print("PROBLEMS:")
		for p in problems:
			print("  -", p)
	else:
		print("OK: everything sr_customisation relies on is still there.")
	return not problems
