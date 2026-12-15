import frappe


def ensure_rate_policy_defaults():
	"""10% front desk limit and two approvers, only for a property where no approver is set yet.

	Other apps' migrate steps re-save Property and blank these fields, so this runs after every migrate."""
	if not frappe.db.has_column("Property", "rate_approvers"):
		return
	for name in frappe.get_all("Property", pluck="name"):
		if not frappe.db.get_value("Property", name, "rate_approvers"):
			frappe.db.set_value("Property", name, {
				"fd_max_discount_percent": 10,
				"rate_approvers": "MD Sir\nGM Sir",
			}, update_modified=False)


def ensure_no_security_deposit():
	"""SR Continental takes an advance only, never a security deposit.

	A security deposit amount of 0 keeps Kamra from asking for one at check-in or blocking check-out. New
	properties also default to 0 (Kamra's own default is 5000)."""
	if not frappe.db.has_column("Property", "security_deposit_amount"):
		return
	if not frappe.db.exists("Property Setter", "Property-security_deposit_amount-default"):
		frappe.make_property_setter({
			"doctype": "Property", "fieldname": "security_deposit_amount",
			"property": "default", "value": "0", "property_type": "Text",
		}, ignore_validate=True)
	frappe.db.sql("update `tabProperty` set security_deposit_amount = 0 where security_deposit_amount != 0")


DUMMY_ROOMS = ("601", "602", "603", "604", "605")


def ensure_dummy_rooms(numbers=DUMMY_ROOMS):
	"""The five not-real rooms (601-605) a no-show is billed to, for every property that lacks them.

	They take the Deluxe room type (code DLX) or, failing that, the property's first room type. A room that
	already exists is left as it is. They are flagged sr_dummy, so room counts leave them out."""
	if not frappe.get_meta("Room").has_field("sr_dummy"):
		return
	for prop in frappe.get_all("Property", pluck="name"):
		types = frappe.get_all("Room Type", filters={"property": prop}, pluck="name", order_by="creation")
		if not types:
			continue
		rtype = next((t for t in types if t.endswith("-DLX")), types[0])
		for n in numbers:
			if frappe.db.exists("Room", {"property": prop, "room_number": n}):
				continue
			frappe.get_doc({"doctype": "Room", "property": prop, "room_number": n, "room_type": rtype,
			                "floor": n[0], "sr_dummy": 1}).insert(ignore_permissions=True)


def ensure_restaurant_tables():
	"""T1-T30 on the Main Restaurant outlet, only where it has no tables yet or still has Kamra's T1-T3.

	A layout the hotel entered itself is never replaced. The R tiles come from the rooms, so none are stored."""
	for name in frappe.get_all("POS Outlet", filters={"outlet_name": "Main Restaurant"}, pluck="name"):
		cur = (frappe.db.get_value("POS Outlet", name, "tables") or "").split()
		if cur in ([], ["T1", "T2", "T3"]):
			frappe.db.set_value("POS Outlet", name, "tables", "\n".join(f"T{i}" for i in range(1, 31)), update_modified=False)


# Accounts the Kamra night-audit journal entry needs, per ERPNext company: (name, parent, root type, account type).
# "{a}" is the company abbreviation. The payment account is a placeholder until the accountant names the real
# cash and bank accounts (the old Cash and Bank accounts are disabled in SR's books).
BOOK_ACCOUNTS = {
	"room": ("Room Revenue", "Direct Income - {a}", "Income", "Income Account"),
	"fb": ("F&B Revenue", "Direct Income - {a}", "Income", "Income Account"),
	"other": ("Other Revenue", "Direct Income - {a}", "Income", "Income Account"),
	"guest": ("Guest Ledger", "Current Assets - {a}", "Asset", None),
	"city": ("City Ledger", "Current Assets - {a}", "Asset", None),
	"cash": ("Front Desk Cash", "Cash In Hand - {a}", "Asset", "Cash"),
	"deposit": ("Guest Deposits", "Current Liabilities - {a}", "Liability", None),
	"package": ("Package Liability", "Current Liabilities - {a}", "Liability", None),
}
ROOM_CODES = "1000 1010 1200 1210 1300 1320 1330 9000 9100".split()
FB_CODES = "1100 2000 2100".split()
OTHER_CODES = "1220 3000 3100 3200 8000 8100".split()
PAY_CODES = "9001 9002 9003 9004".split()


def ensure_erpnext_books():
	"""For each property whose name is an ERPNext company: make the accounts Kamra's night-audit journal needs and
	fill an empty account map, company and cost center. Posting stays OFF: switch it on in Settings, Finance,
	ERPNext books, once the accountant has checked the map. An account map that is not empty is never touched."""
	if "erpnext" not in frappe.get_installed_apps() or not frappe.db.has_table("Property Setting"):
		return
	for prop in frappe.get_all("Property", pluck="name"):
		abbr = frappe.db.get_value("Company", prop, "abbr")
		if not abbr or frappe.db.get_value("Property Setting", {"property": prop, "setting_key": "erpnext_account_map"}, "value"):
			continue
		made = {}
		for key, (name, parent, root, kind) in BOOK_ACCOUNTS.items():
			full, parent = f"{name} - {abbr}", parent.format(a=abbr)
			if not frappe.db.exists("Account", full):
				if not frappe.db.exists("Account", parent):
					break  # a chart this code does not know: leave the books alone
				frappe.get_doc({"doctype": "Account", "account_name": name, "company": prop, "parent_account": parent,
				                "root_type": root, "account_type": kind, "is_group": 0}).insert(ignore_permissions=True)
			made[key] = full
		else:
			rows = [f"Guest = {made['guest']}", f"Deposit = {made['deposit']}", f"AR = {made['city']}",
			        f"Package = {made['package']}", f"CGST = CGST - {abbr}", f"SGST = SGST - {abbr}",
			        f"1310 = Other Chargers - {abbr}", f"9200 = Rounded Off - {abbr}"]
			rows +=[f"{c} = {made['room']}" for c in ROOM_CODES] + [f"{c} = {made['fb']}" for c in FB_CODES]
			rows += [f"{c} = {made['other']}" for c in OTHER_CODES] + [f"{c} = {made['cash']}" for c in PAY_CODES]
			cc = f"Main - {abbr}"
			for key, value in {"erpnext_company": prop, "erpnext_cost_center": cc if frappe.db.exists("Cost Center", cc) else "",
			                   "erpnext_account_map": "\n".join(rows)}.items():
				name = frappe.db.get_value("Property Setting", {"property": prop, "setting_key": key})
				if name:
					frappe.db.set_value("Property Setting", name, "value", value)
				else:
					frappe.get_doc({"doctype": "Property Setting", "property": prop, "setting_key": key,
					                "value": value}).insert(ignore_permissions=True)
			frappe.clear_cache()


