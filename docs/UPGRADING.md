# Keeping up with Kamra

sr_customisation changes Kamra without editing it. Two parts depend on Kamra's code:

| Part | Where it lives | What can break |
|---|---|---|
| Backend wrappers, GST lookup, custom fields | `sr_customisation/rates.py`, `gst.py`, `fixtures/` | Kamra renames or changes a function or field we use |
| Booking screen changes | `frontend_patches/*.patch`, built by `scripts/build_frontend.sh` | Kamra edits the same lines of `BookingDialog.tsx` etc. |

`build_frontend.sh` stops with an error if any patch does not apply to the installed
Kamra, so a Frappe Cloud build fails instead of shipping half our screens. The patches
are ported to Kamra 2.8.7. A new Kamra release means re-checking them (below) before deploy.

## When Kamra releases something new

1. `bash scripts/check_upstream.sh` - lists the new commits in files we touch and says
   whether the patch still applies. It changes nothing.
2. If all is well: `bash scripts/check_upstream.sh --pull`, then
   `bench --site <site> migrate`, then `bash scripts/build_frontend.sh`.
3. `bench --site <site> execute sr_customisation.compat.check` - confirms the backend
   still has every function and field we use, and that the screens match the version.
4. Open New booking in the browser and make a test booking.

Patches are applied in file-name order. `0002-group-booking-single-page.patch` uses the
`compact` option that `0001` adds to the phone input, so keep them in that order.

## If the check says CONFLICT

The patch cannot be applied as it is, because Kamra changed the same lines.

1. Make a scratch copy of the new Kamra: `git clone --shared apps/kamra /tmp/ks && cd /tmp/ks`.
2. `git apply --3way ../path/to/frontend_patches/0001-compact-booking-dialog.patch`
   marks the conflicts. Fix each one: keep Kamra's new feature and our change together.
3. `git add -A frontend/src && git diff --cached HEAD -- frontend/src > frontend_patches/0001-compact-booking-dialog.patch`
4. `npx tsc -b` in `frontend/` must be clean. Rebuild, test, commit in sr_customisation.

For many patches at once, do it in a scratch git repo: commit the old Kamra, apply our
patches one commit each, then `git rebase --onto <new Kamra> <old Kamra>` with `-X theirs`
and fix the real conflicts in one extra patch (as `0048-port-to-kamra-2.8.7.patch` did).
Write patches with `git diff -U1`, then check each applies cleanly and `npx tsc -b` passes.

Keep each patch small and focused: the fewer lines we change in a Kamra file, the fewer conflicts.

## Backend problems

`compat.check` names the missing function or field. The fix is in `rates.py` or `gst.py`.
Never edit files in `apps/kamra`.
