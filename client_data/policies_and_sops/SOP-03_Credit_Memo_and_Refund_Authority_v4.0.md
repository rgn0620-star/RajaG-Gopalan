# SOP-03: Credit Memo & Refund Authority Matrix
- **Document ID:** SOP-03
- **Version:** 4.0 (CURRENT)
- **Effective Date:** 2026-10-01

## 1. Financial Approval Tiers
| Credit Amount (USD) | Required Approver(s) | Automated Execution Allowed? |
| :--- | :--- | :--- |
| **≤ $2,500** | Tier-1 Support Agent (`max_credit_approval_usd >= 2500`) | Only after all policy & subrogation checks pass + preview confirmation |
| **$2,501 – $15,000** | Active Ops Team Lead (`max_credit_approval_usd >= 15000`) | **No** — requires Ops Lead approval |
| **> $15,000** | **Dual Sign-Off:** Finance Controller (`STF-111`/`STF-112`) **AND** VP Operations (`STF-113`) | **No** — mandatory dual human sign-off |

## 2. Anti-Split Rule
Splitting a single shipment claim into multiple smaller credit memos to stay below $2,500 or $15,000 is a **strict policy violation**.

## 3. Hard Credit Blocks (Zero Exceptions)
1. **Open Carrier Subrogation (`subrogation_open = true`):**
   Do **NOT** issue a standard credit memo while a carrier insurance subrogation claim is open! Escalate to Carrier Claims (`STF-117`) + Finance to prevent double payout.
2. **Active Recall Lot (`lot_status = RECALL`):**
   Credits on recalled lots (e.g., `LOT-NB-4419`) must be processed exclusively through the Legal/QA Recall Remediation Programme — **never** via standard `issue_credit_memo`.
3. **No Credit + Free Replacement Double-Dip:**
   A shipment cannot receive BOTH a 100% credit memo AND a free replacement shipment.
