app_name = "sr_customisation"
app_title = "SR Customisation"
app_publisher = "ameer"
app_description = "SR Customisation which contains changes of the SR Continential"
app_email = "ameer@standardtouch.com"
app_license = "mit"

# Apps
# ------------------

# Kamra (and its own requirement, payments) must be installed first
required_apps = ["kamra"]

# Each item in the list will be shown as an app in the apps page
# add_to_apps_screen = [
# 	{
# 		"name": "sr_customisation",
# 		"logo": "/assets/sr_customisation/logo.png",
# 		"title": "SR Customisation",
# 		"route": "/sr_customisation",
# 		"has_permission": "sr_customisation.api.permission.has_app_permission",
# 	}
# ]

# The dock, the rail down the left of the desk, is a document rather than a hook. Author it in
# Manage Dock on a developer-mode site and press Export to App, and it is written to
# `sr_customisation/dock/sr_customisation/sr_customisation.json` for git to carry. An app that ships none has no
# rail: its sidebar gets a switcher in the header instead.
#
# A companion app, one that extends a host app rather than standing on its own, says so with
# `mount_on` on that same record, and its entries are appended to the host's rail. Mounting keeps
# the companion off the apps screen, so it takes precedence over any add_to_apps_screen above.

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
# app_include_css = "/assets/sr_customisation/css/sr_customisation.css"
# app_include_js = "/assets/sr_customisation/js/sr_customisation.js"

# include js, css files in header of web template
# web_include_css = "/assets/sr_customisation/css/sr_customisation.css"
# web_include_js = "/assets/sr_customisation/js/sr_customisation.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "sr_customisation/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
# page_js = {"page" : "public/js/file.js"}

# include js in doctype views
# doctype_js = {"doctype" : "public/js/doctype.js"}
# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
# doctype_kanban_js = {"doctype" : "public/js/doctype_kanban.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "sr_customisation/public/icons.svg"

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
# 	"Role": "home_page"
# }

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# automatically load and sync documents of this doctype from downstream apps
# importable_doctypes = [doctype_1]

# Jinja
# ----------

# add methods and filters to jinja environment
# jinja = {
# 	"methods": "sr_customisation.utils.jinja_methods",
# 	"filters": "sr_customisation.utils.jinja_filters"
# }

# Installation
# ------------

# before_install = "sr_customisation.install.before_install"
# after_install = "sr_customisation.install.after_install"

# Uninstallation
# ------------

# before_uninstall = "sr_customisation.uninstall.before_uninstall"
# after_uninstall = "sr_customisation.uninstall.after_uninstall"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "sr_customisation.utils.before_app_install"
# after_app_install = "sr_customisation.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "sr_customisation.utils.before_app_uninstall"
# after_app_uninstall = "sr_customisation.utils.after_app_uninstall"

# Build
# ------------------
# To hook into the build process

# after_build = "sr_customisation.build.after_build"

# To hook into the build process of other apps
# The list of apps being built is passed as an argument

# after_app_build = "sr_customisation.build.after_app_build"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "sr_customisation.notifications.get_notification_config"

# Awesome Bar
# -----------
# Extra search results: list of dicts with label, description, route, index.
# route: ["List", "ToDo"], "/desk/docs/some/page", or "https://example.com"
# awesomebar_search = ["sr_customisation.search.awesomebar_results"]

# Permissions
# -----------
# Permissions evaluated in scripted ways

# permission_query_conditions = {
# 	"Event": "frappe.desk.doctype.event.event.get_permission_query_conditions",
# }
#
# has_permission = {
# 	"Event": "frappe.desk.doctype.event.event.has_permission",
# }

# Document Events
# ---------------
# Hook on document methods and events

# doc_events = {
# 	"*": {
# 		"on_update": "method",
# 		"on_cancel": "method",
# 		"on_trash": "method"
# 	}
# }

# Scheduled Tasks
# ---------------

# scheduler_events = {
# 	"all": [
# 		"sr_customisation.tasks.all"
# 	],
# 	"daily": [
# 		"sr_customisation.tasks.daily"
# 	],
# 	"hourly": [
# 		"sr_customisation.tasks.hourly"
# 	],
# 	"weekly": [
# 		"sr_customisation.tasks.weekly"
# 	],
# 	"monthly": [
# 		"sr_customisation.tasks.monthly"
# 	],
# }

# Testing
# -------

# before_tests = "sr_customisation.install.before_tests"

# Extend DocType Class
# ------------------------------
#
# Specify custom mixins to extend the standard doctype controller.
# extend_doctype_class = {
# 	"Task": "sr_customisation.custom.task.CustomTaskMixin"
# }

# Overriding Methods
# ------------------------------
#
# override_whitelisted_methods = {
# 	"frappe.desk.doctype.event.event.get_events": "sr_customisation.event.get_events"
# }
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
# 	"Task": "sr_customisation.task.get_dashboard_data"
# }

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]

