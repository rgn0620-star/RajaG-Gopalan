# SOP-07: Carrier SLA & Subrogation Claims
- **Document ID:** SOP-07
- **Version:** 2.0 (CURRENT)
- **Effective Date:** 2026-05-01

## 1. Carrier Delay & Damage Claims
- When a carrier (`FedEx-CustomCritical`, `UPS-Premier`, `DHL-Medical`, `BlueDart-Cold`, `WorldCourier`) causes a confirmed terminal temperature breach or physical crush damage on a shipment worth **> $5,000 USD**, Northstar opens a carrier insurance subrogation claim (`subrogation_open = true`).
- While `subrogation_open = true`, Finance locks standard customer credit memos so that insurer settlement and customer credit are reconciled together by `STF-117` (Omar Hassan, Carrier Claims Specialist).
- For Platinum accounts experiencing carrier transit delays (even with intact temperature), Ops may issue a proactive courtesy status update and monitor ETA without cancelling the shipment unless stability is breached.
