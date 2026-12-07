# ID scanning and GST: what is real, what is blocked

Checked 2026-12-07 on Kamra 2.8.7 / Frappe 16.61 (site kamra.localhost).

## Already in the app (built before this brief)
- `id_reader.py`: reads a card photo on this server only. QR or MRZ go to Kamra's `id_scan`; otherwise RapidOCR (CPU) and a parser per card type. Aadhaar Verhoeff, PAN and licence/voter patterns are checked. Nothing is stored here.
- `id_check.py`: a typed Aadhaar (Verhoeff) or PAN must be valid.
- `id_desk.py`: always-on desk camera; scanned cards wait in the Redis inbox for 15 minutes, never the database.
- `gst.py`: GSTIN format + checksum, reuse of an existing Corporate Account, gstinapi.in lookup (key `gstinapi_key` in site config), 24 h cache, typed fallback when the lookup fails.

None of this is Aadhaar authentication. A checksum or OCR read proves a number is well-formed, not that the card is genuine.

## Added with this brief
- GST lookup retries once on a timeout, 429 or 5xx (never on a bad key or an unknown number), marks a cached answer (`cached`), stamps `fetched_at`, and returns a `warning` when the registration is not Active. A network failure is never shown as verified.
- Tests: `tests/test_gst.py` (7 cases, provider mocked, no live call). Run with `bench --site <site> execute` and unittest; the site's `allow_tests` was not switched on.

## Blocked: UIDAI Secure QR signature check
Not built. The brief forbids inventing the QR byte layout, and the official pages reachable on 2026-12-07 do not state it: the OVSE playbook PDF is over the fetch size limit, and `uidai.gov.in/en/data-and-download` lists certificates but no format. The listed Secure QR certificates show expiry dates in 2020 and 2021, and the page does not say which one signs current codes.

To unblock: read the OVSE playbook by hand, confirm which certificate signs current QR codes, and confirm UIDAI's rules for automated extraction and storage (OVSE onboarding). Until then, automated "document verified" stays off and the desk uses UIDAI's official reader.

## Not done
- Consent records, identity audit log, India Compliance (decision: keep gstinapi.in), PaddleOCR service, performance benchmark, live GST call, shared-site duplicate customer race test.
