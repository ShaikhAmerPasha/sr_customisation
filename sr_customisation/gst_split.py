"""Split the day's single GST line into CGST and SGST for the ERPNext journal entry.

Kamra's bridge books all tax to one account (map key "Tax"). A hotel stay is supplied where the hotel is, so GST on it
is always CGST plus SGST in equal halves. If the account map has both `CGST` and `SGST` keys, the Tax line is split;
otherwise Kamra's behaviour is unchanged.
"""


_TAX = "__sr_tax__"


def split_tax(original, rows, accounts):
	cgst, sgst = accounts.get("CGST"), accounts.get("SGST")
	if not (cgst and sgst):
		return original(rows, accounts)
	lines, missing = original(rows, {**accounts, "Tax": _TAX})
	tax = next((ln for ln in lines if ln["account"] == _TAX), None)
	if not tax:
		return lines, missing
	net = round(tax["credit"] - tax["debit"], 2)  # credit (+) / debit (-)
	half = round(net / 2, 2)
	lines = [ln for ln in lines if ln["account"] != _TAX]
	for account, amount in ((cgst, half), (sgst, round(net - half, 2))):
		if abs(amount) < 0.005:
			continue
		line = next((ln for ln in lines if ln["account"] == account), None)
		if not line:
			line = {"account": account, "debit": 0, "credit": 0}
			lines.append(line)
		both = round(line["credit"] - line["debit"] + amount, 2)
		line["credit"], line["debit"] = (both if both > 0 else 0), (-both if both < 0 else 0)
	return sorted(lines, key=lambda ln: ln["account"]), missing
