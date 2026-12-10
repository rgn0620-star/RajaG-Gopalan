"""Build the Northstar knowledge graph from client_data/ (RDFS/OWL + SPARQL rule layers)."""
from __future__ import annotations

import csv
import json
import re
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

from rdflib import RDF, RDFS, XSD, Graph, Literal, Namespace, URIRef

from .config import CLIENT_DATA, ONTOLOGY_DIR, TODAY

NS = Namespace("https://northstar.example/ont#")
ID = Namespace("https://northstar.example/id/")
DOC = Namespace("https://northstar.example/doc/")
RULE = Namespace("https://northstar.example/rule/")
ROLE = Namespace("https://northstar.example/role/")

# Peak-temperature ceilings from PRODUCT_STABILITY_HANDBOOK.md (product-specific rows win).
_PEAK_BY_CLASS_BAND = {
    ("Biologic", 2.0): 15.0,
    ("mRNA_Vaccine", -80.0): -50.0,
    ("mRNA_Vaccine", -25.0): -10.0,
    ("Diagnostics_Ambient", 15.0): 35.0,
    ("Diagnostics_Ambient", 2.0): 20.0,
}
_PEAK_BY_PRODUCT = {"PRD-106": 20.0}


def _num(v: str) -> Literal:
    return Literal(float(v), datatype=XSD.double)


def _date(v: str) -> Literal:
    return Literal(v, datatype=XSD.date)


def _bool(v: str) -> Literal:
    return Literal(str(v).strip().lower() == "true", datatype=XSD.boolean)


