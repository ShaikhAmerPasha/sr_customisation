# Phase 0 Audit: upstream Kamra 2.8.0 vs. spec

Checked against `apps/kamra` (branch `develop`, 2.8.0) on 2026-11-28.

## Environment
- Bench root: `/home/ameer/Desktop/kamra_fresh`, site `kamra.localhost`, web port 8003, start with `bench start`.
- SPA served at `/kamra/` (login at `/kamra/login`). `/` is the public booking page.
- Installed apps: frappe 16.61, payments, kamra 2.8.0, sr_continental_setup, sr_customisation 0.0.1 (empty skeleton).
- Kamra frontend is a compiled Vite SPA (`apps/kamra/frontend`, output `kamra/public/frontend`). Frontend changes must be made in the kamra fork.

## Feature audit

| Spec feature | Finding | Decision |
|---|---|---|
| Guest `phone_key` | `Guest.phone` has no index. `kamra.phone` already normalises to E.164 on create and `phone.matching()` matches several written forms. | Still build an indexed digits-only `phone_key`, but reuse `kamra.phone` for normalisation. Smaller than spec. |
| WhatsApp consent | `Guest.marketing_consent*` exist. | Reuse. Only default the checkbox in the UI. |
| Dirty-room check-in gate | `api.check_in` (api.py:4704) has no housekeeping check. Gap confirmed. | Build. Reuse `authz.verify_supervisor` (supervisor + their own cashier PIN) for override. |
| Auto-assign room setting | No such setting found. Only `Sellable Unit.is_auto_assignable`. The `feat/assign-room-setting` branch is not in this fork. | Check upstream remote before building. Likely build a small Property setting. |
| Floor rate | `Rate Guardrail` DocType exists (`room_type`, `floor_price`, `ceiling_price`, `days_of_week`). | Reuse it as the floor source. Build only the approval gate and Reservation fields. Do not create a floor field. |
| Rate Approver | Not present. `authz.verify_supervisor` and `is_supervisor` exist. | Possibly no new DocType: use role check plus supervisor PIN. Decide in Phase 1. |
| Complimentary tracking | Not present. | Build Reservation fields. |
| Card network / last 4 | Not present on `Folio Payment`. | Build. |
| Split payment | `CheckOutDialog` + `lib/splitPayment.ts`. | Reuse. |
| Proforma | `Proforma Folio` DocType exists (empty controller). | Inspect its use before building a print format. |
| Shift Note | `Shift Handover` DocType exists (shift, date, status, handed_over_to, cash fields, handover_notes). | Reuse. Likely no new DocType. |
| Desk Usage | `Cashier Session` + `Cashier Terminal` exist (cashier, terminal, opening float, counted cash). | Reuse. Likely no new DocType. |
| GSTIN | `Corporate Account.gstin` and `credit_allowed` exist. No Luhn, no lookup. `City Ledger Account` DocType exists. | Build validator, lookup and auto-link. |
| Compact reservation UI | `BookingDialog.tsx` 2661 lines, `CheckInDialog.tsx` 1335 lines. | Compact in place, new code under `frontend/src/ext/`. |

## Net effect on scope
Several spec items are already covered by upstream DocTypes (Rate Guardrail, Shift Handover, Cashier Session, Proforma Folio). Phase 1 shrinks to: `phone_key`, Reservation custom fields, card fields on Folio Payment, the check-in gate and the rate-approval validation.

## Baseline: New booking dialog (measured 2026-11-28)
The dialog is a right-side drawer with a quote panel. The form body is one scroll container (`overflow-y-auto px-6 py-5 md:px-8 md:py-6`).

| Window | Viewport | Visible body | Content height | Ratio |
|---|---|---|---|---|
| 1366x768 | 1366x625 | 542 px | 1641 px | 3.0x |
| 1920x1080 | 1920x937 | 854 px | 1605 px | 1.9x |

Target: content height <= visible height at both sizes. At 768p that means cutting about 70% of the height, so the plan is a 3-column grid, tighter padding and secondary fields in popovers.
The dialog has 35 interactive elements. Estimated fields on the form: guest, phone, others staying, room type, stay type, dates, nights, adults, children, arrival and departure time, extra guests, meal plan, rate plan, voucher and more below the fold.

## Open items
- Check-in dialog baseline: no arrivals exist today, so it needs a test reservation. Capture it at the start of Phase 3.
- Confirm `upstream` remote for `feat/assign-room-setting`, `feat/split-payment`, `feat/accounts-receivable`.
