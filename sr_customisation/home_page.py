"""Where a user lands after login.

Kamra sets one site-wide home page, so store, kitchen and restaurant staff (ERPNext roles only) landed on an empty
Kamra dashboard with a "Not permitted" banner. Anyone with a Kamra role keeps Kamra. Everyone else goes to ERPNext:
the Stock workspace if they work in stock, else the desk.
"""

import frappe

KAMRA_ROLES = {"Front Desk", "Night Auditor", "Kamra Agent", "Hotel Admin", "Finance", "Revenue Manager",
               "Housekeeping", "Housekeeping Supervisor", "F&B Manager", "Kamra Service Account"}


def land(roles):
	"""None keeps the site default (Kamra)."""
	roles = set(roles)
	if roles & KAMRA_ROLES or "System Manager" in roles:
		return None
	return "desk/stock" if "Stock User" in roles else "desk"


def user_home_page(user):
	if not user or user in ("Guest", "Administrator"):
		return None
	return land(frappe.get_roles(user))
