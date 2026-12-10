"""Per-ticket decision trace, exported as JSON and as W3C PROV-O (the provenance layer)."""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field

from rdflib import RDF, RDFS, XSD, Graph, Literal, Namespace, URIRef

from .config import TRACE_DIR

PROV = Namespace("http://www.w3.org/ns/prov#")
TR = Namespace("https://northstar.example/trace/")
ID = Namespace("https://northstar.example/id/")
RULE = Namespace("https://northstar.example/rule/")


@dataclass
class Step:
    n: int
    kind: str          # ingest | extract | lookup | infer | retrieve | check | block | approve | execute | escalate | notify | reply | llm
    title: str
    detail: dict = field(default_factory=dict)
    used: list[str] = field(default_factory=list)       # entity ids from the knowledge graph
    rules: list[str] = field(default_factory=list)      # rule ids
    ms: float = 0.0


class Trace:
    def __init__(self, ticket_id: str):
        self.ticket_id = ticket_id
        self.steps: list[Step] = []
        self._t0 = time.perf_counter()
        self._last = self._t0

    def add(self, kind, title, detail=None, used=None, rules=None):
        now = time.perf_counter()
        self.steps.append(Step(len(self.steps) + 1, kind, title, detail or {}, used or [], rules or [],
                               round((now - self._last) * 1000, 1)))
        self._last = now
        return self.steps[-1]

    @property
    def total_ms(self):
        return round((time.perf_counter() - self._t0) * 1000, 1)

    def to_dict(self):
        return {"ticket_id": self.ticket_id, "total_ms": self.total_ms, "steps": [s.__dict__ for s in self.steps]}

    def to_prov(self, decision: dict) -> Graph:
        g = Graph()
        g.bind("prov", PROV); g.bind("tr", TR); g.bind("id", ID); g.bind("rule", RULE)
        run = TR[f"{self.ticket_id}/run"]
        agent = TR["agent/northstar-ops-assistant"]
        g.add((agent, RDF.type, PROV.SoftwareAgent))
        g.add((agent, RDFS.label, Literal("Northstar ops assistant (pilot)")))
        g.add((run, RDF.type, PROV.Activity))
        g.add((run, PROV.wasAssociatedWith, agent))
        g.add((run, PROV.used, ID[self.ticket_id]))
        prev = None
        for s in self.steps:
            a = TR[f"{self.ticket_id}/step/{s.n}"]
            g.add((a, RDF.type, PROV.Activity))
            g.add((a, RDFS.label, Literal(f"[{s.kind}] {s.title}")))
            g.add((a, PROV.wasInformedBy, prev or run))
            g.add((a, PROV.wasAssociatedWith, agent))
            for u in s.used:
                g.add((a, PROV.used, ID[u]))
            for r in s.rules:
                g.add((a, PROV.used, RULE[r]))
            prev = a
        d = TR[f"{self.ticket_id}/decision"]
        g.add((d, RDF.type, PROV.Entity))
        g.add((d, PROV.wasGeneratedBy, prev or run))
        g.add((d, RDFS.label, Literal(decision.get("disposition", ""))))
        g.add((d, PROV.generatedAtTime, Literal(time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), datatype=XSD.dateTime)))
        return g


def save(trace: Trace, decision: dict) -> dict:
    TRACE_DIR.mkdir(parents=True, exist_ok=True)
    payload = {"decision": decision, "trace": trace.to_dict()}
    (TRACE_DIR / f"{trace.ticket_id}.json").write_text(json.dumps(payload, indent=2, default=str))
    trace.to_prov(decision).serialize(TRACE_DIR / f"{trace.ticket_id}.prov.ttl", format="turtle")
    return payload
