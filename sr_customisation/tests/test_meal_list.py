import unittest

from sr_customisation.meal_list import entitled

B, L, D = "Breakfast", "Lunch", "Dinner"


class TestEntitled(unittest.TestCase):
	def day(self, code, meal, map_meals=None, arrival=False, departure=False):
		return entitled(code, map_meals, meal, arrival, departure)

	def test_room_only_gets_no_list(self):
		for m in (B, L, D):
			self.assertEqual(self.day("EP", m), (False, False))
			self.assertEqual(self.day(None, m), (False, False))

	def test_cp_is_breakfast_only(self):
		self.assertEqual(self.day("CP", B), (True, False))
		self.assertFalse(self.day("CP", L)[0])
		self.assertFalse(self.day("CP", D)[0])

	def test_map_default_lets_the_guest_pick_lunch_or_dinner(self):
		self.assertEqual(self.day("MAP", B), (True, False))
		self.assertEqual(self.day("MAP", L), (True, True))
		self.assertEqual(self.day("MAP", D), (True, True))

	def test_map_fixed_choices(self):
		self.assertEqual([self.day("MAP", m, "Breakfast + Dinner")[0] for m in (B, L, D)], [True, False, True])
		self.assertEqual([self.day("MAP", m, "Breakfast + Lunch")[0] for m in (B, L, D)], [True, True, False])
		self.assertEqual(self.day("MAP", D, "Breakfast + Dinner"), (True, False))

	def test_unknown_map_setting_falls_back_to_default(self):
		self.assertEqual(self.day("MAP", L, "nonsense"), (True, True))

	def test_ap_gets_everything(self):
		self.assertEqual([self.day("AP", m)[0] for m in (B, L, D)], [True, True, True])

	def test_arrival_day_has_no_breakfast(self):
		self.assertFalse(self.day("CP", B, arrival=True)[0])
		self.assertTrue(self.day("AP", D, arrival=True)[0])

	def test_departure_day_is_breakfast_only_and_lunch_on_ap(self):
		self.assertEqual([self.day("MAP", m, departure=True)[0] for m in (B, L, D)], [True, False, False])
		self.assertEqual([self.day("AP", m, departure=True)[0] for m in (B, L, D)], [True, True, False])

	def test_same_day_arrival_and_departure_follows_arrival(self):
		self.assertFalse(self.day("CP", B, arrival=True, departure=True)[0])
