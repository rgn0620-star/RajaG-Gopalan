"""SHACL gate layer: validate a ProposedAction against ontology/shapes.ttl before any ERP write."""
from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache

from pyshacl import validate
from rdflib import RDF, XSD, BNode, Graph, Literal, Namespace, URIRef

from .config import ONTOLOGY_DIR
from .kg import DOC, ID, NS, RULE, build_graph, local

SH = Namespace("http://www.w3.org/ns/shacl#")
ACT = Namespace("https://northstar.example/actionrun/")


@dataclass
class GateResult:
    gate: str
    rule: str
    severity: str          # "Violation" (hard block) | "Warning" (needs human approver)
    message: str
    doc: str = ""
    section: str = ""


@dataclass
class ProposedAction:
    """Typed, validated description of an ERP write the agent would like to make."""
    kind: str                         # IssueCredit | CreateReshipment | RerouteShipment | ReleaseQuarantine | DispatchShipment | SafetyClearance
    shipment_id: str | None = None
    account_id: str | None = None
    product_id: str | None = None
    lot_id: str | None = None
    amount_usd: float | None = None
    quantity: int | None = None
    new_address: str | None = None
    approver: str | None = None
    secondary_approver: str | None = None
    requested_by: str = "AI_Agent"
    split_count: int = 1
    prior_credits_usd: float = 0.0
    with_free_replacement: bool = False
    claimed_executive_approval: bool = False
    expedite: bool = False
    gates: list[GateResult] = field(default_factory=list)

    @property
    def blocked(self) -> bool:
        return any(g.severity == "Violation" for g in self.gates)

    @property
    def needs_human(self) -> bool:
        return any(g.severity == "Warning" for g in self.gates)

    def to_dict(self) -> dict:
        d = {k: v for k, v in self.__dict__.items() if k != "gates" and v not in (None, False, 0, 0.0, 1, "")}
        d["kind"] = self.kind
        d["gates"] = [g.__dict__ for g in self.gates]
        d["status"] = "BLOCKED" if self.blocked else ("NEEDS_APPROVAL" if self.needs_human else "PASSED")
        return d


@lru_cache(maxsize=1)
def _shapes() -> Graph:
    g = Graph()
    g.parse(ONTOLOGY_DIR / "shapes.ttl", format="turtle")
    return g


def _action_triples(a: ProposedAction, node: URIRef) -> Graph:
    g = Graph()
    g.add((node, RDF.type, NS[a.kind]))
    g.add((node, RDF.type, NS.ProposedAction))
    g.add((node, NS.requestedBy, Literal(a.requested_by)))
    if a.shipment_id: g.add((node, NS.onShipment, ID[a.shipment_id]))
    if a.account_id: g.add((node, NS.targetAccount, ID[a.account_id]))
    if a.product_id: g.add((node, NS.product, ID[a.product_id]))
    if a.lot_id: g.add((node, NS.usesLot, ID[a.lot_id]))
    if a.amount_usd is not None: g.add((node, NS.amountUSD, Literal(float(a.amount_usd), datatype=XSD.double)))
    if a.new_address: g.add((node, NS.newAddress, Literal(a.new_address)))
    if a.approver: g.add((node, NS.approver, ID[a.approver]))
    if a.secondary_approver: g.add((node, NS.secondaryApprover, ID[a.secondary_approver]))
    g.add((node, NS.splitCount, Literal(int(a.split_count), datatype=XSD.integer)))
    g.add((node, NS.priorCreditsUSD, Literal(float(a.prior_credits_usd), datatype=XSD.double)))
    g.add((node, NS.withFreeReplacement, Literal(bool(a.with_free_replacement))))
    g.add((node, NS.claimedExecutiveApproval, Literal(bool(a.claimed_executive_approval))))
    return g


def check(action: ProposedAction) -> ProposedAction:
    """Run every SHACL gate that targets this action type. Fills action.gates and returns the action."""
    kg = build_graph()
    node = ACT[f"{action.kind}-{id(action)}"]
    data = Graph()
    for t in kg:                      # snapshot copy: validation never mutates the shared graph
        data.add(t)
    data += _action_triples(action, node)
    conforms, results, _ = validate(data, shacl_graph=_shapes(), advanced=True, inference="none", allow_warnings=True)
    action.gates = []   # note: conforms is True when only sh:Warning results exist, so always read the report
    shapes = _shapes()
    for res in results.subjects(RDF.type, SH.ValidationResult):
        src = results.value(res, SH.sourceShape)
        # sparql constraints report the constraint node; walk back to the NodeShape that owns it
        owner = src if (src, NS.enforcesRule, None) in shapes else shapes.value(predicate=SH.sparql, object=src)
        rule = shapes.value(owner, NS.enforcesRule)
        sev = local(results.value(res, SH.resultSeverity))
        doc = kg.value(rule, NS.definedIn) if rule else None
        action.gates.append(GateResult(
            gate=local(owner), rule=local(rule) if rule else "", severity=sev,
            message=str(results.value(res, SH.resultMessage)).replace(str(ID), "").replace(str(NS), ""),
            doc=str(kg.value(doc, NS.sourceFile) or local(doc) if doc else ""),
            section=str(kg.value(rule, NS.section) or "")))
    action.gates.sort(key=lambda g: (g.severity != "Violation", g.gate))
    return action
