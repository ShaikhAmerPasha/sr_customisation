"""Where the menu sits: down the side (Kamra's own) or across the top. One choice for the whole site.

Stored as a global default, so it needs no DocType and no change in Kamra. Everyone can read it
(the screens ask for it on load); only the hotel's admins can change it.
"""

import frappe
from frappe import _

KEY = "sr_nav_layout"
LAYOUTS = ("vertical", "horizontal")
CAN_CHANGE = ("Hotel Admin", "System Manager", "Administrator")


@frappe.whitelist()
def get() -> dict:
	"""The layout every screen on this site uses."""
	layout = frappe.db.get_default(KEY)
	return {
		"layout": layout if layout in LAYOUTS else "vertical",
		"can_change": int(bool(set(frappe.get_roles()) & set(CAN_CHANGE))),
	}


@frappe.whitelist(methods=["POST"])
def set_layout(layout: str) -> dict:
	"""Change the layout for the whole site."""
	if not set(frappe.get_roles()) & set(CAN_CHANGE):
		frappe.throw(_("Only a Hotel Admin can change the menu layout."), frappe.PermissionError)
	if layout not in LAYOUTS:
		frappe.throw(_("The menu layout is either vertical or horizontal."))
	frappe.db.set_default(KEY, layout)
	return get()
