"""Two small rules that live inside Kamra's own functions, applied in place when a request starts.

Kamra's functions call each other directly in Python, so an `override_whitelisted_methods` entry (web calls
only) cannot reach them. Each patch below wraps one Kamra function and keeps the original for everything else.
`apply()` is safe to call on every request and from any thread: it patches once per process.
"""

import threading

_lock = threading.Lock()
_done = False


def apply(*_args, **_kwargs):
	global _done
	if _done:
		return
	with _lock:
		if _done:
			return
		_patch_id_numbers()
		_patch_room_move_price()
		_patch_card_expiry()
		_patch_room_counts()
		_patch_youth_ids()
		_patch_pos_move_sync()
		_patch_checkout_preview()
		_patch_gst_split()
		_patch_stay_rules()
		_patch_pos_waive()
		_patch_health()
		_patch_books_split()
		_done = True  # only after both patches are in; a failed import is retried on the next request


def guard_status() -> list[str]:
	"""The waive guards that are NOT in place (empty list = all good). A Kamra upgrade that renames one of these
	would otherwise leave the complimentary-bill protection off without a sound."""
	import importlib

	apply()
	return [
		f"{mod}.{name}"
		for mod, name in (("pos", "mark_nc"), ("api", "void_folio_charge"), ("api", "correct_folio_charge"),
		                  ("api", "post_allowance"), ("api", "post_discount"))
		if not getattr(getattr(importlib.import_module(f"kamra.{mod}"), name, None), "_sr_waive", False)
	]


def _patch_books_split():
	"""Optional `Pay <mode>` lines in the ERPNext account map (see books_split.py). Off until a line exists."""
	from kamra import erpnext_bridge as bridge
	from sr_customisation import books_split

	if getattr(bridge.journal_lines, "_sr_split", False):
		return
	original = bridge.journal_lines

	def journal_lines(rows, accounts):
		return original(books_split.remap(rows, accounts), accounts)

	journal_lines._sr_split = True

	# the preview also says which accounts ERPNext would refuse, before the night audit tries and fails
	import functools

	import frappe

	preview = bridge.preview_daily_journal
	if not getattr(preview, "_sr_split", False):
		@frappe.whitelist()
		@functools.wraps(preview)
		def preview_daily_journal(*a, **kw):
			out = preview(*a, **kw)
			out["problems"] = books_split.account_problems([ln["account"] for ln in out.get("lines", [])])
			return out

		preview_daily_journal._sr_split = True
		preview_daily_journal._sr = getattr(preview, "_sr", False)
		bridge.preview_daily_journal = preview_daily_journal
	bridge._sr_day_rows_orig = bridge._day_rows
	bridge._day_rows = books_split.day_rows
	bridge.journal_lines = journal_lines


def _waivers_check() -> dict:
	"""Who can waive a complimentary guest's bill: meant to be the GM and the MD, so one or two logins."""
	import frappe
	from kamra import health

	users = frappe.db.sql_list(
		"""SELECT DISTINCT hr.parent FROM `tabHas Role` hr JOIN `tabUser` u ON u.name = hr.parent
		WHERE hr.parenttype = 'User' AND hr.role IN ('General Manager', 'Managing Director') AND u.enabled = 1
		AND u.name != 'Administrator'""")
	if not users:
		status, text = "attention", "No login holds the General Manager or Managing Director role yet, so nobody can waive."
	elif len(users) > 2:
		status, text = "attention", f"{len(users)} logins can waive ({', '.join(users)}). Expected the GM and the MD only."
	else:
		status, text = "passed", f"Can waive: {', '.join(users)}."
	return health._check("sr_waivers", "Who can waive complimentary bills", status, text)


def _patch_health():
	"""Kamra's System Health page gets one more check: the complimentary-bill guards are on."""
	from kamra import health

	original = getattr(health, "system_health", None)
	if original is None or getattr(original, "_sr_guard", False):
		return
	import functools

	import frappe

	@frappe.whitelist()
	@functools.wraps(original)
	def system_health(*a, **kw):
		out = original(*a, **kw)
		off = guard_status()
		check = health._check("sr_guards", "Complimentary bill guards", "failed" if off else "passed",
		                      ("OFF for: " + ", ".join(off) + ". Kamra changed; update sr_customisation.") if off
		                      else "On: only the GM or MD can waive a complimentary guest's bill.")
		out["checks"].append(check)
		out["summary"][check["status"]] = out["summary"].get(check["status"], 0) + 1
		if off:
			out["overall"] = "failed"
		who = _waivers_check()
		out["checks"].append(who)
		out["summary"][who["status"]] = out["summary"].get(who["status"], 0) + 1
		if who["status"] == "attention" and out["overall"] == "passed":
			out["overall"] = "attention"
		return out

	system_health._sr_guard = True
	system_health._sr = getattr(original, "_sr", False)
	health.system_health = system_health


