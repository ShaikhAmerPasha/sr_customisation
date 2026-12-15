import frappe
from frappe.model.document import Document


class SRMealTick(Document):
	"""One row per stay, date and meal: who of the stay's guests ate the meal their room plan includes.

	A row is never deleted. Un-ticking sets `came` to 0 and keeps who changed it and when, so a wrong tick is
	corrected without losing the record of it."""

	def validate(self):
		clash = frappe.db.exists("SR Meal Tick", {"reservation": self.reservation, "business_date": self.business_date,
		                                         "meal": self.meal, "name": ["!=", self.name]})
		if clash:
			frappe.throw(frappe._("This stay is already on the {0} list for {1}.").format(self.meal, self.business_date))
