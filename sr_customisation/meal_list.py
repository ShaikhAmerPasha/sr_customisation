"""Meal list: who ate the meal their room plan includes.

A guest on a plan that includes a meal (breakfast with CP, and so on) is never billed for it. They walk in and eat,
and the restaurant keeps a list of who came. This is that list, on screen: pick the date and the meal, tick the rooms
that came. The meal comes from the list the staff open, not from the clock: the clock only picks which list opens
first. Un-ticking keeps who changed it and when. A meal the plan does not include is not on the list: it is a normal
restaurant bill.
"""

import frappe
from frappe import _
from frappe.utils import cint, get_datetime, getdate, now_datetime, nowdate

MEALS = ("Breakfast", "Lunch", "Dinner")
MAP_CHOICES = ("Breakfast + Lunch or Dinner", "Breakfast + Lunch", "Breakfast + Dinner")
DEFAULT_MAP = MAP_CHOICES[0]
CAN_TICK = {"SR Restaurant", "Front Desk", "F&B Manager", "Hotel Admin", "System Manager"}
# the time of day only decides which list opens first
DEFAULT_BREAKFAST_UNTIL, DEFAULT_LUNCH_UNTIL = "11:00", "16:00"


def entitled(code: str | None, map_meals: str | None, meal: str, arrival: bool, departure: bool) -> tuple[bool, bool]:
	"""(included, guest picks one of lunch or dinner) for a stay on a plan with this code, on this meal.

	EP none; CP breakfast; MAP breakfast and the meals the property says; AP all three. The arrival day has no
	breakfast; the departure day has breakfast only (and lunch on AP)."""
	plan = {"CP": {"Breakfast"}, "AP": set(MEALS)}.get(code or "")
	either = False
	if code == "MAP":
		choice = map_meals if map_meals in MAP_CHOICES else DEFAULT_MAP
		plan = {"Breakfast"} | ({"Lunch", "Dinner"} if "or" in choice else {"Lunch"} if "Lunch" in choice else {"Dinner"})
		either = "or" in choice
	if not plan or meal not in plan:
		return False, False
	if arrival and meal == "Breakfast":
		return False, False
	if departure and not arrival:
		if code == "AP":
			return meal in ("Breakfast", "Lunch"), False
		return meal == "Breakfast", False
	return True, either and meal != "Breakfast"


def _check_perm():
	if not set(frappe.get_roles()) & CAN_TICK:
		frappe.throw(_("You are not allowed to use the meal list."), frappe.PermissionError)


def _opening_meal(property: str) -> str:
	get = lambda f, d: str(frappe.db.get_value("Property", property, f) or d)[:5]  # noqa: E731
	now = now_datetime().strftime("%H:%M")
	if now < get("sr_breakfast_until", DEFAULT_BREAKFAST_UNTIL):
		return "Breakfast"
	return "Lunch" if now < get("sr_lunch_until", DEFAULT_LUNCH_UNTIL) else "Dinner"


def _stays(property: str, date):
	return frappe.db.sql(
		"""SELECT r.name, r.guest_name, r.room, r.adults, r.children, r.check_in_date, r.check_out_date, r.status,
		          r.guest, mp.code AS plan
		FROM `tabReservation` r LEFT JOIN `tabMeal Plan` mp ON mp.name = r.meal_plan
		WHERE r.property = %(p)s AND mp.code IN ('CP', 'MAP', 'AP') AND r.check_in_date <= %(d)s
		  AND r.check_out_date >= %(d)s AND (r.status = 'Checked In' OR (r.status = 'Checked Out' AND r.check_out_date = %(d)s))
		ORDER BY r.room""", {"p": property, "d": date}, as_dict=True)


@frappe.whitelist()
def meal_list(property: str, date: str | None = None, meal: str | None = None) -> dict:
	"""The stays that get this meal on this date, with who has been ticked."""
	_check_perm()
	meal = meal if meal in MEALS else _opening_meal(property)
	day = getdate(date or nowdate())
	map_meals = frappe.db.get_value("Property", property, "sr_map_meals")
	ticks = {t.reservation: t for t in frappe.get_all(
		"SR Meal Tick", filters={"property": property, "business_date": day, "meal": meal},
		fields=["reservation", "covers", "came", "ticked_by", "changed_by", "changed_on", "remark"])}
	other = {(t.reservation, t.meal) for t in frappe.get_all(
		"SR Meal Tick", filters={"property": property, "business_date": day, "came": 1, "meal": ["in", ["Lunch", "Dinner"]]},
		fields=["reservation", "meal"])}
	rows = []
	for s in _stays(property, day):
		ok, either = entitled(s.plan, map_meals, meal, getdate(s.check_in_date) == day, getdate(s.check_out_date) == day)
		if not ok:
			continue
		t = ticks.get(s.name)
		# a MAP stay that may have lunch or dinner, and has been ticked for both
		both = either and (s.name, "Lunch") in other and (s.name, "Dinner") in other
		rows.append({
			"reservation": s.name, "room": (s.room or "").split("-")[-1], "guest": s.guest_name, "plan": s.plan,
			"people": cint(s.adults) + cint(s.children), "came": cint(t.came) if t else 0,
			"covers": cint(t.covers) if t else cint(s.adults) + cint(s.children),
			"by": (t.changed_by or t.ticked_by) if t else None, "remark": t.remark if t else None,
			"pick_one": either, "both_meals": both})
	came = [r for r in rows if r["came"]]
	return {"meal": meal, "date": str(day), "rows": rows, "rooms": len(rows), "rooms_came": len(came),
	        "people_came": sum(r["covers"] for r in came), "meals": list(MEALS),
	        "missing": _missing(property, day, meal, map_meals)}


