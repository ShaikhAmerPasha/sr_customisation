"""Post closed business dates that never reached the ERPNext books.

Night audit queues the post as a background job. If no worker is running, or the job fails, the day stays out of the
books with nothing to show it. This hourly sweep posts those dates. A date someone reversed on purpose is left alone,
and nothing posts before the first date that was posted, so switching posting on never back-fills old days.
"""

import frappe

LOOKBACK_DAYS = 31  # shortcut: older gaps are not swept, post them from Settings if ever needed


def missing_dates(prop):
	"""Closed business dates, newest last, with no ERPNext Sync Log row at all, after the first posted date."""
	first = frappe.db.sql(
		"""select min(reference) from `tabERPNext Sync Log` where property = %s and kind = 'Business Date'
		   and status = 'Posted'""", prop)[0][0]
	if not first:
		return []
	first_date = str(first).rsplit(" ", 1)[-1]
	rows = frappe.db.sql(
		"""select a.business_date from `tabNight Audit Run` a
		   left join `tabERPNext Sync Log` l on l.name = concat('Business Date:', a.property, ' ', a.business_date)
		   where a.property = %s and a.status = 'Completed' and l.name is null
		     and a.business_date > %s and a.business_date >= date_sub(curdate(), interval %s day)
		   order by a.business_date""", (prop, first_date, LOOKBACK_DAYS))
	return [str(r[0]) for r in rows]


def run():
	from kamra.erpnext_bridge import after_night_audit, gl_posting_on

	for prop in frappe.get_all("Property", pluck="name"):
		if not gl_posting_on(prop):
			continue
		for date in missing_dates(prop):
			after_night_audit(prop, date)  # logs its own failure and never raises