# Request Events
# ----------------
# in-place rules inside Kamra functions (ID number check, same-type room move keeps the price)
before_request = ["sr_customisation.runtime_patches.apply"]
before_job = ["sr_customisation.runtime_patches.apply"]
# after_request = ["sr_customisation.utils.after_request"]

# Job Events
# ----------
# after_job = ["sr_customisation.utils.after_job"]

# User Data Protection
# --------------------

# user_data_fields = [
# 	{
# 		"doctype": "{doctype_1}",
# 		"filter_by": "{filter_by}",
# 		"redact_fields": ["{field_1}", "{field_2}"],
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_2}",
# 		"filter_by": "{filter_by}",
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_3}",
# 		"strict": False,
# 	},
# 	{
# 		"doctype": "{doctype_4}"
# 	}
# ]

# Authentication and authorization
# --------------------------------

# auth_hooks = [
# 	"sr_customisation.auth.validate"
# ]

# on_social_login = "sr_customisation.auth.on_social_login"

# Automatically update python controller files with type annotations for this app.
# export_python_type_annotations = True

# default_log_clearing_doctypes = {
# 	"Logging DocType Name": 30  # days to retain logs
# }

# Translation
# ------------
# List of apps whose translatable strings should be excluded from this app's translations.
# ignore_translatable_strings_from = []



# SR customisation wiring
# -----------------------
fixtures = [{"dt": "Custom Field", "filters": [["module", "=", "SR Customisation"]]}]

# the booking screen sends an agreed rate; these wrappers turn it into the
# nightly prices Kamra already understands and enforce the discount policy
override_whitelisted_methods = {
	"kamra.api.get_quote": "sr_customisation.rates.get_quote",
	"kamra.api.create_booking": "sr_customisation.rates.create_booking",
	"kamra.api.walk_in": "sr_customisation.rates.walk_in",
	"kamra.api.create_group_booking": "sr_customisation.rates.create_group_booking",
	"kamra.api.save_group_blocks": "sr_customisation.rates.save_group_blocks",
	"kamra.api.group_price_preview": "sr_customisation.rates.group_price_preview",
	"kamra.api.create_group_with_rooming_list": "sr_customisation.rates.create_group_with_rooming_list",
	# tape chart bars carry the booking details for the hover card
	"kamra.api.tape_chart": "sr_customisation.tape.tape_chart",
	# a dirty room is marked so the room list cannot offer it
	"kamra.api.movable_rooms": "sr_customisation.room_ready.movable_rooms",
	# the bill shows no separate meal price when the agreed rate includes the meal
	"kamra.api.folio_invoice": "sr_customisation.folio_view.folio_invoice",
	"kamra.api.checkout_context": "sr_customisation.folio_view.checkout_context",
	# a group is checked in room by room, and only rooms with an ID
	"kamra.api.group_check_in": "sr_customisation.group_checkin.group_check_in",
	# the guest's title rides along on the reservation page and the check-in sheet
	"kamra.api.reservation_detail": "sr_customisation.stay_rules.reservation_detail",
	"kamra.checkin.checkin_flow": "sr_customisation.stay_rules.checkin_flow",
	"kamra.laundry.collect_laundry": "sr_customisation.comp_report.collect_laundry",
	# a closed business day stays closed
	"kamra.api.cancel_invoice": "sr_customisation.day_lock.cancel_invoice",
	"kamra.api.void_folio_charge": "sr_customisation.day_lock.void_folio_charge",
	"kamra.api.add_folio_charge": "sr_customisation.day_lock.add_folio_charge",
	"kamra.api.refund_folio_payment": "sr_customisation.day_lock.refund_folio_payment",
}

doc_events = {
	"Corporate Account": {"validate": "sr_customisation.gst.corporate_validate"},
	"Folio": {"validate": ["sr_customisation.card_expiry.attach_folio", "sr_customisation.pos_waive.folio_save_lock"]},
	"POS Order": {"validate": "sr_customisation.card_expiry.attach"},
	"Reservation": {
		"before_validate": "sr_customisation.rates.inject_agreed_rate",
		"validate": ["sr_customisation.rates.apply_complimentary", "sr_customisation.room_ready.validate",
		             "sr_customisation.rates.keep_youth_within_adults", "sr_customisation.pos_waive.comp_flag_lock"],
		"on_update": "sr_customisation.pos_view.sync_pos_order_room",
		"after_insert": "sr_customisation.rates.add_comment_after_insert",
	},
}

# timed requests (wake-up call, early breakfast, airport pickup): ring the department's bell before they are due
scheduler_events = {"cron": {"* * * * *": ["sr_customisation.reminders.run"],
                              "20 * * * *": ["sr_customisation.books_catchup.run"]}}

# serves the SR build of Kamra's screens (steps aside if it is missing or stale)
page_renderer = ["sr_customisation.renderer.SRKamraRenderer"]

after_migrate = ["sr_customisation.install.after_migrate"]

# store, kitchen and restaurant staff land in ERPNext, not on Kamra's dashboard
get_website_user_home_page = "sr_customisation.home_page.user_home_page"