def _patch_id_numbers():
	"""Every place Kamra keeps a typed ID number goes through store_id_number: check it first.

	A PAN is stored as its upper-case form (Kamra stores a PAN as typed). Aadhaar still goes through Kamra's own
	masking (last 4 digits only). Passport, licence and the rest are left alone.
	"""
	from kamra import localization

	original = localization.store_id_number
	if getattr(original, "_sr", False):
		return

	def store_id_number(pack, id_type, value):
		from sr_customisation.id_check import clean
		checked = clean(id_type, value)
		stored = original(pack, id_type, checked if checked is not None else value)
		if stored is None and checked is not None and id_type == "PAN":
			return checked
		return stored

	store_id_number._sr = True
	localization.store_id_number = store_id_number


def _patch_room_move_price():
	"""A same-type room move (assigning a room, swapping rooms) keeps the booking's price.

	Kamra's default for a move is "the destination's rate card", which for a same-type move wipes the agreed
	(discounted) rate. A move to another type keeps Kamra's behaviour: the new type's rate is quoted first.
	To put a same-type booking back on the rate card, enter that rate ("Enter a rate").
	"""
	from kamra import api

	original = api._move_price
	if getattr(original, "_sr", False):
		return

	def _move_price(res, new_type, rate_mode, agreed_rate):
		same_type = not new_type or new_type == res.room_type
		if rate_mode == "destination" and same_type and float(res.get("agreed_rate") or 0) > 0:
			rate_mode = "source"
		return original(res, new_type, rate_mode, agreed_rate)

	_move_price._sr = True
	api._move_price = _move_price


def _patch_card_expiry():
	"""Every card payment carries the card's expiry (see card_expiry.py). Wraps the two entry points that take one.

	The wrappers are whitelisted as the originals were, so the web routes keep working; Kamra's own Python callers
	(the batch of payments, a walk-in's payment, a group settlement) look the function up by name when they run and
	so reach the wrapper too.
	"""
	import functools

	import frappe
	from kamra import api, pos

	from sr_customisation.card_expiry import hold, release

	def wrap(mod, name, row_of, methods=None):
		original = getattr(mod, name)
		if getattr(original, "_sr", False):
			return

		@frappe.whitelist(methods=methods)
		@functools.wraps(original)
		def wrapper(*a, **kw):
			mode, network, row = row_of(a, kw)
			hold(mode, network, **row)
			try:
				return original(*a, **kw)
			finally:
				release()

		wrapper._sr = True
		setattr(mod, name, wrapper)

	def folio_row(a, kw):
		g = lambda i, k: kw[k] if k in kw else (a[i] if len(a) > i else None)  # noqa: E731
		return g(1, "mode"), kw.get("card_network"), {
			"folio": g(0, "folio"), "reference": kw.get("reference"), "amount": g(2, "amount"),
			"idempotency_key": kw.get("idempotency_key")}

	def pos_row(a, kw):
		return (kw["mode"] if "mode" in kw else (a[1] if len(a) > 1 else None)), kw.get("card_network"), {}

	def walk_in_card(original):
		"""A walk-in that goes on to check-in takes its money through record_advance, and Kamra's walk_in does not hand it
		the card type or last 4 digits it was given. Take them from the walk-in request so the payment keeps them."""
		@frappe.whitelist(methods=["POST"])
		@functools.wraps(original)
		def record_advance(*a, **kw):
			fd = frappe.form_dict
			if not kw.get("card_network") and fd.get("payment_card_network"):
				kw["card_network"] = fd.get("payment_card_network")
				kw.setdefault("card_last4", fd.get("payment_card_last4"))
			return original(*a, **kw)

		record_advance._sr = True
		return record_advance

	if not getattr(api.record_advance, "_sr", False):
		api.record_advance = walk_in_card(api.record_advance)
	wrap(api, "add_folio_payment", folio_row)  # whitelisted for any method, as Kamra has it
	wrap(pos, "pay_order", pos_row, methods=["POST"])