def ensure_hk_consumption():
	"""Housekeeping consumption is an ERPNext Material Issue from the HouseKeeping warehouse, not a Kamra event.

	The old "Room cleaning stock entry" script drew a hard-coded warehouse and posted a stock entry on room status,
	which gave no real per-room numbers. Turn it off, drop the Room Cleaning Entry and Room Number shortcuts from the
	HouseKeeping workspace (the records stay), and give that workspace one "HK Consumption" shortcut instead."""
	import json

	script = "Room cleaning stock entry"
	if frappe.db.exists("Server Script", script) and not frappe.db.get_value("Server Script", script, "disabled"):
		frappe.db.set_value("Server Script", script, "disabled", 1)
	if not frappe.db.exists("Workspace", "HouseKeeping"):
		return
	label = "HK Consumption (Material Issue)"
	w = frappe.get_doc("Workspace", "HouseKeeping")
	if any(s.label == label for s in w.shortcuts):
		return
	drop = {"Room Cleaning Entry", "Room Number"}
	w.shortcuts = [s for s in w.shortcuts if s.label not in drop]
	w.append("shortcuts", {"label": label, "type": "URL", "color": "Green",
	                       "url": "/desk/stock-entry/new?stock_entry_type=Material%20Issue&company=SR%20Continental"})
	blocks = [b for b in json.loads(w.content or "[]")
	          if not (b["type"] == "shortcut" and b["data"]["shortcut_name"] in drop)]
	blocks.insert(1, {"id": "hkconsum01", "type": "shortcut", "data": {"shortcut_name": label, "col": 3}})
	w.content = json.dumps(blocks)
	w.save(ignore_permissions=True)


def ensure_stay_times():
	"""Check-in 14:00 and check-out 12:00, set once per property.

	Kamra's own default check-out is 11:00. The booking screen, late check-out fees and the automatic check-out
	read these two Property fields. A time the hotel changes later is kept: the marker stops this running again."""
	if not frappe.db.has_column("Property", "checkout_time"):
		return
	for name in frappe.get_all("Property", pluck="name"):
		marker = f"sr_stay_times_{name}"
		if frappe.db.get_default(marker):
			continue
		frappe.db.set_value("Property", name, {"checkin_time": "14:00:00", "checkout_time": "12:00:00"}, update_modified=False)
		frappe.db.set_default(marker, "1")


def ensure_ap_meal_plan():
	"""Kamra seeds EP, CP and MAP. A complimentary stay with all three meals needs AP (American Plan) too.

	Priced at 0 like the other plans here; a plan the property already has is left as it is."""
	for prop in frappe.get_all("Property", pluck="name"):
		if frappe.db.exists("Meal Plan", {"property": prop, "code": "AP"}):
			continue
		frappe.get_doc({"doctype": "Meal Plan", "property": prop, "code": "AP", "label": "American Plan",
		                "price_per_adult": 0, "price_per_child": 0}).insert(ignore_permissions=True)


WAIVE_ROLES = ("General Manager", "Managing Director")


def ensure_waive_roles():
	"""The two roles that may waive a complimentary guest's restaurant bill (see pos_waive.py).

	Only the roles are made here. The GM and the MD get their own logins later: give each login its role and
	the Hotel Admin role (full access)."""
	for role in WAIVE_ROLES:
		if not frappe.db.exists("Role", role):
			frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": 1}).insert(ignore_permissions=True)
	# Kamra's "General Manager" Role Profile only has Hotel Admin + Finance; add the waive role so a login made from
	# it can waive. The MD gets a profile of the same shape. Added once: a role the hotel later removes stays removed.
	for profile, extra in (("General Manager", ("Hotel Admin", "Finance")), ("Managing Director", ("Hotel Admin", "Finance"))):
		marker = f"sr_waive_profile_{profile}"
		if frappe.db.get_default(marker):
			continue
		roles = [profile, *extra]
		if frappe.db.exists("Role Profile", profile):
			doc = frappe.get_doc("Role Profile", profile)
			have = {r.role for r in doc.roles}
			for r in roles:
				if r not in have:
					doc.append("roles", {"role": r})
		else:
			doc = frappe.get_doc({"doctype": "Role Profile", "role_profile": profile, "roles": [{"role": r} for r in roles]})
		doc.save(ignore_permissions=True)
		frappe.db.set_default(marker, "1")


def after_migrate():
	ensure_waive_roles()
	ensure_ap_meal_plan()
	ensure_stay_times()
	ensure_rate_policy_defaults()
	ensure_no_security_deposit()
	ensure_dummy_rooms()
	ensure_restaurant_tables()
	ensure_erpnext_books()
	ensure_hk_consumption()
