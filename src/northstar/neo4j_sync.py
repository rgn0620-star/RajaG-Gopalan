"""Push the knowledge graph into Neo4j for exploration and Cypher multi-hop queries.

The RDF graph (rdflib) stays the system of record for rules and SHACL gates; Neo4j is the
operational graph view for ops and QA staff (Neo4j Browser / Bloom). Run:

    docker compose up -d neo4j
    python -m northstar.cli neo4j-sync
"""
from __future__ import annotations

from collections import defaultdict

from rdflib import RDF, RDFS, Literal, URIRef

from .config import NEO4J_PASSWORD, NEO4J_URI, NEO4J_USER
from .kg import ID, NS, build_graph, local

LABELS = ["Account", "Product", "Lot", "Shipment", "SensorLog", "Staff", "Hub", "PolicyDocument", "Rule", "Incident"]
SKIP_PREDICATES = {str(RDF.type)}

SAMPLE_QUERIES = {
    "Controlled shipments heading to facilities without their own valid licence (INC-05 pattern)": """
MATCH (s:Shipment)-[:FOR_ACCOUNT]->(a:Account), (s)-[:SHIPS_PRODUCT]->(p:Product)
WHERE p.controlled = true AND a.licenceValid = false AND s.shipmentStatus IN ['IN_TRANSIT','PENDING_DISPATCH']
OPTIONAL MATCH (a)-[:HAS_PARENT]->(parent:Account)
RETURN s.id AS shipment, a.id AS facility, a.licenceStatus AS licence, parent.id AS parent, parent.licenceValid AS parentLicenceValid""",
    "Who covers an approver on leave": """
MATCH (s:Staff {availability:'ON_LEAVE'})-[:COVERED_BY]->(c:Staff) RETURN s.label AS away, c.label AS cover, c.role AS role""",
    "Incidents -> rule -> source document": """
MATCH (i:Incident)-[:VIOLATED_RULE]->(r:Rule)-[:DEFINED_IN]->(d:PolicyDocument)
RETURN i.id AS incident, i.impactUSD AS usd, r.id AS rule, d.sourceFile AS document, d.docStatus AS status ORDER BY usd DESC""",
    "Superseded documents and what replaced them": """
MATCH (new:PolicyDocument)-[:SUPERSEDES]->(old:PolicyDocument) RETURN old.sourceFile AS old, new.sourceFile AS current, new.effectiveDate AS since""",
    "Shipments whose cumulative excursion breaks the budget": """
MATCH (s:Shipment)-[:HAS_SENSOR_LOG]->(l:SensorLog)-[:EXCURSION_CLASS]->(c) WHERE c.id IN ['TerminalBreach','RegionalQPRequired','TelemetryGap','GeneTherapyAnomaly']
RETURN s.id AS shipment, c.id AS class, l.priorExcursionH AS prior, l.legExcursionH AS leg, l.totalExcursionH AS total""",
}


def _rel_name(pred: str) -> str:
    name = local(pred)
    out = "".join("_" + c if c.isupper() else c for c in name).upper().lstrip("_")
    return out


def graph_to_property_graph():
    """Convert RDF to nodes {id, labels, props} and relationships (src, type, dst)."""
    g = build_graph()
    nodes: dict[str, dict] = defaultdict(lambda: {"labels": set(), "props": {}})
    rels = []
    for s, p, o in g:
        if not isinstance(s, URIRef) or not (str(s).startswith(str(ID)) or "/doc/" in str(s) or "/rule/" in str(s)
                                             or str(s).startswith(str(NS))):
            continue
        sid = local(s)
        if p == RDF.type and isinstance(o, URIRef):
            lab = local(o)
            if lab in LABELS or lab in ("ControlledProduct", "Biologic", "mRNA_Vaccine", "Controlled_Substance",
                                        "Gene_Therapy", "Diagnostics_Ambient", "ExcursionClass"):
                nodes[sid]["labels"].add(lab)
            continue
        if isinstance(o, Literal):
            val = o.toPython()
            nodes[sid]["props"][local(p) if p != RDFS.label else "label"] = val if isinstance(val, (int, float, bool, str)) else str(val)
        elif isinstance(o, URIRef) and str(p) not in SKIP_PREDICATES:
            rels.append((sid, _rel_name(str(p)), local(o)))
    for sid, n in nodes.items():
        if any(x in n["labels"] for x in ("Controlled_Substance", "Gene_Therapy")):
            n["props"]["controlled"] = True
            n["labels"].add("ControlledProduct")
    nodes = {k: v for k, v in nodes.items() if v["labels"]}
    rels = [r for r in rels if r[0] in nodes and r[2] in nodes]
    return nodes, rels


def sync(uri: str = NEO4J_URI, user: str = NEO4J_USER, password: str = NEO4J_PASSWORD) -> dict:
    from neo4j import GraphDatabase
    nodes, rels = graph_to_property_graph()
    with GraphDatabase.driver(uri, auth=(user, password)) as drv, drv.session() as s:
        s.run("MATCH (n:Northstar) DETACH DELETE n")
        s.run("CREATE CONSTRAINT northstar_id IF NOT EXISTS FOR (n:Northstar) REQUIRE n.id IS UNIQUE")
        for sid, n in nodes.items():
            labels = ":".join(["Northstar"] + sorted(n["labels"]))
            s.run(f"MERGE (x:{labels} {{id:$id}}) SET x += $props", id=sid, props=n["props"])
        by_type = defaultdict(list)
        for a, t, b in rels:
            by_type[t].append({"a": a, "b": b})
        for t, rows in by_type.items():
            s.run(f"UNWIND $rows AS r MATCH (a:Northstar {{id:r.a}}), (b:Northstar {{id:r.b}}) MERGE (a)-[:{t}]->(b)", rows=rows)
        counts = {"nodes": s.run("MATCH (n:Northstar) RETURN count(n) AS c").single()["c"],
                  "relationships": s.run("MATCH (:Northstar)-[r]->(:Northstar) RETURN count(r) AS c").single()["c"]}
    return counts


def run_samples(uri: str = NEO4J_URI, user: str = NEO4J_USER, password: str = NEO4J_PASSWORD) -> dict:
    from neo4j import GraphDatabase
    out = {}
    with GraphDatabase.driver(uri, auth=(user, password)) as drv, drv.session() as s:
        for name, q in SAMPLE_QUERIES.items():
            out[name] = [r.data() for r in s.run(q)]
    return out