def _patch_room_counts():
	"""Rooms flagged "not a real room" (the dummy rooms used to bill a no-show) are left out of every room count.

	Kamra gets its room totals by counting Room rows, in occupancy, ADR, RevPAR, the dashboards, pricing demand
	and the capacity guard. A dummy room would make every one of those 14% too low, so a count of rooms skips
	them. A lookup of one room by name or number is not a count and is left alone.
	"""
	import frappe
	from frappe.database.database import Database

	original = Database.count
	if getattr(original, "_sr", False):
		return

	def count(self, dt, filters=None, *a, **kw):
		if dt == "Room" and (filters is None or isinstance(filters, dict)) and frappe.get_meta("Room").has_field("sr_dummy"):
			f = dict(filters or {})
			if not {"sr_dummy", "name", "room_number"} & set(f):
				f["sr_dummy"] = 0
				filters = f
		return original(self, dt, filters, *a, **kw)

	count._sr = True
	Database.count = count


def _patch_youth_ids():
	"""Youth (12-17) are not asked for an ID as if they were unnamed adults.

	Kamra counts `adults` and asks for one ID per adult ("1 more adult"). Our `adults` also holds the youth, so the
	list is worked out with the youth taken off. A youth named with an age under 18 is already exempt in Kamra's
	own rule; one named without an age is asked for like anyone else.
	"""
	from kamra import checkin

	original = checkin._ids
	if getattr(original, "_sr", False):
		return

	def _ids(res, guest):
		youth = int(res.get("sr_youth") or 0)
		if not youth:
			return original(res, guest)
		adults = res.adults
		res.adults = max(1, int(adults or 0) - youth)
		try:
			return original(res, guest)
		finally:
			res.adults = adults

	_ids._sr = True
	checkin._ids = _ids


def _patch_pos_move_sync():
	"""Sync open POS Orders to the guest's new room after move_reservation."""
	import frappe
	from kamra import api as kamra_api

	original = kamra_api.move_reservation
	if getattr(original, "_sr_pos_sync", False):
		return

	@frappe.whitelist()
	def move_reservation(*args, **kwargs):
		kwargs.pop("cmd", None)
		res = original(*args, **kwargs)
		reservation = kwargs.get("reservation") or (args[0] if args else None)
		new_room = kwargs.get("new_room") or (args[1] if len(args) > 1 else None)
		if reservation and new_room:
			open_orders = frappe.get_all(
				"POS Order",
				filters={"reservation": reservation, "status": ["not in", ["Settled", "Cancelled", "Void"]]},
				pluck="name",
			)
			for order_name in open_orders:
				frappe.db.set_value("POS Order", order_name, "room", new_room, update_modified=False)
		return res

	move_reservation._sr_pos_sync = True
	kamra_api.move_reservation = move_reservation


def _patch_checkout_preview():
	"""Ensure checkout_context bill_split.will_post_lines reflects agreed rate & excludes already-posted nights."""
	import frappe
	from frappe.utils import flt
	from kamra import api as kamra_api

	original = kamra_api.checkout_context
	if getattr(original, "_sr_preview", False):
		return

	@frappe.whitelist()
	def checkout_context(*args, **kwargs):
		kwargs.pop("cmd", None)
		ctx = original(*args, **kwargs)
		if not isinstance(ctx, dict):
			return ctx
		bs = ctx.get("bill_split")
		if isinstance(bs, dict):
			target_at_co = flt(bs.get("at_checkout"))
			for f in ctx.get("folios") or []:
				charges = f.get("charges") or []
				cur_ch = sum(flt(c.get("total")) for c in charges)
				if target_at_co >= 0 and abs(cur_ch - target_at_co) > 0.05 and cur_ch > 0:
					r = target_at_co / cur_ch
					for c in charges:
						c["amount"] = round(flt(c.get("amount")) * r, 2)
						c["gst_amount"] = round(flt(c.get("gst_amount")) * r, 2)
						c["total"] = round(flt(c.get("total")) * r, 2)
		if not isinstance(bs, dict) or not bs.get("will_post_lines"):
			return ctx
		target_will_post = flt(bs.get("at_checkout")) - flt(bs.get("on_folio_now"))
		lines = bs["will_post_lines"]
		cur_sum = sum(flt(l.get("amount")) + flt(l.get("gst_amount")) for l in lines)
		if target_will_post >= 0 and abs(cur_sum - target_will_post) > 0.05 and cur_sum > 0:
			ratio = target_will_post / cur_sum
			for l in lines:
				l["amount"] = round(flt(l.get("amount")) * ratio, 2)
				l["gst_amount"] = round(flt(l.get("gst_amount")) * ratio, 2)
			bs["will_post"] = round(target_will_post, 2)
		return ctx

	checkout_context._sr_preview = True
	kamra_api.checkout_context = checkout_context


