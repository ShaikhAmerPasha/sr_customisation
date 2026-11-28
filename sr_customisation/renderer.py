"""Serve the SR build of Kamra's screens at /kamra/*.

Kamra's own page does the same job with its own build. This renderer takes
over only while the SR build exists and was built against the installed
Kamra version. In any other case it steps aside and Kamra's own screens are
served, so a missing or stale build can never break the site.
"""

import json
import os

import frappe
from frappe.website.page_renderers.base_renderer import BaseRenderer


def _bundle_dir() -> str:
	return frappe.get_app_path("sr_customisation", "public", "frontend")


def bundle_ok() -> bool:
	base = _bundle_dir()
	index, stamp = os.path.join(base, "index.html"), os.path.join(base, "built_against.json")
	if not (os.path.exists(index) and os.path.exists(stamp)):
		return False
	try:
		import kamra

		with open(stamp, encoding="utf-8") as f:
			return json.load(f).get("kamra_version") == kamra.__version__
	except Exception:
		return False


class SRKamraRenderer(BaseRenderer):
	def can_render(self) -> bool:
		return (self.path == "kamra" or self.path.startswith("kamra/")) and bundle_ok()

	def render(self):
		from kamra.www.kamra import _with_meta

		with open(os.path.join(_bundle_dir(), "index.html"), encoding="utf-8") as f:
			html = f.read()
		csrf = frappe.sessions.get_csrf_token()
		site = json.dumps(frappe.local.site).replace("<", "\\u003c")
		boot = f'<script>window.csrf_token = "{csrf}"; window.kamra_site = {site};</script>'
		html = html.replace("</head>", boot + "</head>", 1)
		html = _with_meta(html, frappe.request.path if frappe.request else "/")
		return self.build_response(html)
