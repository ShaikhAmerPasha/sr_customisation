#!/usr/bin/env bash
# Build Kamra's screens with the SR customisations applied.
#
# Kamra's own folder is never changed: its frontend is copied to a work
# folder, the patches in frontend_patches/ are applied there, and the result
# is built into sr_customisation/public/frontend. The page renderer in
# sr_customisation/renderer.py serves that build, and only while it matches
# the installed Kamra version (otherwise Kamra's own screens are served).
#
# Run by `yarn build` / `bench build` (Frappe Cloud runs it on deploy), or by
# hand after upgrading Kamra: bash scripts/build_frontend.sh
set -euo pipefail

APP="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
KAMRA="${KAMRA_APP:-$(cd "$APP/../kamra" && pwd)}"
OUT="$APP/sr_customisation/public/frontend"
WORK="$APP/.build"

[ -d "$KAMRA/frontend" ] || { echo "Kamra frontend not found at $KAMRA/frontend"; exit 1; }
VERSION="$(sed -n 's/^__version__ *= *"\(.*\)"/\1/p' "$KAMRA/kamra/__init__.py")"

rm -rf "$WORK"
mkdir -p "$WORK/frontend"
(cd "$KAMRA/frontend" && tar --exclude=node_modules --exclude=dist -cf - .) | (cd "$WORK/frontend" && tar -xf -)

# Apply our patches to the copy. A patch that no longer fits stops the build
# and leaves any earlier build alone.
# GIT_CEILING_DIRECTORIES keeps git from finding this app's own repo above the
# work folder: inside a repo, git apply silently skips paths outside the folder.
export GIT_CEILING_DIRECTORIES="$APP"
for p in "$APP"/frontend_patches/*.patch; do
	[ -e "$p" ] || continue
	if ! (cd "$WORK" && git apply --check "$p" 2>/dev/null); then
		echo "Patch $(basename "$p") does not apply to Kamra $VERSION. Update it, then rebuild."
		rm -rf "$WORK"
		exit 1
	fi
	(cd "$WORK" && git apply "$p")
	# the reverse patch only checks out when the patch really went in
	if ! (cd "$WORK" && git apply --check -R "$p" 2>/dev/null); then
		echo "Patch $(basename "$p") reported success but changed nothing. Stopping."
		rm -rf "$WORK"
		exit 1
	fi
done

cd "$WORK/frontend"
if [ -d "$KAMRA/frontend/node_modules" ]; then
	ln -s "$KAMRA/frontend/node_modules" node_modules
else
	npm ci --no-audit --no-fund || npm install --no-audit --no-fund
fi

npx tsc -b
npx vite build --outDir "$OUT" --emptyOutDir --base /assets/sr_customisation/frontend/

printf '{"kamra_version": "%s"}\n' "$VERSION" > "$OUT/built_against.json"
rm -rf "$WORK"
echo "SR Kamra screens built against Kamra $VERSION -> $OUT"