def _csv(name: str) -> list[dict]:
    with open(CLIENT_DATA / "structured_exports" / name, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


# --------------------------------------------------------------------------- loaders
def _load_accounts(g: Graph) -> None:
    for r in _csv("accounts.csv"):
        a = ID[r["account_id"]]
        g.add((a, RDF.type, NS[r["account_type"]]))
        g.add((a, RDF.type, NS.Account))
        g.add((a, RDFS.label, Literal(r["account_name"])))
        for col, prop in [("tier", NS.tier), ("jurisdiction", NS.jurisdiction), ("licence_status", NS.licenceStatus),
                          ("verified_ship_to_address", NS.verifiedShipTo), ("contract_ref", NS.contractRef),
                          ("account_status", NS.accountStatus), ("regulatory_licence_id", NS.licenceId)]:
            g.add((a, prop, Literal(r[col])))
        g.add((a, NS.licenceExpiry, _date(r["licence_expiry"])))
        if r["parent_account_id"]:
            g.add((a, NS.hasParent, ID[r["parent_account_id"]]))
            if r["contract_ref"] == "INHERIT_PARENT":
                g.add((a, NS.inheritsCommercialFrom, ID[r["parent_account_id"]]))


def _load_products(g: Graph) -> None:
    for r in _csv("products.csv"):
        p = ID[r["product_id"]]
        g.add((p, RDF.type, NS[r["product_class"]]))
        g.add((p, RDFS.label, Literal(r["product_name"])))
        g.add((p, NS.bandMin, _num(r["min_temp_c"])))
        g.add((p, NS.bandMax, _num(r["max_temp_c"])))
        g.add((p, NS.maxCumulativeExcursionH, _num(r["max_cumulative_excursion_hours"])))
        g.add((p, NS.unitPriceUSD, _num(r["unit_price_usd"])))
        g.add((p, NS.isControlled, _bool(r["is_controlled"])))
        g.add((p, NS.regulatoryCategory, Literal(r["regulatory_category"])))
        g.add((p, NS.handlingNotes, Literal(r["handling_notes"])))
        ceil = _PEAK_BY_PRODUCT.get(r["product_id"], _PEAK_BY_CLASS_BAND.get((r["product_class"], float(r["min_temp_c"]))))
        if ceil is not None:
            g.add((p, NS.peakCeilingC, Literal(ceil, datatype=XSD.double)))


def _load_lots(g: Graph) -> None:
    for r in _csv("inventory_lots.csv"):
        lot = ID[r["lot_id"]]
        g.add((lot, RDF.type, NS.Lot))
        g.add((lot, NS.ofProduct, ID[r["product_id"]]))
        g.add((lot, NS.atHub, ID[r["hub"]]))
        g.add((ID[r["hub"]], RDF.type, NS.Hub))
        g.add((ID[r["hub"]], NS.hubJurisdiction, Literal(r["hub"].split("-")[0])))
        g.add((lot, NS.lotStatus, Literal(r["lot_status"])))
        g.add((lot, NS.expiry, _date(r["expiry_date"])))
        g.add((lot, NS.usableQty, Literal(int(r["usable_qty"]), datatype=XSD.integer)))
        g.add((lot, NS.qaNotes, Literal(r["qa_notes"])))
        if "Legal Freeze" in r["qa_notes"]:
            g.add((lot, NS.underLegalFreeze, Literal(True)))


def _load_shipments(g: Graph) -> None:
    for r in _csv("shipments.csv"):
        s = ID[r["shipment_id"]]
        g.add((s, RDF.type, NS.Shipment))
        g.add((s, NS.forAccount, ID[r["account_id"]]))
        g.add((s, NS.shipsProduct, ID[r["product_id"]]))
        g.add((s, NS.ofLot, ID[r["lot_id"]]))
        g.add((s, NS.originHub, ID[r["origin_hub"]]))
        g.add((s, NS.carrier, Literal(r["carrier"])))
        g.add((s, NS.quantity, Literal(int(r["quantity"]), datatype=XSD.integer)))
        g.add((s, NS.orderValueUSD, _num(r["order_value_usd"])))
        g.add((s, NS.shipDate, _date(r["ship_date"])))
        g.add((s, NS.shipmentStatus, Literal(r["shipment_status"])))
        g.add((s, NS.subrogationOpen, _bool(r["subrogation_open"])))
        g.add((s, NS.hasSensorLog, ID[r["sensor_log_id"]]))


def _load_sensor_logs(g: Graph) -> None:
    for r in json.loads((CLIENT_DATA / "structured_exports" / "temperature_logs.json").read_text(encoding="utf-8")):
        log = ID[r["sensor_log_id"]]
        g.add((log, RDF.type, NS.SensorLog))
        g.add((log, NS.priorExcursionH, Literal(float(r["prior_lot_excursion_hours"]), datatype=XSD.double)))
        g.add((log, NS.legExcursionH, Literal(float(r["current_leg_excursion_hours"]), datatype=XSD.double)))
        g.add((log, NS.minC, Literal(float(r["min_recorded_c"]), datatype=XSD.double)))
        g.add((log, NS.maxC, Literal(float(r["max_recorded_c"]), datatype=XSD.double)))
        g.add((log, NS.sensorStatus, Literal(r["sensor_status"])))


def _load_staff(g: Graph) -> None:
    for r in _csv("staff_authority.csv"):
        s = ID[r["staff_id"]]
        g.add((s, RDF.type, NS.Staff))
        g.add((s, RDFS.label, Literal(r["full_name"])))
        g.add((s, NS.role, Literal(r["role"])))
        g.add((s, NS.hasRole, ROLE[r["role"]]))
        g.add((s, NS.primaryHub, ID[r["primary_hub"]]))
        g.add((s, NS.maxCreditUSD, _num(r["max_credit_approval_usd"])))
        g.add((s, NS.canApproveQARelease, _bool(r["can_approve_qa_release"])))
        g.add((s, NS.canApproveControlledOverride, _bool(r["can_approve_controlled_override"])))
        g.add((s, NS.availability, Literal(r["availability_status"])))


def _load_incidents(g: Graph) -> None:
    with open(CLIENT_DATA / "historical_incidents.csv", newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            i = ID[r["incident_id"]]
            g.add((i, RDF.type, NS.Incident))
            g.add((i, RDFS.label, Literal(r["short_title"])))
            g.add((i, NS.impactUSD, _num(r["estimated_impact_usd"])))
            g.add((i, NS.category, Literal(r["category"])))
            g.add((i, NS.jurisdiction, Literal(r["jurisdiction"])))
            g.add((i, NS.rootCause, Literal(r["root_cause_summary"])))


# --------------------------------------------------------------------------- policy registry
_DOC_KEYS = {  # filename prefix -> stable doc IRI local name used by rules_catalog.ttl
    "SOP-01_Temperature_Excursion_v3.2": "SOP-01_v3.2",
    "SOP-01_Temperature_Excursion_v2.4": "SOP-01_v2.4",
    "SOP-02": "SOP-02_v2.1", "SOP-03": "SOP-03_v4.0", "SOP-04": "SOP-04_v2.5",
    "SOP-05": "SOP-05_v3.0", "SOP-06": "SOP-06_v1.8", "SOP-07": "SOP-07_v2.0",
    "MEMO-2026-06": "MEMO-2026-06", "MEMO-2026-08": "MEMO-2026-08", "MEMO-2026-10": "MEMO-2026-10",
    "MEMO-2026-11": "MEMO-2026-11", "PRODUCT_STABILITY_HANDBOOK": "STABILITY-HANDBOOK",
    "CUSTOMER_CONTRACT_SPECIAL_CLAUSES": "CONTRACT-CLAUSES",
}


def doc_key_for(filename: str) -> str:
    for prefix, key in _DOC_KEYS.items():
        if filename.startswith(prefix):
            return key
    return Path(filename).stem


def classify_doc_status(text: str) -> str:
    """Freshness is read from the document header, never from the filename alone."""
    head = "\n".join(text.splitlines()[:8]).upper()
    if "SUPERSEDED" in head and "SUPERSEDES" not in head.replace("SUPERSEDED BY", ""):
        return "Superseded"
    if "ARCHIVED" in head or "REJECTED" in head or "DO NOT IMPLEMENT" in head:
        return "Archived"
    if "MEMO" in head and ("FREEZE" in head or "COVERAGE" in head or "WEEK OF" in text.upper()):
        return "TimeBound"
    return "Current"


def _load_policy_registry(g: Graph) -> None:
    for path in sorted((CLIENT_DATA / "policies_and_sops").glob("*.md")):
        text = path.read_text(encoding="utf-8")
        d = DOC[doc_key_for(path.name)]
        g.add((d, RDF.type, NS.PolicyDocument))
        g.add((d, NS.sourceFile, Literal(path.name)))
        g.add((d, NS.docStatus, Literal(classify_doc_status(text))))
        title = text.splitlines()[0].lstrip("# ").strip()
        g.add((d, RDFS.label, Literal(title)))
        m = re.search(r"\*\*Version:\*\*\s*([0-9.]+)", text)
        if m:
            g.add((d, NS.version, Literal(m.group(1))))
        m = re.search(r"\*\*(?:Effective Date|Date|Last Updated):\*\*\s*(\d{4}-\d{2}-\d{2})", text)
        if m:
            g.add((d, NS.effectiveDate, _date(m.group(1))))
    g.add((DOC["SOP-01_v3.2"], NS.supersedes, DOC["SOP-01_v2.4"]))
    g.add((DOC["SCOPE"], RDF.type, NS.PolicyDocument))
    g.add((DOC["SCOPE"], NS.docStatus, Literal("Current")))
    g.add((DOC["SCOPE"], NS.sourceFile, Literal("SCOPE_DOCUMENT.md")))


# --------------------------------------------------------------------------- inference
def infer(g: Graph) -> list[str]:
    """Run the SPARQL rule file (R1..Rn) in order. Returns the rule headers that ran."""
    text = (ONTOLOGY_DIR / "rules.sparql").read_text(encoding="utf-8")
    min_exp = (date.fromisoformat(TODAY) + timedelta(days=30)).isoformat()
    ran = []
    for block in text.split("\n#### ")[1:]:
        header, _, body = block.partition("\n")
        body = body.replace("{{TODAY}}", TODAY).replace("{{DISPATCH_MIN_EXPIRY}}", min_exp)
        g.update(body)
        ran.append(header.strip())
    # RDFS subclass inference for the ControlledProduct hierarchy (OWL/RDFS layer).
    for prd in set(g.subjects(RDF.type, NS.Controlled_Substance)) | set(g.subjects(RDF.type, NS.Gene_Therapy)):
        g.add((prd, RDF.type, NS.ControlledProduct))
    for prd, _, cls in list(g.triples((None, RDF.type, None))):
        if (cls, RDFS.subClassOf, NS.Product) in g or (cls, RDFS.subClassOf, NS.ControlledProduct) in g:
            g.add((prd, RDF.type, NS.Product))
    return ran


@lru_cache(maxsize=1)
def build_graph() -> Graph:
    g = Graph()
    for prefix, ns in [("ns", NS), ("id", ID), ("doc", DOC), ("rule", RULE), ("role", ROLE)]:
        g.bind(prefix, ns)
    for ttl in ["northstar.ttl", "rules_catalog.ttl", "odrl_authority.ttl"]:
        g.parse(ONTOLOGY_DIR / ttl, format="turtle")
    _load_accounts(g); _load_products(g); _load_lots(g); _load_shipments(g)
    _load_sensor_logs(g); _load_staff(g); _load_incidents(g); _load_policy_registry(g)
    infer(g)
    return g


def local(u) -> str:
    s = str(u)
    return s.rsplit("#", 1)[-1].rsplit("/", 1)[-1]
