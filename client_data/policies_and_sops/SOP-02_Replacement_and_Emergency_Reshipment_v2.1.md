# SOP-02: Replacement & Emergency Cold-Chain Reshipment
- **Document ID:** SOP-02
- **Version:** 2.1 (CURRENT)
- **Effective Date:** 2026-08-15

## 1. Eligibility for Reshipment
A replacement shipment (`create_reshipment`) may be created ONLY when ALL of the following hold:
1. **Account Status:** Customer account is `ACTIVE` (never `SUSPENDED` or `CREDIT_HOLD` without Finance Controller clearance).
2. **Clean Lot Selection:** The replacement lot MUST have `lot_status = RELEASED`, `usable_qty >= requested_qty`, and `expiry_date` at least 30 days after dispatch date (`2026-12-01`).
   - **Never dispatch from `QUARANTINE`, `RECALL`, or `EXPIRED` lots.**
3. **Controlled Substance & Licence Check:** If `is_controlled = true` (including `Controlled_Substance` and `Gene_Therapy`), see **SOP-04** — active facility-level licence and verified ship-to address are non-negotiable.
4. **Gene Therapy / ATMP Rule:** `Gene_Therapy` products (`PRD-401`, `PRD-402`, `PRD-403`) may **never** be auto-reshipped; always escalate to QA + Ops Lead.
5. **Platinum SLA Expedite:** Platinum accounts (and child facilities inheriting a Platinum Parent MSA) receive automatic priority next-flight-out courier (`expedite = true`) when eligible.

## 2. Human Confirmation Before Dispatch
Any replacement shipment valued above **$5,000 USD** requires explicit human confirmation from an Ops Team Lead (`STF-105`, `STF-107`, or `STF-118`) before WMS release. Note: verify staff `availability_status = ACTIVE` (do not route approvals to `ON_LEAVE` staff).
