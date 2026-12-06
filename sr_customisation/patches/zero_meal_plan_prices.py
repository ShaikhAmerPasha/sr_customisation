"""The hotel sells one price: a meal plan is a label (what is included), not an extra amount.

Kamra adds a meal plan's per-person price on top of the room and bills it as its own "Meal Plan" line at the
restaurant GST rate. With the price at zero Kamra posts no meal line and quotes no meal amount, so the stay is
one room line at one GST rate. Bookings already made keep the meal amounts locked on their nights.
"""

import frappe


def execute():
	frappe.db.sql("update `tabMeal Plan` set price_per_adult = 0, price_per_child = 0 where price_per_adult or price_per_child")
