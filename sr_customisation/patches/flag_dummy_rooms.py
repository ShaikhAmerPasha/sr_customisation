"""Rooms 601 to 605 are dummy rooms (used to bill a no-show whose room was sold again): leave them out of room counts."""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_field


def execute():
	# migrate may run this before the fixtures are imported, so make sure the field is there
	if not frappe.get_meta("Room").has_field("sr_dummy"):
		create_custom_field("Room", {
			"fieldname": "sr_dummy", "fieldtype": "Check", "label": "Not a real room (left out of room counts)",
			"insert_after": "notes", "default": "0", "module": "SR Customisation",
		})
		frappe.clear_cache(doctype="Room")
	frappe.db.sql("update `tabRoom` set sr_dummy = 1 where room_number in ('601', '602', '603', '604', '605')")
