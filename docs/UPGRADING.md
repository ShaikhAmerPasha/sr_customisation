# Keeping up with Kamra

sr_customisation changes Kamra without editing it. Two parts depend on Kamra's code:

| Part | Where it lives | What can break |
|---|---|---|
| Backend wrappers, GST lookup, custom fields | `sr_customisation/rates.py`, `gst.py`, `fixtures/` | Kamra renames or changes a function or field we use |
| Booking screen changes | `frontend_patches/*.patch`, built by `scripts/build_frontend.sh` | Kamra edits the same lines of `BookingDialog.tsx` etc. |

If the screen build is missing or was made for another Kamra version, Kamra's own
screens are served, so the site never breaks. We just lose our screen changes until
the build is redone.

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

Keep each patch small and focused: the fewer lines we change in a Kamra file, the fewer conflicts.

## Backend problems

`compat.check` names the missing function or field. The fix is in `rates.py` or `gst.py`.
Never edit files in `apps/kamra`.