def _missing(property: str, day, shown: str, map_meals) -> list[str]:
	"""Meals already over that day (all of them for a past date) where rooms were entitled and nobody was ticked: the
	list was probably forgotten, so the screen says so. The meal on screen is not repeated."""
	today = getdate(nowdate())
	if day > today:
		return []
	over = list(MEALS) if day < today else list(MEALS[:MEALS.index(_opening_meal(property))])
	stays = _stays(property, day)
	out = []
	for m in over:
		if m == shown:
			continue
		rooms = sum(1 for s in stays if entitled(s.plan, map_meals, m, getdate(s.check_in_date) == day,
		                                         getdate(s.check_out_date) == day)[0])
		if rooms and not frappe.db.exists("SR Meal Tick", {"property": property, "business_date": day, "meal": m, "came": 1}):
			out.append(m)
	return out


@frappe.whitelist(methods=["POST"])
def tick_meal(reservation: str, date: str, meal: str, came: int = 1, covers: int | None = None, remark: str | None = None) -> dict:
	"""Tick (came=1) or un-tick (came=0) a stay for a meal. Only a stay the plan includes the meal for can be ticked."""
	_check_perm()
	if meal not in MEALS:
		frappe.throw(_("Choose breakfast, lunch or dinner."))
	day = getdate(date)
	if day > getdate(nowdate()):
		frappe.throw(_("A meal that has not happened yet cannot be ticked."))
	res = frappe.db.get_value("Reservation", reservation, ["property", "room", "guest_name", "adults", "children",
	                          "check_in_date", "check_out_date", "status", "meal_plan"], as_dict=True)
	if not res:
		frappe.throw(_("Reservation not found."))
	code = frappe.db.get_value("Meal Plan", res.meal_plan, "code") if res.meal_plan else None
	ok, _either = entitled(code, frappe.db.get_value("Property", res.property, "sr_map_meals"), meal,
	                       getdate(res.check_in_date) == day, getdate(res.check_out_date) == day)
	in_house = res.status == "Checked In" or (res.status == "Checked Out" and getdate(res.check_out_date) == day)
	if not ok or not in_house:
		frappe.throw(_("This stay does not include {0} on {1}. Charge it as a normal restaurant bill.").format(meal.lower(), day))
	people = cint(res.adults) + cint(res.children)
	n = people if covers is None else cint(covers)
	if cint(came) and not 1 <= n <= max(people, 1):
		frappe.throw(_("People who ate: choose 1 to {0}.").format(max(people, 1)))
	user, ts = frappe.session.user, now_datetime()
	name = frappe.db.get_value("SR Meal Tick", {"reservation": reservation, "business_date": day, "meal": meal})
	doc = frappe.get_doc("SR Meal Tick", name) if name else frappe.new_doc("SR Meal Tick")
	if not name:
		doc.update({"property": res.property, "business_date": day, "meal": meal, "reservation": reservation,
		            "room": (res.room or "").split("-")[-1], "guest_name": res.guest_name, "ticked_by": user, "ticked_on": ts})
	doc.update({"came": 1 if cint(came) else 0, "covers": n if cint(came) else cint(doc.covers) or n, "changed_by": user,
	            "changed_on": ts, "remark": (remark or doc.remark or "")[:140] or None})
	doc.save(ignore_permissions=True)
	return {"reservation": reservation, "came": doc.came, "covers": doc.covers}


@frappe.whitelist()
def meal_report(property: str, from_date: str, to_date: str) -> dict:
	"""Count of rooms and people per day and meal, for the hotel's own food cost check."""
	_check_perm()
	rows = frappe.db.sql(
		"""SELECT business_date AS date, meal, COUNT(*) AS rooms, SUM(covers) AS people FROM `tabSR Meal Tick`
		WHERE property = %s AND came = 1 AND business_date BETWEEN %s AND %s GROUP BY business_date, meal
		ORDER BY business_date, FIELD(meal, 'Breakfast', 'Lunch', 'Dinner')""", (property, from_date, to_date), as_dict=True)
	return {"rows": [{**r, "date": str(r.date), "people": cint(r.people)} for r in rows]}
