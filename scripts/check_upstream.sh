#!/usr/bin/env bash
# Report what changed in Kamra's develop branch that our customisation touches
# or depends on, and whether our frontend patch still applies to it.
#
#   bash scripts/check_upstream.sh            # check only, changes nothing
#   bash scripts/check_upstream.sh --pull     # then move apps/kamra to that version
#
# The fetch only adds objects to apps/kamra's git store; no file there changes
# unless you pass --pull.
set -euo pipefail

APP="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
KAMRA="${KAMRA_APP:-$(cd "$APP/../kamra" && pwd)}"
URL="${KAMRA_URL:-https://github.com/Kamra-PMS/kamra-pms.git}"
BRANCH="${KAMRA_BRANCH:-develop}"

# files the frontend patch edits, and the Kamra code our backend relies on
WATCH=(
	frontend/src/components/BookingDialog.tsx
	frontend/src/components/PhoneInput.tsx
	frontend/src/components/RateOptions.tsx
	frontend/src/lib/api.ts
	frontend/src/screens/configs.ts
	kamra/api.py
	kamra/pricing.py
	kamra/folio.py
	kamra/www/kamra.py
	kamra/hooks.py
	kamra/kamra/doctype/reservation
	kamra/kamra/doctype/corporate_account
	kamra/kamra/doctype/property
	kamra/kamra/doctype/meal_plan
	kamra/kamra/doctype/city_ledger_account
)

g() { git -C "$KAMRA" "$@"; }
g fetch -q "$URL" "$BRANCH"
NEW="$(g rev-parse FETCH_HEAD)"
CUR="$(g rev-parse HEAD)"
curv="$(sed -n 's/^__version__ *= *"\(.*\)"/\1/p' "$KAMRA/kamra/__init__.py")"
newv="$(g show "$NEW:kamra/__init__.py" | sed -n 's/^__version__ *= *"\(.*\)"/\1/p')"

echo "Installed Kamra: $curv (${CUR:0:8})   Upstream $BRANCH: $newv (${NEW:0:8})"
if [ "$CUR" = "$NEW" ]; then echo "Up to date. Nothing to do."; exit 0; fi
echo "$(g rev-list --count "$CUR..$NEW") new commits."
echo
echo "== Changes in files we touch or depend on =="
changed=0
for w in "${WATCH[@]}"; do
	log="$(g log --oneline "$CUR..$NEW" -- "$w" || true)"
	if [ -n "$log" ]; then changed=1; echo "-- $w"; echo "$log" | sed 's/^/     /'; fi
done
[ "$changed" = 0 ] && echo "(none)"

echo
echo "== Does our frontend patch still apply? =="
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
export GIT_CEILING_DIRECTORIES="$APP"
ok=1
for p in "$APP"/frontend_patches/*.patch; do
	[ -e "$p" ] || continue
	grep '^+++ b/' "$p" | sed 's#^+++ b/##' | while read -r f; do
		mkdir -p "$TMP/$(dirname "$f")"; g show "$NEW:$f" > "$TMP/$f"
	done
	if (cd "$TMP" && git apply --check "$p" 2>/dev/null); then
		echo "  OK        $(basename "$p")"
	else
		ok=0; echo "  CONFLICT  $(basename "$p") - needs a merge (see docs/UPGRADING.md)"
	fi
done

echo
if [ "${1:-}" = "--pull" ]; then
	g merge --ff-only "$NEW" >/dev/null && echo "apps/kamra moved to $newv."
	echo "Next: bench --site <site> migrate, then:  bash scripts/build_frontend.sh"
	echo "Then run:  bench --site <site> execute sr_customisation.compat.check"
else
	echo "To move apps/kamra to $newv:  bash scripts/check_upstream.sh --pull"
fi
[ "$ok" = 1 ]
