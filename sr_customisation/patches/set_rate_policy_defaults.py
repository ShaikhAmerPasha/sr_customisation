import frappe


def execute():
	"""First install: 10% front desk limit and two approvers, only where nothing is set yet."""
	for name in frappe.get_all("Property", pluck="name"):
		if not frappe.db.get_value("Property", name, "rate_approvers"):
			frappe.db.set_value("Property", name, {
				"fd_max_discount_percent": 10,
				"rate_approvers": "MD Sir\nGM Sir",
			}, update_modified=False)
