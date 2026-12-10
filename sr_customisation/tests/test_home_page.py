from unittest import TestCase

from sr_customisation.home_page import land


class HomePageTest(TestCase):
	def test_kamra_roles_keep_kamra(self):
		self.assertIsNone(land(["Front Desk"]))
		self.assertIsNone(land(["Stock User", "Housekeeping"]))
		self.assertIsNone(land(["Finance", "Accounts User"]))

	def test_system_manager_keeps_default(self):
		self.assertIsNone(land(["System Manager", "Stock User"]))

	def test_stock_staff_land_on_stock(self):
		self.assertEqual(land(["Stock User", "SR Store"]), "desk/stock")

	def test_other_erpnext_users_land_on_desk(self):
		self.assertEqual(land(["Accounts User"]), "desk")
