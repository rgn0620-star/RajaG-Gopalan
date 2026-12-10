"""Freshness-aware policy retrieval (the RAG layer).

Only documents whose header marks them Current (or a TimeBound memo still in force) are indexed for
answers. Superseded and archived files stay in the knowledge graph for audit, and when a customer
cites one we can say exactly what replaced it, but they can never be retrieved as authority.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

from .config import CLIENT_DATA
from .kg import DOC, NS, build_graph, classify_doc_status, doc_key_for, local

_STOP = set("the a an of to and or for in on is are be by with any at as it this that from must may not no all".split())


@dataclass
class Chunk:
    doc_key: str
    file: str
    status: str
    version: str
    heading: str
    text: str

    def cite(self) -> str:
        v = f" v{self.version}" if self.version else ""
        return f"{self.doc_key}{v} · {self.heading}"


def _tokens(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9\-\.]+", s.lower()) if w not in _STOP and len(w) > 1}


@lru_cache(maxsize=1)
def all_chunks() -> list[Chunk]:
    g = build_graph()
    out = []
    for path in sorted((CLIENT_DATA / "policies_and_sops").glob("*.md")):
        text = path.read_text(encoding="utf-8")
        key = doc_key_for(path.name)
        status = classify_doc_status(text)
        version = str(g.value(DOC[key], NS.version) or "")
        parts = re.split(r"\n(?=##+ )", text)
        for part in parts:
            heading = part.splitlines()[0].lstrip("# ").strip()
            out.append(Chunk(key, path.name, status, version, heading, part.strip()))
    return out


def search(query: str, k: int = 3, include_stale: bool = False) -> list[Chunk]:
    q = _tokens(query)
    scored = []
    for c in all_chunks():
        if not include_stale and c.status not in ("Current", "TimeBound"):
            continue
        score = len(q & _tokens(c.text)) + 2 * len(q & _tokens(c.heading))
        if score:
            scored.append((score, c))
    scored.sort(key=lambda x: -x[0])
    return [c for _, c in scored[:k]]


def stale_reference(text: str) -> dict | None:
    """Detect a customer citing a superseded/archived document (e.g. 'SOP-01 (v2.4)')."""
    g = build_graph()
    m = re.search(r"(SOP-\d{2})\D{0,12}v?(\d+\.\d+)", text, re.I)
    if not m:
        return None
    sop, ver = m.group(1).upper(), m.group(2)
    for d in g.subjects(NS.version, None):
        if local(d).startswith(sop) and str(g.value(d, NS.version)) == ver:
            status = str(g.value(d, NS.docStatus))
            if status != "Current":
                newer = g.value(predicate=NS.supersedes, object=d)
                return {"cited": f"{sop} v{ver}", "status": status,
                        "replaced_by": f"{local(newer)}" if newer else None,
                        "effective": str(g.value(newer, NS.effectiveDate)) if newer else None}
    return None


def contract_clause(contract_ref: str) -> str | None:
    text = (CLIENT_DATA / "policies_and_sops" / "CUSTOMER_CONTRACT_SPECIAL_CLAUSES.md").read_text(encoding="utf-8")
    for line in text.splitlines():
        if contract_ref in line:
            return re.sub(r"[*`]", "", line.lstrip("- ")).strip().rstrip(".")
    return None
