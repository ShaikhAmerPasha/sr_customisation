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


def after_migrate():
	ensure_rate_policy_defaults()
	ensure_no_security_deposit()
