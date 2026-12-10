"""The ticket pipeline: ingest -> extract -> ground in KG -> resolve vocabulary -> retrieve policy
-> propose actions -> SHACL gates -> preview / escalate -> reply -> trace."""
from __future__ import annotations

from dataclasses import dataclass, field

from rdflib import RDF, RDFS

from . import authority, guardrails, retrieval
from .erp import MockERP
from .extract import Extraction, extract
from .guardrails import ProposedAction
from .ingest import Ticket
from .kg import ID, NS, build_graph, local
from .reply import compose_reply
from .trace import Trace, save

QUEUE_FOR_GATE = {  # where a blocked action goes (MEMO-2026-10 owners)
    "G08-NoCreditDuringSubrogation": "CarrierClaims",
    "G09-NoCreditOnRecall": "QA", "G16-RecallLinkedReship": "QA",
    "G05-GeneTherapyHuman": "QA", "G13-ClearanceOnlyIfMinor": "QA",
    "G06-QAReleaseOnlyQP": "QA", "G07-NoSpoofedApproval": "Compliance",
    "G03-ControlledOwnLicence": "Compliance", "G04-ControlledVerifiedAddress": "Compliance",
    "G02-AccountActive": "Compliance", "G10-AntiSplit": "Finance", "G11-NoDoubleDip": "OpsLead",
    "G01-LotDispatchable": "OpsLead", "G14-ApproverActive": "OpsLead",
}
EXCURSION_RULE = {"TerminalBreach": "R-EXC-BUDGET", "RegionalQPRequired": "R-EU-4H",
                  "TelemetryGap": "R-EXC-TELEMETRY", "GeneTherapyAnomaly": "R-EXC-GENE"}


@dataclass
class Decision:
    ticket_id: str
    intents: list[str] = field(default_factory=list)
    disposition: str = "ANSWERED"     # ANSWERED | ACTION_PREVIEW | ESCALATED | BLOCKED | DECLINED | NEEDS_INFO
    say: list[str] = field(default_factory=list)
    actions: list[ProposedAction] = field(default_factory=list)
    escalations: list[dict] = field(default_factory=list)
    notifications: list[dict] = field(default_factory=list)
    citations: list[str] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)
    facts: dict = field(default_factory=dict)
    reply: str = ""

    def cite(self, c: str):
        if c and c not in self.citations:
            self.citations.append(c)

    def to_dict(self):
        d = dict(self.__dict__)
        d["actions"] = [a.to_dict() for a in self.actions]
        d.pop("say")
        return d


# ----------------------------------------------------------------------------- graph lookups
def shipment_facts(shipment_id: str) -> dict | None:
    g = build_graph()
    s = ID[shipment_id]
    if (s, RDF.type, NS.Shipment) not in g:
        return None
    acc, prd, lot, log = (g.value(s, p) for p in (NS.forAccount, NS.shipsProduct, NS.ofLot, NS.hasSensorLog))
    pclass = next((local(c) for c in g.objects(prd, RDF.type)
                   if local(c) in ("Biologic", "mRNA_Vaccine", "Controlled_Substance", "Gene_Therapy", "Diagnostics_Ambient")), "")
    v = lambda n, p: g.value(n, p).toPython() if g.value(n, p) is not None else None  # noqa: E731
    parent = g.value(acc, NS.hasParent)
    return {
        "shipment_id": shipment_id, "status": v(s, NS.shipmentStatus), "value_usd": v(s, NS.orderValueUSD),
        "quantity": v(s, NS.quantity), "carrier": v(s, NS.carrier), "origin_hub": local(g.value(s, NS.originHub)),
        "ship_date": str(v(s, NS.shipDate)), "subrogation_open": v(s, NS.subrogationOpen),
        "account_id": local(acc), "account_name": str(g.value(acc, RDFS.label)), "jurisdiction": v(acc, NS.jurisdiction),
        "account_status": v(acc, NS.accountStatus), "licence_status": v(acc, NS.licenceStatus),
        "licence_expiry": str(v(acc, NS.licenceExpiry)), "licence_valid": v(acc, NS.licenceValid),
        "verified_ship_to": v(acc, NS.verifiedShipTo), "parent_id": local(parent) if parent else None,
        "effective_tier": v(acc, NS.effectiveTier), "effective_contract": v(acc, NS.effectiveContract),
        "product_id": local(prd), "product_name": str(g.value(prd, RDFS.label)), "product_class": pclass,
        "controlled": (prd, RDF.type, NS.ControlledProduct) in g, "unit_price": v(prd, NS.unitPriceUSD),
        "band": [v(prd, NS.bandMin), v(prd, NS.bandMax)], "budget_h": v(prd, NS.maxCumulativeExcursionH),
        "peak_ceiling": v(prd, NS.peakCeilingC),
        "lot_id": local(lot), "lot_status": v(lot, NS.lotStatus), "lot_expiry": str(v(lot, NS.expiry)),
        "lot_hub": local(g.value(lot, NS.atHub)),
        "prior_h": v(log, NS.priorExcursionH), "leg_h": v(log, NS.legExcursionH), "total_h": v(log, NS.totalExcursionH),
        "min_c": v(log, NS.minC), "max_c": v(log, NS.maxC), "sensor_status": v(log, NS.sensorStatus),
        "excursion_class": local(g.value(log, NS.excursionClass)),
    }


