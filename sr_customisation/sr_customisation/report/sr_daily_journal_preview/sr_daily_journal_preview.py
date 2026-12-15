"""What the daily journal for a business date will post to ERPNext, before it posts. Changes nothing.

Lines come from Kamra's own preview (with the optional `Receipt <mode>` account-map lines applied). Rows marked
PROBLEM are accounts ERPNext would refuse; MISSING are account-map keys that still need an account."""
import frappe
from frappe import _
from frappe.utils import flt


def execute(filters=None):
	f = frappe._dict(filters or {})
	if not f.property or not f.business_date:
		return [], []
	from kamra import erpnext_bridge

	from sr_customisation import runtime_patches
	runtime_patches.apply()
	out = erpnext_bridge.preview_daily_journal(f.property, f.business_date)
	posted = frappe.db.get_value("ERPNext Sync Log", f"Business Date:{f.property} {out['business_date']}", ["status", "journal_entry"], as_dict=True)
	columns = [
		{"label": _("Account"), "fieldname": "account", "fieldtype": "Data", "width": 280},
		{"label": _("Debit"), "fieldname": "debit", "fieldtype": "Currency", "width": 130},
		{"label": _("Credit"), "fieldname": "credit", "fieldtype": "Currency", "width": 130},
		{"label": _("Note"), "fieldname": "note", "fieldtype": "Data", "width": 420},
	]
	bad = {p.split(":")[0]: p.split(":", 1)[1].strip() for p in out.get("problems", [])}
	data = [{"account": ln["account"], "debit": ln["debit"], "credit": ln["credit"], "note": ("PROBLEM: " + bad[ln["account"]]) if ln["account"] in bad else ""}
	        for ln in out["lines"]]
	if out["lines"]:
		data.append({"account": _("Total"), "debit": flt(out["debit"], 2), "credit": flt(out["credit"], 2), "note": ""})
	for key in out["missing"]:
		data.append({"account": key, "note": "MISSING: add this key to the account map"})
	if posted:
		data.append({"account": _("Already in ERPNext"), "note": f"{posted.status}: {posted.journal_entry}"})
	return columns, data
