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


def after_migrate():
	ensure_rate_policy_defaults()