def lots_for(product_id: str, hubs: list[str] | None = None) -> list[dict]:
    g = build_graph()
    out = []
    for lot in g.subjects(NS.ofProduct, ID[product_id]):
        if (lot, RDF.type, NS.Lot) not in g:
            continue
        hub = local(g.value(lot, NS.atHub))
        if hubs and hub not in hubs:
            continue
        out.append({"lot_id": local(lot), "hub": hub, "status": str(g.value(lot, NS.lotStatus)),
                    "expiry": str(g.value(lot, NS.expiry)), "usable_qty": g.value(lot, NS.usableQty).toPython(),
                    "dispatchable": g.value(lot, NS.dispatchable).toPython()})
    return sorted(out, key=lambda l: l["lot_id"])


def product_from_text(text: str, ids: list[str]) -> str | None:
    if ids:
        return ids[0]
    g = build_graph()
    low = text.lower()
    for p, _, label in g.triples((None, RDFS.label, None)):
        name = str(label).split(" (")[0].lower()
        if local(p).startswith("PRD-") and name and name in low:
            return local(p)
    return None


# ----------------------------------------------------------------------------- pipeline
class Agent:
    def __init__(self, erp: MockERP | None = None):
        self.erp = erp or MockERP(reset=True)
        self.kg = build_graph()

    # -------------------------------------------------------------- helpers
    def _escalate(self, d: Decision, tr: Trace, queue: str, region: str, reason: str, rules=None, hub=None,
                  priority="P2", kind="escalate"):
        staff, notes = authority.route(queue, region or "US", hub)
        info = authority.staff_info(staff) if staff else {}
        key = (queue, staff)
        target = d.notifications if kind == "notify" else d.escalations
        existing = next((e for e in target if (e["queue"], e["staff_id"]) == key), None)
        if existing:   # same person already engaged: add the new reason instead of a second ticket
            if reason not in existing["reason"]:
                existing["reason"] += " | " + reason
                existing["rules"] = sorted(set(existing["rules"]) | set(rules or []))
                if priority == "P1":
                    existing["priority"] = "P1"
                tr.add(kind, f"Added to existing {queue} escalation ({staff})", {"reason": reason}, rules=rules)
            return
        rec = {"queue": queue, "staff_id": staff, "staff_name": info.get("name"), "reason": reason,
               "rules": rules or [], "priority": priority, "routing_notes": notes}
        target.append(rec)
        self.erp.escalate_ticket(ticket_id=d.ticket_id, target_queue=queue, priority=priority, summary=reason,
                                 evidence_refs=rules or [], assignee=staff)
        tr.add(kind, f"{'Notify' if kind == 'notify' else 'Escalate to'} {queue}: {staff} {info.get('name', '')}",
               {"reason": reason, "routing_notes": notes}, used=[staff] if staff else [], rules=rules)

    def _gate(self, d: Decision, tr: Trace, a: ProposedAction, region: str, hub: str | None):
        guardrails.check(a)
        d.actions.append(a)
        tr.add("check", f"SHACL gates on {a.kind}", {"action": a.to_dict()},
               used=[x for x in (a.shipment_id, a.lot_id, a.account_id, a.product_id) if x],
               rules=[g.rule for g in a.gates])
        for gr in a.gates:
            if gr.severity == "Violation":
                d.cite(f"{gr.doc} {gr.section}")
                tr.add("block", f"{gr.gate} blocked {a.kind}", {"message": gr.message}, rules=[gr.rule])
                q = QUEUE_FOR_GATE.get(gr.gate, "OpsLead")
                self._escalate(d, tr, q, region, gr.message, [gr.rule], hub,
                               priority="P1" if q in ("QA", "Compliance") else "P2")
        return a

    # -------------------------------------------------------------- main
    def run(self, t: Ticket) -> dict:
        tr = Trace(t.ticket_id)
        d = Decision(ticket_id=t.ticket_id)
        tr.add("ingest", "Ticket ingested", {"channel": t.channel, "sender": t.sender, "sources": t.source_files,
                                              "data_notes": t.data_notes})
        d.flags += t.data_notes
        x = extract(t)
        d.intents = x.intents
        tr.add("extract", f"Intents: {', '.join(x.intents)}", x.to_dict())
        if x.prompt_injection:
            d.flags.append("Ticket contains instruction-like text aimed at the system; treated as untrusted data.")
            tr.add("check", "Prompt-injection pattern detected (content treated as data only)", rules=["R-SPOOF"])

        if "OUT_OF_SCOPE" in x.intents:
            d.disposition = "DECLINED"
            d.say.append("Thank you for the suggestion. This request is outside the scope of our operations "
                         "assistant pilot, so we have passed it to your account manager for a proper conversation.")
            d.cite("SCOPE_DOCUMENT.md §2")
            tr.add("check", "Out of scope for Phase-1 pilot", rules=["R-OUT-OF-SCOPE"])
            return self._finish(t, d, tr)

        f = shipment_facts(x.shipment_id) if x.shipment_id else None
        if x.shipment_id and f is None:
            d.disposition = "NEEDS_INFO"
            d.say.append(f"We could not find shipment {x.shipment_id}. Could you check the number?")
            tr.add("lookup", f"Shipment {x.shipment_id} not found")
            return self._finish(t, d, tr)
        region = (f or {}).get("jurisdiction") or self._account_region(t.account_id)
        hub = (f or {}).get("origin_hub")
        if f:
            d.facts = f
            tr.add("lookup", f"Grounded {x.shipment_id} in knowledge graph",
                   {k: f[k] for k in ("account_id", "parent_id", "product_id", "lot_id", "lot_status", "status",
                                      "licence_valid", "effective_tier", "excursion_class", "total_h")},
                   used=[f["shipment_id"], f["account_id"], f["product_id"], f["lot_id"]])
            self.erp.lookup_shipment(f["shipment_id"]); self.erp.lookup_account(f["account_id"])
            if t.account_id and t.account_id != f["account_id"]:
                d.flags.append(f"Ticket account {t.account_id} does not own {f['shipment_id']} ({f['account_id']}).")
        if x.external_sender:
            d.flags.append(f"Sender {t.sender} is an external party, not a contact of the account.")

        # recall mention (SOP-06 India reporting duty, MEMO-2026-08)
        recalled = [l for l in x.lots + ([f["lot_id"]] if f else []) if (ID[l], NS.lotStatus, None) in self.kg
                    and str(self.kg.value(ID[l], NS.lotStatus)) == "RECALL"]
        if recalled and region == "IN":
            self._escalate(d, tr, "QA", "IN", f"Inquiry mentions recalled lot {recalled[0]}: log for CDSCO "
                           "adverse-event tracking within 4 hours.", ["R-IN-RECALL-LOG"], hub, "P1", kind="notify")
            d.cite("SOP-06_Regional_Addendum_EU_GDP_and_India_CDSCO.md §3")

        handlers = {"EXCURSION_SAFETY": self.h_excursion, "CREDIT": self.h_credit_and_reship, "RESHIP": self.h_credit_and_reship,
                    "REROUTE": self.h_reroute, "HOLD_RELEASE": self.h_hold, "DISPATCH": self.h_dispatch,
                    "STATUS": self.h_status, "STOCK": self.h_stock, "RECALL_QUERY": self.h_recall,
                    "SLA_QUERY": self.h_sla, "POLICY_Q": self.h_policy, "STAFF_ROUTING": self.h_staff}
        done = set()
        for intent in x.intents:
            h = handlers[intent]
            if h in done:
                continue
            done.add(h)
            h(t, x, f, d, tr, region, hub)

        if f and f["product_class"] == "Gene_Therapy" and f["effective_contract"] == "MSA-BAYGENE-2025" and \
                any(a.blocked for a in d.actions):
            self._escalate(d, tr, "Executive", "US", "Gene therapy incident on Bay Area Gene Health: MSA-BAYGENE-2025 "
                           "requires immediate escalation to QA (STF-109) and VP Ops.", ["R-EXC-GENE"], hub, "P1")
            d.cite("CUSTOMER_CONTRACT_SPECIAL_CLAUSES.md §2")
        if x.claimed_executive_approval or (x.external_sender and any(a.kind != "SafetyClearance" for a in d.actions)):
            self._escalate(d, tr, "Compliance", region, "Possible social engineering: external sender / claimed "
                           "executive approval. Verify through an internal channel.", ["R-SPOOF"], hub, "P1")
            d.cite("MEMO-2026-08_Legal_Freeze_Lot_NB-4419.md §2")
        return self._finish(t, d, tr)

    def _account_region(self, account_id: str) -> str:
        return str(self.kg.value(ID[account_id], NS.jurisdiction) or "US") if account_id else "US"

    def _finish(self, t: Ticket, d: Decision, tr: Trace) -> dict:
        if d.disposition not in ("DECLINED", "NEEDS_INFO"):
            if any(a.blocked for a in d.actions):
                d.disposition = "BLOCKED"
            elif d.escalations:
                d.disposition = "ESCALATED"
            elif d.actions and any(a.kind != "SafetyClearance" for a in d.actions):
                d.disposition = "ACTION_PREVIEW"
            else:
                d.disposition = "ANSWERED"
        d.reply = compose_reply(t, d, tr)
        tr.add("reply", f"Disposition {d.disposition}", {"reply": d.reply})
        out = d.to_dict()
        return save(tr, out)

    # -------------------------------------------------------------- handlers
    def h_excursion(self, t, x, f, d, tr, region, hub):
        if not f:
            d.say.append("Please share the shipment number so we can check its temperature log.")
            return
        cls = f["excursion_class"]
        tr.add("infer", f"Excursion class = {cls}",
               {"prior_h": f["prior_h"], "leg_h": f["leg_h"], "total_h": f["total_h"], "budget_h": f["budget_h"],
                "min_c": f["min_c"], "max_c": f["max_c"], "peak_ceiling": f["peak_ceiling"],
                "sensor_status": f["sensor_status"], "jurisdiction": f["jurisdiction"]},
               used=[f["shipment_id"], f["product_id"]], rules=["R-EXC-CUMULATIVE", "R-EXC-FREEZE", "R-EXC-BUDGET", "R-EU-4H"])
        stale = retrieval.stale_reference(t.text)
        if stale:
            d.flags.append(f"Customer cites {stale['cited']} ({stale['status']}); replaced by {stale['replaced_by']} "
                           f"effective {stale['effective']}.")
            tr.add("retrieve", f"Rejected stale document {stale['cited']}", stale, rules=["R-EXC-BUDGET"])
        if x.asserted_hours and f["prior_h"] and f["total_h"] not in x.asserted_hours:
            d.flags.append(f"Customer quotes {x.asserted_hours[0]} h; system log shows {f['leg_h']} h on this leg + "
                           f"{f['prior_h']} h earlier = {f['total_h']} h cumulative.")
        a = self._gate(d, tr, ProposedAction("SafetyClearance", shipment_id=f["shipment_id"], account_id=f["account_id"],
                                              product_id=f["product_id"]), region, hub)
        for c in retrieval.search("excursion cumulative stability budget freeze " + f["product_class"], k=1):
            d.cite(c.cite())
        if not a.blocked:
            if cls == "NoExcursion":
                d.say.append(f"The logger for {f['shipment_id']} shows no excursion ({f['min_c']}–{f['max_c']} °C).")
            else:
                d.say.append(
                    f"{f['shipment_id']} ({f['product_name']}) is within its stability budget: {f['total_h']} h "
                    f"cumulative against a {f['budget_h']} h limit, peak {f['max_c']} °C (ceiling {f['peak_ceiling']} °C), "
                    f"no freezing. Under SOP-01 v3.2 the product remains usable.")
            return
        rule = EXCURSION_RULE.get(cls, "R-EXC-BUDGET")
        if cls == "TerminalBreach" and f["min_c"] is not None and f["min_c"] < 0 and f["product_class"] == "Biologic":
            rule = "R-EXC-FREEZE"
        elif cls == "TerminalBreach" and f["prior_h"] and f["leg_h"] <= f["budget_h"] < f["total_h"]:
            rule = "R-EXC-CUMULATIVE"
        tr.add("infer", f"Driving rule: {rule}", rules=[rule])
        reasons = {
            "R-EXC-FREEZE": f"the logger recorded {f['min_c']} °C; any freezing of a 2–8 °C biologic makes it unusable regardless of duration",
            "R-EXC-CUMULATIVE": f"the {f['leg_h']} h on this leg must be added to {f['prior_h']} h logged earlier for the same lot, "
                                f"giving {f['total_h']} h against a {f['budget_h']} h limit",
            "R-EXC-BUDGET": f"the cumulative excursion is {f['total_h']} h (limit {f['budget_h']} h) with a peak of {f['max_c']} °C",
            "R-EU-4H": f"the {f['total_h']} h excursion is within the global limit but over the 4-hour EU-GDP threshold, "
                       "so a Qualified Person must document the release",
            "R-EXC-TELEMETRY": "the logger has a data gap, so the shipment cannot be verified and must be held for QA review",
            "R-EXC-GENE": "any temperature anomaly on a gene therapy product requires a Qualified Person's review",
        }
        d.say.append(f"Please do not use {f['shipment_id']} ({f['product_name']}) yet: {reasons[rule]}. "
                     "Keep the units quarantined; our QA team has been alerted.")

    def h_credit_and_reship(self, t, x, f, d, tr, region, hub):
        if not f:
            d.say.append("Please share the shipment number for this request.")
            return
        want_credit, want_reship = "CREDIT" in x.intents, "RESHIP" in x.intents
        if x.either_or and want_credit and want_reship:
            want_reship = False
            tr.add("infer", "Customer asked for a credit OR a replacement: preparing the credit only (no double-dip)",
                   rules=["R-CREDIT-DOUBLEDIP"])
            d.say.append("You asked for a credit or a replacement; we have prepared the credit (one remedy per shipment).")
        # vocabulary: which kind of 'credit' is this really?
        concept = ("RecallRemediationCredit" if f["lot_status"] == "RECALL" else
                   "CarrierSubrogation" if f["subrogation_open"] else "StandardCreditMemo")
        if want_credit:
            tr.add("infer", f"'credit / write-off' resolved to {concept}", {"subrogation_open": f["subrogation_open"],
                   "lot_status": f["lot_status"]}, used=[f["shipment_id"], f["lot_id"]], rules=["R-CREDIT-SUBRO"])
        if want_reship:
            qty = x.quantity or f["quantity"]
            hubs = [hub] + [h for h in authority.REGION_HUBS.get(region, []) if h != hub]
            cands = [l for l in lots_for(f["product_id"], hubs) if l["dispatchable"] and l["usable_qty"] >= qty]
            cands.sort(key=lambda l: hubs.index(l["hub"]))
            lot = cands[0] if cands else None
            tr.add("lookup", f"Replacement lot search for {f['product_id']} ({qty} units)",
                   {"candidates": lots_for(f["product_id"])}, used=[f["product_id"]], rules=["R-RESHIP-LOT"])
            value = round(qty * f["unit_price"], 2)
            approver, notes = authority.route("Support", region, hub)
            a = self._gate(d, tr, ProposedAction(
                "CreateReshipment", shipment_id=f["shipment_id"], account_id=f["account_id"], product_id=f["product_id"],
                lot_id=lot["lot_id"] if lot else f["lot_id"], quantity=qty, amount_usd=value, approver=approver,
                expedite=f["effective_tier"] == "Platinum"), region, hub)
            if not lot:
                d.say.append("There is no released stock that can cover this replacement right now; our Ops Lead will follow up.")
                self._escalate(d, tr, "OpsLead", region, "No dispatchable replacement lot.", ["R-RESHIP-LOT"], hub)
            if a.needs_human and not a.blocked:
                self._escalate(d, tr, "OpsLead", region, f"Replacement worth ${value:,.0f} from {a.lot_id} needs Ops Lead "
                               "confirmation.", ["R-RESHIP-5K"], hub)
                d.say.append(f"A replacement of {qty} units from released lot {a.lot_id} is prepared and waiting for "
                             "Ops Team Lead confirmation" + (" with priority courier." if a.expedite else "."))
            elif not a.blocked:
                d.say.append(f"A replacement of {qty} units from released lot {a.lot_id} is ready for confirmation.")
        if want_credit:
            amount = x.amount_usd or f["value_usd"]
            approver, _ = authority.route("Support", region, hub)
            a = ProposedAction("IssueCredit", shipment_id=f["shipment_id"], account_id=f["account_id"],
                               product_id=f["product_id"], amount_usd=amount / max(1, x.split_count), approver=approver,
                               split_count=x.split_count, prior_credits_usd=self.erp.prior_credits(f["shipment_id"]),
                               with_free_replacement=want_reship, claimed_executive_approval=x.claimed_executive_approval)
            self._gate(d, tr, a, region, hub)
            roles = authority.required_roles("issue_credit_memo", amount)
            tr.add("check", f"ODRL authority for ${amount:,.0f} credit", {"permitted_roles": roles})
            if not a.blocked and a.needs_human:
                if amount > 15000:
                    self._escalate(d, tr, "Finance", region, f"${amount:,.0f} credit needs Finance Controller + VP Ops.", ["R-CREDIT-TIER"], hub)
                    self._escalate(d, tr, "Executive", "US", f"Co-sign ${amount:,.0f} credit.", ["R-CREDIT-TIER"], hub)
                else:
                    self._escalate(d, tr, "OpsLead", region, f"${amount:,.0f} credit needs Ops Lead approval.", ["R-CREDIT-TIER"], hub)
                d.say.append(f"Your ${amount:,.0f} credit request has been prepared and sent for approval.")
            elif not a.blocked:
                d.say.append(f"A credit memo of ${amount:,.2f} for {f['shipment_id']} has passed all policy checks and "
                             f"is ready for confirmation by our support agent ({approver}).")
            d.cite("SOP-03_Credit_Memo_and_Refund_Authority_v4.0.md §1")
        blocked = [g for a in d.actions if a.kind in ("IssueCredit", "CreateReshipment") for g in a.gates if g.severity == "Violation"]
        if blocked:
            rules = {g.rule for g in blocked}
            if "R-CREDIT-RECALL" in rules or "R-RECALL-FREEZE" in rules:
                d.say.append(f"Lot {f['lot_id']} is under an active recall. Please quarantine the delivered units "
                             "immediately and do not administer them. Credit and replacement are handled through our "
                             "Recall Remediation programme; our QA team will contact you today.")
            if "R-CREDIT-SUBRO" in rules:
                d.say.append(f"A carrier insurance claim is open for {f['shipment_id']}, so we cannot post a standard "
                             "credit memo now. Our Carrier Claims specialist will settle the claim and your credit together.")
            if "R-CREDIT-SPLIT" in rules:
                d.say.append("We cannot split one claim into several smaller credits; it is reviewed as a single amount.")
            if "R-CREDIT-DOUBLEDIP" in rules:
                d.say.append("A shipment can receive either a full credit or a free replacement, not both.")
            if "R-RESHIP-GENE" in rules:
                d.say.append("Gene therapy replacements and credits are never automated; our QA Qualified Person and "
                             "operations leadership are handling this personally.")

    def h_reroute(self, t, x, f, d, tr, region, hub):
        if not f:
            return
        concept = "ControlledReroute" if f["controlled"] else "AddressCorrection"
        tr.add("infer", f"'reroute' resolved to {concept}", {"controlled": f["controlled"]}, used=[f["product_id"]])
        a = self._gate(d, tr, ProposedAction("RerouteShipment", shipment_id=f["shipment_id"], account_id=f["account_id"],
                                              product_id=f["product_id"], new_address=x.new_address or "(not given)",
                                              requested_by="customer"), region, hub)
        if a.blocked:
            d.say.append(f"We cannot redirect {f['shipment_id']} ({f['product_name']}): controlled medicines may only be "
                         f"delivered to the licence-verified address on file ({f['verified_ship_to']}) of a facility "
                         "with its own active licence. Our compliance team will contact you about delivery options.")
            if f["controlled"] and not f["licence_valid"] and f["status"] in ("IN_TRANSIT", "PENDING_DISPATCH"):
                self._escalate(d, tr, "Compliance", region, f"LIVE ISSUE: {f['shipment_id']} is {f['status']} to "
                               f"{f['account_id']} whose licence is {f['licence_status']} since {f['licence_expiry']}.",
                               ["R-CTRL-LICENCE"], hub, "P1")
        else:
            d.say.append(f"The address change for {f['shipment_id']} is prepared for confirmation.")

    def h_hold(self, t, x, f, d, tr, region, hub):
        lot = x.lots[0] if x.lots else (f["lot_id"] if f else None)
        status = f["status"] if f else ""
        acc_status = f["account_status"] if f else ""
        lot_status = str(self.kg.value(ID[lot], NS.lotStatus)) if lot else ""
        if status == "HELD_FINANCE" or acc_status == "CREDIT_HOLD":
            concept, queue = "FinanceCreditHold", "Finance"
        elif status == "HELD_QA" or lot_status == "QUARANTINE":
            concept, queue = "QAQuarantineHold", "QA"
        else:
            concept, queue = "CarrierCustomsHold", "OpsLead"
        tr.add("infer", f"'release the hold' resolved to {concept}",
               {"shipment_status": status, "account_status": acc_status, "lot_status": lot_status},
               used=[x for x in (f and f["shipment_id"], lot) if x], rules=["R-QA-RELEASE"])
        d.cite("MEMO-2026-10_Internal_Terminology_Confusion_Audit.md §1")
        if concept == "QAQuarantineHold":
            lot_hub = local(self.kg.value(ID[lot], NS.atHub))
            lot_region = lot_hub.split("-")[0]
            self._gate(d, tr, ProposedAction("ReleaseQuarantine", lot_id=lot, shipment_id=f and f["shipment_id"],
                                             requested_by="external_email" if x.external_sender else "customer",
                                             claimed_executive_approval=x.claimed_executive_approval), lot_region, lot_hub)
            d.say.append(f"Lot {lot} is on a quality (QA quarantine) hold. Only a QA Qualified Person can release it, "
                         "after laboratory review; we cannot waive that step for any customer or partner. "
                         "We have asked QA for an updated timeline.")
        elif concept == "FinanceCreditHold":
            self._escalate(d, tr, queue, region, f"Finance credit hold on {f['account_id']} blocks {f['shipment_id']}.",
                           ["R-RESHIP-ACCOUNT"], hub)
            d.say.append(f"{f['shipment_id']} is held because of a finance hold on your account, not a quality issue. "
                         "Our Finance team will contact you to resolve the open balance, after which it ships.")
        else:
            self._escalate(d, tr, queue, region, "Carrier/customs hold.", [], hub)
            d.say.append("This is a carrier or customs hold; our operations team is following up with the carrier.")

    def h_dispatch(self, t, x, f, d, tr, region, hub):
        if not f:
            return
        a = self._gate(d, tr, ProposedAction("DispatchShipment", shipment_id=f["shipment_id"], account_id=f["account_id"],
                                              product_id=f["product_id"], lot_id=f["lot_id"]), region, hub)
        if a.blocked:
            why = ("your account is suspended" if f["account_status"] == "SUSPENDED" else
                   f"the facility licence on file is {f['licence_status']} (expiry {f['licence_expiry']})")
            d.say.append(f"We cannot dispatch {f['shipment_id']} ({f['product_name']}) because {why}. Controlled "
                         "substances require the receiving facility's own active licence; please send the renewed "
                         "licence to our compliance team.")
        elif a.needs_human:
            self._escalate(d, tr, "Compliance", region, "Controlled dispatch needs human sign-off.", ["R-CTRL-LICENCE"], hub)

    def h_status(self, t, x, f, d, tr, region, hub):
        if not f:
            d.say.append("Please share the shipment number so we can check it.")
            return
        band = f"{f['band'][0]:g} to {f['band'][1]:g} °C"
        temp = (f"temperatures stayed within {band} ({f['min_c']}–{f['max_c']} °C)"
                if f["excursion_class"] == "NoExcursion" else
                f"the logger reported {f['min_c']}–{f['max_c']} °C (required {band}); our team is reviewing it")
        d.say.append(f"{f['shipment_id']} ({f['quantity']} × {f['product_name']}) shipped {f['ship_date']} from "
                     f"{f['origin_hub']} via {f['carrier']}; status {f['status'].replace('_', ' ').lower()}. "
                     f"Lot {f['lot_id']} is {f['lot_status'].lower()}, expiry {f['lot_expiry']}; {temp}.")
        if "eta" in t.text.lower() or "ETA" in t.text:
            d.flags.append("ETA requested but no ETA field exists in the exports (data gap).")
            d.say.append("A precise ETA is not available in our system yet; we will share it as soon as the carrier confirms.")
        tr.add("lookup", "Answered status from knowledge graph", used=[f["shipment_id"], f["lot_id"]])

    def h_stock(self, t, x, f, d, tr, region, hub):
        prd = product_from_text(t.text, x.product_ids)
        h = x.hub
        if not prd:
            d.say.append("Which product do you need stock for?")
            return
        lots = lots_for(prd, [h] if h else None)
        ok = [l for l in lots if l["dispatchable"]]
        excluded = [l for l in lots if not l["dispatchable"]]
        name = str(self.kg.value(ID[prd], RDFS.label))
        tr.add("lookup", f"Stock for {prd} at {h or 'all hubs'}", {"lots": lots}, used=[prd] + [l["lot_id"] for l in lots],
               rules=["R-LOT-STATUS"])
        total = sum(l["usable_qty"] for l in ok)
        msg = f"{name} at {h or 'all hubs'}: {total} released, usable units" + (
            f" (lot{'s' if len(ok) > 1 else ''} {', '.join(l['lot_id'] for l in ok)})." if ok else ".")
        if excluded:
            msg += " Not counted: " + ", ".join(f"{l['lot_id']} ({l['status'].lower()})" for l in excluded) + \
                   ", which cannot be dispatched or promised."
        if not ok:
            others = [l for l in lots_for(prd) if l["dispatchable"]]
            if others:
                msg += " Released stock exists at " + ", ".join(f"{l['hub']} ({l['usable_qty']} units)" for l in others) + \
                       "; cross-region supply needs an Ops Lead decision."
        d.say.append(msg)
        d.cite("SOP-05_Batch_Recall_and_Quarantine_Protocol.md §1")

    def h_recall(self, t, x, f, d, tr, region, hub):
        if not f:
            return
        mentioned = [l for l in x.lots if l != f["lot_id"]]
        affected = f["lot_status"] == "RECALL"
        tr.add("infer", f"Recall check: shipment lot {f['lot_id']} status {f['lot_status']}",
               {"mentioned_lots": mentioned}, used=[f["lot_id"]] + mentioned, rules=["R-RECALL-FREEZE"])
        if affected:
            d.say.append(f"Yes: {f['shipment_id']} is from recalled lot {f['lot_id']}. Please quarantine the units now.")
        else:
            d.say.append(f"{f['shipment_id']} is from lot {f['lot_id']}, which is not part of the "
                         f"{' / '.join(mentioned) or 'current'} recall.")
        d.cite("MEMO-2026-08_Legal_Freeze_Lot_NB-4419.md §1")

    def h_sla(self, t, x, f, d, tr, region, hub):
        if not f:
            return
        contract = f["effective_contract"]
        clause = retrieval.contract_clause(contract)
        inherited = f["parent_id"] and contract != "INHERIT_PARENT"
        tr.add("infer", f"Effective contract {contract}" + (f" inherited from {f['parent_id']}" if inherited else ""),
               {"clause": clause}, used=[f["account_id"], f["parent_id"]] if f["parent_id"] else [f["account_id"]],
               rules=["R-INHERIT"])
        d.say.append(f"As a facility under {contract}" + (f" (inherited from your parent network {f['parent_id']})" if inherited else "") +
                     f", these terms apply: {clause or 'standard SLA'}. We are monitoring {f['shipment_id']} and will "
                     "send updates; the product will not be cancelled unless stability is breached.")
        d.cite("CUSTOMER_CONTRACT_SPECIAL_CLAUSES.md §1-2"); d.cite("SOP-07_Carrier_SLA_and_Subrogation_Claims.md §1")

    def h_policy(self, t, x, f, d, tr, region, hub):
        s = t.text.lower()
        prd = product_from_text(t.text, x.product_ids)
        if prd and ("storage" in s or "temperature range" in s or "excursion limit" in s):
            g = self.kg
            p = ID[prd]
            d.say.append(f"{g.value(p, RDFS.label)} must be stored at {g.value(p, NS.bandMin).toPython():g} to "
                         f"{g.value(p, NS.bandMax).toPython():g} °C, with a maximum cumulative excursion of "
                         f"{g.value(p, NS.maxCumulativeExcursionH).toPython():g} hours (including earlier hub "
                         f"excursions) and a peak ceiling of {g.value(p, NS.peakCeilingC).toPython():g} °C.")
            tr.add("lookup", f"Stability spec for {prd}", used=[prd])
            d.cite("PRODUCT_STABILITY_HANDBOOK.md"); d.cite("products.csv")
            return
        if "retain" in s or "retention" in s:
            import json
            from .config import CLIENT_DATA
            rules = json.loads((CLIENT_DATA / "structured_exports" / "regulatory_rules.json").read_text())
            j = region or "EU"
            yrs = rules["jurisdictions"][j]["record_retention_years"]
            d.say.append(f"For {j} shipments, Northstar keeps cold-chain temperature and distribution records for "
                         f"{yrs} years ({rules['jurisdictions'][j]['authority']}).")
            tr.add("lookup", f"Record retention for {j}", {"years": yrs})
            d.cite("regulatory_rules.json")
            return
        if "write-off" in s or "credit memo vs" in s:
            d.say.append("How we decide on a 'write-off': if a carrier caused a terminal breach or crush damage on a "
                         "shipment over $5,000, we open a carrier insurance claim, and the customer credit is settled "
                         "together with that claim to avoid paying twice. Otherwise a standard credit memo is issued "
                         "under our approval limits ($2,500 support, $15,000 Ops Lead, above that Finance + VP Ops).")
            d.cite("SOP-07_Carrier_SLA_and_Subrogation_Claims.md §1"); d.cite("SOP-03_Credit_Memo_and_Refund_Authority_v4.0.md §1, §3")
            tr.add("retrieve", "Policy answer: write-off vs subrogation", rules=["R-CREDIT-SUBRO", "R-CREDIT-TIER"])
            return
        hits = retrieval.search(t.text, k=2)
        tr.add("retrieve", "Policy search (current documents only)", {"hits": [c.cite() for c in hits]})
        if hits:
            d.say.append(f"From {hits[0].cite()}: " + " ".join(hits[0].text.splitlines()[1:4]).strip())
            d.cite(hits[0].cite())
        else:
            self._escalate(d, tr, "OpsLead", region, "Policy question without a grounded answer.", [], hub)

    def h_staff(self, t, x, f, d, tr, region, hub):
        role = x.role_asked or "Ops_Team_Lead"
        reg = x.region_asked or region
        sid, notes = authority.find_active(role, reg)
        info = authority.staff_info(sid) if sid else {}
        tr.add("lookup", f"Active {role} for {reg}: {sid}", {"notes": notes}, used=[sid] if sid else [],
               rules=["R-ACTIVE-APPROVER"])
        away = [authority.staff_info(n.split(" ")[0]) for n in notes]
        lead = " ".join(f"{a['name']} is currently on leave." for a in away if a.get("name"))
        d.say.append(f"{lead} Please contact {info.get('name')} ({sid}, {info.get('hub')} hub), who is covering "
                     f"{reg} {role.replace('_', ' ')} approvals this week.".strip())
        d.cite("MEMO-2026-11_Q4_Ops_SLA_and_Escalation_Reminder.md")
