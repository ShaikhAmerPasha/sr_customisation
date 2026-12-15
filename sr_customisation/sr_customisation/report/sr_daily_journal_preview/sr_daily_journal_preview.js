frappe.query_reports["SR Daily Journal Preview"] = {
	filters: [
		{ fieldname: "property", label: __("Property"), fieldtype: "Link", options: "Property", reqd: 1, default: "SR Continental" },
		{ fieldname: "business_date", label: __("Business date"), fieldtype: "Date", reqd: 1, default: frappe.datetime.add_days(frappe.datetime.get_today(), -1) },
	],
};