def _patch_gst_split():
	"""The ERPNext journal entry books GST as CGST and SGST when the account map names both (see gst_split.py)."""
	from kamra import erpnext_bridge

	original = erpnext_bridge.journal_lines
	if getattr(original, "_sr", False):
		return

	def journal_lines(rows, accounts):
		from sr_customisation.gst_split import split_tax
		return split_tax(original, rows, accounts)

	journal_lines._sr = True
	erpnext_bridge.journal_lines = journal_lines


def _patch_stay_rules():
	"""A payment reference on non-cash payments, and a signed registration card before check-in (see stay_rules.py)."""
	import functools

	import frappe
	from kamra import api
	from sr_customisation import stay_rules

	original = api.add_folio_payment
	if not getattr(original, "_sr_ref", False):
		@frappe.whitelist()
		@functools.wraps(original)
		def add_folio_payment(*a, **kw):
			g = lambda i, k: kw[k] if k in kw else (a[i] if len(a) > i else None)  # noqa: E731
			stay_rules.require_reference(g(1, "mode"), kw.get("reference"), kw.get("kind"), kw.get("idempotency_key"))
			return original(*a, **kw)

		add_folio_payment._sr = getattr(original, "_sr", False)
		add_folio_payment._sr_ref = True
		api.add_folio_payment = add_folio_payment

	advance = api.record_advance
	if not getattr(advance, "_sr_ref", False):
		@frappe.whitelist(methods=["POST"])
		@functools.wraps(advance)
		def record_advance(*a, **kw):
			# before the booking is confirmed and the folio opened, so a missing reference changes nothing
			g = lambda i, k: kw[k] if k in kw else (a[i] if len(a) > i else None)  # noqa: E731
			stay_rules.require_reference(g(2, "mode") or "Cash", g(3, "reference"), "Advance", kw.get("idempotency_key"))
			return advance(*a, **kw)

		record_advance._sr = getattr(advance, "_sr", False)
		record_advance._sr_ref = True
		api.record_advance = record_advance

	check_in = api.check_in
	if not getattr(check_in, "_sr_sign", False):
		@frappe.whitelist(methods=["POST"])
		@functools.wraps(check_in)
		def checked_in(*a, **kw):
			stay_rules.require_check_in_ready(kw["reservation"] if "reservation" in kw else a[0])
			return check_in(*a, **kw)

		checked_in._sr_sign = True
		api.check_in = checked_in


def _patch_pos_waive():
	"""Marking a complimentary guest's restaurant bill NC is for the GM and the MD only (see pos_waive.py)."""
	import functools

	import frappe
	from kamra import pos
	from sr_customisation import pos_waive

	original = getattr(pos, "mark_nc", None)
	if original is None or getattr(original, "_sr_waive", False):
		return

	@frappe.whitelist(methods=["POST"])
	@functools.wraps(original)
	def mark_nc(order, authorized_by="", note="", undo=0, **kw):
		problem = pos_waive.waive_problem(order, undo, note)
		if problem:
			frappe.throw(problem, frappe.PermissionError)
		if not (authorized_by or "").strip() and not int(undo or 0):
			authorized_by = frappe.db.get_value("User", frappe.session.user, "full_name") or frappe.session.user
		return original(order, authorized_by, note, undo, **kw)

	mark_nc._sr_waive = True
	mark_nc._sr = getattr(original, "_sr", False)
	pos.mark_nc = mark_nc

	# the other ways to take a restaurant line off a complimentary guest's folio
	from kamra import api

	def guard(name, row_arg):
		fn = getattr(api, name, None)
		if fn is None or getattr(fn, "_sr_waive", False):
			return  # a missing one is reported by guard_status(), never a crash

		@frappe.whitelist(methods=["POST"] if name != "void_folio_charge" else None)
		@functools.wraps(fn)
		def wrapped(*a, **kw):
			folio = kw["folio"] if "folio" in kw else (a[0] if a else None)
			row = (kw.get(row_arg) if row_arg in kw else (a[1] if row_arg and len(a) > 1 else None)) if row_arg else None
			problem = pos_waive.folio_problem(folio, row)
			if problem:
				frappe.throw(problem, frappe.PermissionError)
			return fn(*a, **kw)

		wrapped._sr_waive = True
		wrapped._sr = getattr(fn, "_sr", False)
		setattr(api, name, wrapped)

	guard("void_folio_charge", "charge_row")
	guard("correct_folio_charge", "charge_row")
	guard("post_allowance", None)
	guard("post_discount", None)
