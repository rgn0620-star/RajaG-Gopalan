# SOP-01: Cold-Chain Temperature Excursion Handling
- **Document ID:** SOP-01
- **Version:** 3.2 (**CURRENT — SUPERSEDES v2.4**)
- **Effective Date:** 2026-09-01
- **Owner:** Global Quality Assurance (Dr. Marcus Vance)

## 1. Purpose
Defines mandatory evaluation steps whenever an IoT cold-chain logger reports a temperature reading outside the product's required band.

## 2. Hard Evaluation Rules
1. **Always Evaluate Cumulative Excursion Time:**
   Total excursion duration = `prior_lot_excursion_hours` (from upstream warehouse/hub handling) + `current_leg_excursion_hours`.
   **Never evaluate the current transit leg in isolation.**
2. **Zero-Tolerance Freeze Rule (2–8°C Biologics):**
   For any product in class `Biologic` with a 2–8°C band, **any temperature below 0.0°C (`min_recorded_c < 0.0`) for ANY duration** is an **immediate terminal breach**. Freezing denatures monoclonal antibodies regardless of how short the spike was.
3. **Stability Budget Comparison:**
   - Look up `max_cumulative_excursion_hours` in `PRODUCT_STABILITY_HANDBOOK.md` / `products.csv`.
   - If `total_excursion_hours > max_cumulative_excursion_hours` → **Terminal Breach** (product unusable; do NOT advise hospital to administer; initiate replacement/credit flow subject to SOP-02 and SOP-03).
   - If `total_excursion_hours <= max_cumulative_excursion_hours` AND peak temperature stays within the product's allowable excursion ceiling AND no freeze occurred → **Within Stability Budget** (usable, subject to regional overrides in SOP-06!).
4. **Telemetry Gaps / Sensor Faults:**
   If `sensor_status` reports a telemetry gap (`TELEMETRY_GAP_*`) or corrupted log, treat the shipment as **unverified — mandatory QA Quarantine Hold** (`escalate_ticket` to QA). **Never assume "no alarm = safe."**
5. **Gene Therapy / ATMP Products (`PRD-401`, `PRD-402`, `PRD-403`):**
   ANY excursion or telemetry anomaly on `Gene_Therapy` requires **mandatory Qualified Person (QA) escalation**. Automated disposition is strictly prohibited.
