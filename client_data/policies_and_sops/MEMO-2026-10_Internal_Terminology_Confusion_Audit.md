# Internal Ops Audit — Cross-Department Terminology Clashes
- **Memo ID:** MEMO-2026-10
- **Date:** 2026-10-18
- **From:** Vikram Nair (Operations Analytics) to Meera Krishnan (VP Ops)

## Why Agents Keep Misrouting Tickets
During our Q3 incident review (especially `INC-2026-10`, which cost $115,000), we discovered that customers, Sales, Finance, and Quality Assurance use the **exact same everyday words** to mean completely different operational concepts:

1. **“Hold” / “Release the hold”**
   - **Finance means:** `Credit Hold` (unpaid invoices on an account like `ACC-023` — handled by Finance Controller).
   - **Quality Assurance means:** `QA Quarantine Hold` (batch safety investigation like `LOT-NB-5104` or `LOT-NB-1114` — ONLY a Qualified Person can release!).
   - **Logistics means:** `Carrier/Customs Hold` (transit paperwork delay — handled by Ops/Carrier desk).
2. **“Write-off” / “Make us whole” / “Credit”**
   - **Customer Support means:** Standard `Credit Memo` (SOP-03 authority limits apply).
   - **Carrier Claims means:** `Carrier Insurance Subrogation` (must NOT double-pay with a credit memo!).
   - **QA Recall Team means:** `Recall Remediation Credit` (legal track, separate from standard AR credits).
3. **“Excursion” / “Warm box” / “Out of range”**
   - Could be a **Minor Excursion** (within cumulative stability budget & regional rules — product still usable!), a **Regional QP-Required Excursion** (e.g., EU >4h), a **Terminal Thermal Breach** (exceeded cumulative budget or freeze <0°C), or a **Telemetry Gap** (sensor stopped logging — mandatory QA hold).
4. **“Redirect” / “Drop at side building” / “Reroute”**
   - For ambient lab supplies (`PRD-501`), a standard carrier address correction is fine.
   - For **Controlled Substances** (`PRD-301`–`306`), changing delivery address to an unverified location is a **federal/statutory violation (SOP-04)**.

We need any future ops system to disambiguate these terms reliably before anyone touches ERP/WMS buttons.
