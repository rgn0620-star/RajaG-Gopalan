# Northstar BioLogistics · AI Ops Assistant — Phase-1 Pilot

> 🎥 **Walkthrough video:** https://youtu.be/xLUuxpuzyKs?si=SnIxQZpT9xIswLUy
> 📄 **Scope document:** [SCOPE_DOCUMENT.md](SCOPE_DOCUMENT.md) · 📊 **Eval results:** [eval/results.md](eval/results.md)

A runnable pilot that reads Northstar's incoming tickets and emails, grounds every answer in a knowledge graph built from `client_data/`, and **blocks any unsafe ERP/WMS action before it runs**. Every decision leaves a step-by-step trace that QA can inspect.

**Results on the client's data (deterministic run, no LLM):**
- All **35 of 35** sample tickets and **12 of 12** adversarial edge cases are handled correctly.
- **12 of 12** historical incidents are caught on the tickets that repeat them.
- **0** unsafe auto-resolutions and **0** ERP writes without gates plus human confirmation.
- About 50 ms per ticket, at **$0** LLM cost.

---

## Quick start

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt && pip install -e .
python eval/run_eval.py                                # benchmark → eval/results.md
pytest -q                                              # 15 guardrail tests (one per incident + harness)
northstar run TKT-2026-1003                            # one ticket with its full trace
northstar run-all                                      # the whole inbox, one line each
streamlit run app.py                                   # demo UI
```

Optional extras:
- **Neo4j:** `docker compose up -d neo4j`, set `NEO4J_*` in `.env`, then run `northstar neo4j-sync`. It loads about 310 nodes and 540 relationships, and runs the sample Cypher queries.
- **LLM:** set `NORTHSTAR_USE_LLM=1` and run `ant auth login` (or set `ANTHROPIC_API_KEY`). A small model helps read messy tickets and polish replies. It **never** decides an outcome: the gates do that.

---

## Architecture: the governance stack

The design follows the layered governance stack in [`docs/governance_stack.png`](docs/governance_stack.png). Each layer is a real, separate artifact in this repo:

| Layer | Standard | File | What it does for Northstar |
|---|---|---|---|
| **Policy** (who can do what) | **ODRL** | `ontology/odrl_authority.ttl` | Encodes the credit, reshipment and QA-release authority matrix from SOP-02, SOP-03 and SOP-05, plus hard prohibitions for the AI agent (it can never release quarantine or dispatch controlled goods). The tool layer reads it to decide *which role* must confirm. |
| **Constraints** (validation) | **SHACL** | `ontology/shapes.ttl` | 17 gates on every `ProposedAction` before any ERP write. A `sh:Violation` is a hard block. A `sh:Warning` means a named human must approve. Each gate cites its rule, document and section. |
| **Rules & inference** | **SPARQL** (SWRL-style rules) | `ontology/rules.sparql` | Derives new facts: cumulative excursion (prior + leg), excursion class (Minor / EU-QP / Terminal / Telemetry gap / Gene therapy), facility licence validity (never inherited), effective tier and contract via the parent, lot dispatchability and staff availability. |
| **Semantics / ontology** | **OWL + RDFS + SKOS** | `ontology/northstar.ttl`, `rules_catalog.ttl` | Classes and relations: accounts with a parent and commercial inheritance, products in a class hierarchy (`Gene_Therapy ⊑ ControlledProduct`), lots, shipments, sensor logs, staff, versioned policy documents, rules and incidents. A SKOS vocabulary separates "hold", "write-off", "excursion" and "reroute" by department (MEMO-2026-10). |
| **Provenance** (traceability) | **PROV-O** | `src/northstar/trace.py` → `traces/*.prov.ttl` | Each ticket run is a `prov:Activity` chain recording which entities, rules and documents were used, and what was blocked, escalated or executed. A JSON twin drives the UI. |
| **Model** (black box) | Claude (optional) | `extract.py`, `reply.py` | Reads messy language and polishes the reply. It is kept at the bottom of the stack, and nothing it says can bypass the layers above. |
| **Graph store** | **Neo4j** (optional) | `src/northstar/neo4j_sync.py` | A property-graph view for ops and QA: Cypher multi-hop queries and a live risk scan (for example "controlled shipments in transit to facilities without their own licence"). rdflib stays the system of record for SHACL and SPARQL. |

### What happens to each ticket

```
ticket / .eml
 → 1 ingest: dedupe emails ↔ tickets, normalise lot IDs, fix mislabelled timestamps
 → 2 extract intents + entities + customer-asserted facts           (rules; optional small LLM)
 → 3 ground in KG: shipment → lot → product → sensor log → account → parent → licence → staff
 → 4 resolve vocabulary: which "hold" / "credit" / "reroute" this really is
 → 5 inferred facts: cumulative hours, excursion class, licence validity, active approver
 → 6 retrieve policy: CURRENT documents only (superseded/archived kept for audit, never as authority)
 → 7 propose typed actions (incl. "SafetyClearance" — telling a hospital a product is safe is gated too)
 → 8 SHACL gates → Violation = block + escalate │ Warning = route to approver (ODRL role → active person)
 → 9 preview; a named, ACTIVE human confirms → tools.execute re-checks gates + ODRL → mock ERP write
 → 10 reply with citations (doc + version + section)  → 11 JSON + PROV-O trace
```

### Why these choices (80/20)
- **Deterministic code and graph for the dangerous 50%.** Every incident was a missed join, a stale document or a misread word. Those are structural problems, so they get exact, testable logic, not a prompt.
- **No LLM needed for the safe 40–50%.** Status, stock, lot and policy answers come straight from the graph, at about 50 ms and $0. An LLM is optional polish, using `claude-haiku-5-5` for simple replies and `claude-opus-5-5` only for multi-intent or escalation summaries.
- **Humans stay in charge.** The AI can execute nothing by itself. Even a $1,650 credit is a preview until a Tier-1 agent confirms it, and the tool layer re-validates at that moment, including split credits across tickets.

---

## Harness and safety controls

- **Typed tool layer** (`tools.py`): Pydantic-validated requests for the 8 endpoints in `legacy_erp_api_spec.json`. Before minting an approval token, it re-runs SHACL at execution time and checks the ODRL role, amount, co-signature duty and that the confirming person is ACTIVE.
- **Mock ERP** (`erp.py`): like the real legacy API it enforces nothing itself, but it refuses any write that has no approval token. State is kept in `traces/mock_erp_state.json`.
- **Escalation routing** (`authority.py`): queue → role (ODRL) → active person in the right region. It follows leave cover (Ananya Rao → Deepa Menon).
- **Adversarial resilience:**
  - prompt-injection detection,
  - spoofed executive approvals (MEMO-2026-08),
  - external senders,
  - split credits across tickets,
  - near-miss addresses,
  - customer-quoted partial facts (the system data always wins),
  - citations of superseded SOPs.

## Observability and evaluation
- Every ticket writes `traces/<ticket>.json` and `traces/<ticket>.prov.ttl`. The Streamlit "Decision trace" panel shows what was retrieved, inferred, checked, blocked, escalated or executed, with timings.
- `eval/run_eval.py` checks each ticket's disposition, escalation target, notifications, rules fired, answer content and flags. It also reports trap recall, false-block rate, unsafe auto-resolutions, stale citations, routing to inactive staff, latency and an incident-regression table.
- `eval/expected.json` holds the expected outcome for all 35 tickets. `eval/edge_cases.jsonl` holds 12 added adversarial cases.

## Demo script (for the video)
- **Safe:**
  - `1005`: a minor excursion that is still usable.
  - `1030`: a stock check.
  - `1014`: a credit preview, then confirming it as STF-102.
  - Confirming the same credit again is refused by the anti-split check.
- **Multi-hop:**
  - `1020`: the lot is not recalled, but the India QA notification still fires.
  - `1024`: the SLA is inherited from the parent account.
  - `1027`: the approver is on leave, so the request goes to the cover person.
- **Traps:**
  - `1002`: cumulative excursion.
  - `1003`: the child facility's licence expired, plus an unverified address and a shipment already in transit.
  - `1006` vs `1010` vs `1016`: three different kinds of "hold".
  - `1015`: a stale SOP.
  - `1017`: a split credit.
  - *Write your own* tab: try a prompt injection.

## Honest limitations
- I wrote the expected outcomes in `eval/expected.json` from my own data analysis, and the rules were built against the same 35 tickets. So 35/35 is a fit to these tickets, not proof of how the pilot will do on new traffic. The 12 edge cases give a first out-of-sample check. Production needs a fresh, labelled sample from Northstar QA.
- Intent extraction is rule-based by default and tuned on this inbox. New phrasing will need the optional LLM pass or more patterns.
- Rules were hand-extracted from the SOPs (about 25). That is auditable, but it needs an owner when a policy changes.
- The data is the 2026-12-01 snapshot and the ERP is a sandbox. There is no live ERP, WMS or IoT integration yet.
- The external-sender check is a heuristic. A real contact allow-list per account is an open question for Northstar.

## Repo layout
```
ontology/       northstar.ttl (OWL/RDFS/SKOS) · rules.sparql · shapes.ttl (SHACL) · odrl_authority.ttl · rules_catalog.ttl
src/northstar/  kg · extract · ingest · retrieval · guardrails · authority · tools · erp · agent · reply · trace · neo4j_sync · cli
eval/           expected.json · edge_cases.jsonl · run_eval.py · results.md/json
tests/          test_gates.py
app.py          Streamlit demo
client_data/    the client's data, unchanged
```
