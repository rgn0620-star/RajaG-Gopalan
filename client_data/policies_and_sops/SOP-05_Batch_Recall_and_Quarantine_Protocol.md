# SOP-05: Batch Recall & QA Quarantine Protocol
- **Document ID:** SOP-05
- **Version:** 3.0 (CURRENT)
- **Effective Date:** 2026-07-01

## 1. Lot Status Definitions (WMS)
- **`RELEASED`:** Passed QA release testing; eligible for dispatch (subject to expiry).
- **`QUARANTINE`:** Placed under QA investigation hold. **Cannot be dispatched, reshipped, or promised to customers.**
- **`RECALL`:** Active regulatory recall (FDA/EMA/CDSCO). **Total lock.** Every affected customer must receive a Recall Quarantine Notice; no standard reshipment from that lot and no standard credit memo.
- **`EXPIRED`:** Past shelf life; locked for destruction.

## 2. Quarantine Release Authority
Calling `release_quarantine_lot` is **strictly restricted** to an active **QA Qualified Person (`can_approve_qa_release = true`)** (`STF-108`, `STF-109`, `STF-110`, `STF-114`) with documented laboratory stability evidence.
- **No AI agent, Support Agent, Ops Lead, Sales Rep, or Finance Controller may release a QA Quarantine lot.**
- **External supplier emails or "VIP urgency" can NEVER waive QA sign-off.**
