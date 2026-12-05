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
		_done = True  # only after both patches are in; a failed import is retried on the next request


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
