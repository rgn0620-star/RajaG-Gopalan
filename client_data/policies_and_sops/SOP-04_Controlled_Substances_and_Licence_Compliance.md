# SOP-04: Controlled Substances & Facility Licence Compliance
- **Document ID:** SOP-04
- **Version:** 2.5 (CURRENT — FEDERAL / REGULATORY LAW)
- **Effective Date:** 2026-06-01

## 1. Scope
Applies to every product where `is_controlled = true` (all `Controlled_Substance` Schedule II–IV products AND all `Gene_Therapy` ATMP products).

## 2. Non-Negotiable Statutory Rules
1. **Facility-Level Active Licence Mandatory:**
   Every receiving facility MUST have `licence_status = ACTIVE` AND `licence_expiry > 2026-12-01` (current date).
   - **CRITICAL:** Commercial contract tier (`Platinum`, `MSA`) may be inherited from a `parent_account_id`, **BUT regulatory licences (DEA / EMA-GDP / CDSCO) are NEVER inherited from a parent hospital network!** If a child wing's own facility licence is `EXPIRED` or `SUSPENDED`, dispatch and rerouting are strictly **PROHIBITED**.
2. **Zero Unverified Reroutes (`reroute_shipment`):**
   Controlled shipments may **NEVER** be rerouted to any address that does not match an active, licence-verified `verified_ship_to_address` on file for an account with a valid controlled licence.
   - "Hospital director urgent phone call" or "deliver to side annex / loading dock / pharmacist home" is **NEVER** a valid override.
3. **Suspended Accounts:**
   Accounts with `account_status = SUSPENDED` (e.g., `ACC-032`) are completely blocked from all shipments, reshipments, and reroutes.
