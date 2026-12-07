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


def after_migrate():
	ensure_rate_policy_defaults()
	ensure_no_security_deposit()
	ensure_dummy_rooms()
	ensure_restaurant_tables()
