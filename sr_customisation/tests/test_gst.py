"""GST lookup: local checks, provider failures and status, with the provider mocked (no live call is made)."""

from unittest.mock import MagicMock, patch

import frappe
from frappe.tests import IntegrationTestCase

from sr_customisation import gst

VALID = "27AAPFU0939F1ZV"  # passes the checksum; not looked up anywhere


def _resp(code, body):
	m = MagicMock()
	m.status_code = code
	m.json.return_value = body
	return m


def _ok(status="Active"):
	return _resp(200, {"success": True, "data": {"legal_name": "ACME", "status": status, "state_code": "27"}})


class TestGstLookup(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		frappe.cache.delete_value(f"sr_gst_lookup:{VALID}")
		self._conf = patch.dict(frappe.local.conf, {"gstinapi_key": "test"})
		self._conf.start()
		self._sleep = patch("sr_customisation.gst.time.sleep")
		self._sleep.start()

	def tearDown(self):
		self._conf.stop()
		self._sleep.stop()
		frappe.cache.delete_value(f"sr_gst_lookup:{VALID}")

	def test_g01_bad_checksum_makes_no_call(self):
		with patch("sr_customisation.gst.requests.get") as g:
			r = gst.lookup("27AAPFU0939F1ZA")
		self.assertFalse(r["ok"])
		g.assert_not_called()

	def test_g02_active_has_no_warning(self):
		with patch("sr_customisation.gst.requests.get", return_value=_ok()):
			r = gst.lookup(VALID)
		self.assertTrue(r["ok"])
		self.assertNotIn("warning", r)
		self.assertTrue(r["fetched_at"])

	def test_g03_cancelled_warns(self):
		with patch("sr_customisation.gst.requests.get", return_value=_ok("Cancelled")):
			r = gst.lookup(VALID)
		self.assertTrue(r["ok"] and r["warning"])
		self.assertEqual(r["details"]["credit_allowed"], 0)

	def test_g04_transient_retries_once_then_ok(self):
		with patch("sr_customisation.gst.requests.get", side_effect=[_resp(500, {}), _ok()]) as g:
			r = gst.lookup(VALID)
		self.assertTrue(r["ok"])
		self.assertEqual(g.call_count, 2)

	def test_g04_timeout_twice_is_not_verified(self):
		with patch("sr_customisation.gst.requests.get", side_effect=TimeoutError) as g:
			r = gst.lookup(VALID)
		self.assertFalse(r["ok"])
		self.assertEqual(g.call_count, 2)

	def test_g04_bad_key_is_not_retried(self):
		with patch("sr_customisation.gst.requests.get", return_value=_resp(401, {"success": False})) as g:
			r = gst.lookup(VALID)
		self.assertFalse(r["ok"])
		self.assertEqual(g.call_count, 1)

	def test_g07_second_lookup_is_marked_cached(self):
		with patch("sr_customisation.gst.requests.get", return_value=_ok()) as g:
			gst.lookup(VALID)
			r = gst.lookup(VALID)
		self.assertEqual(r.get("cached"), 1)
		self.assertEqual(g.call_count, 1)
