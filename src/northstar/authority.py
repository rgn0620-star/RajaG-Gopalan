"""ODRL authority + escalation routing to ACTIVE staff (who can do what, and who is at work)."""
from __future__ import annotations

from rdflib import RDFS, Literal

from .kg import ID, NS, ROLE, build_graph, local

ODRL = "http://www.w3.org/ns/odrl/2/"

REGION_HUBS = {"US": ["US-EWR"], "EU": ["EU-FRA"], "IN": ["IN-BLR", "IN-HYD"]}

# Queue -> ordered role preference (first role that has an active person in-region wins).
QUEUE_ROLES = {
    "QA": ["QA_Qualified_Person"],
    "Compliance": ["Compliance_Officer", "QA_Qualified_Person"],   # QPs also hold controlled-override authority
    "Finance": ["Finance_Controller"],
    "OpsLead": ["Ops_Team_Lead"],
    "CarrierClaims": ["Carrier_Claims_Specialist"],
    "Executive": ["VP_Operations"],
    "Support": ["Tier1_Support_Agent"],
}


def required_roles(action: str, amount: float | None = None) -> list[dict]:
    """Read the ODRL authority matrix: which roles are permitted to do `action` for `amount`."""
    g = build_graph()
    q = f"""
    PREFIX odrl: <{ODRL}>
    PREFIX ns: <https://northstar.example/ont#>
    SELECT ?assignee ?op ?right ?auto ?duty WHERE {{
      ?pol odrl:permission ?perm . ?perm odrl:assignee ?assignee ; odrl:action <https://northstar.example/action/{action}> .
      OPTIONAL {{ ?perm odrl:constraint ?c . ?c odrl:leftOperand ns:amountUSD ; odrl:operator ?op ; odrl:rightOperand ?right }}
      OPTIONAL {{ ?perm ns:autoExecutable ?auto }}
      OPTIONAL {{ ?perm odrl:duty ?d . ?d odrl:assignee ?duty }}
    }}"""
    out = []
    for r in g.query(q):
        ok = True
        if r.op is not None and amount is not None:
            lim, op = float(r.right), local(r.op)
            ok = amount <= lim if op == "lteq" else amount > lim
        if ok:
            out.append({"role": local(r.assignee), "auto_executable": bool(r.auto and r.auto.toPython()),
                        "co_sign": local(r.duty) if r.duty else None})
    return out


def ai_prohibited(action: str) -> bool:
    g = build_graph()
    q = f"""PREFIX odrl: <{ODRL}>
    ASK {{ ?pol odrl:prohibition ?p . ?p odrl:assignee <{ROLE}AI_Agent> ; odrl:action <https://northstar.example/action/{action}> }}"""
    return bool(g.query(q).askAnswer)


def staff_info(staff_id: str) -> dict:
    g = build_graph()
    s = ID[staff_id]
    return {"staff_id": staff_id, "name": str(g.value(s, RDFS.label) or ""),
            "role": str(g.value(s, NS.role) or ""), "hub": local(g.value(s, NS.primaryHub) or ""),
            "active": bool(g.value(s, NS.isActive).toPython()) if g.value(s, NS.isActive) is not None else False}


def find_active(role: str, region: str | None, prefer_hub: str | None = None) -> tuple[str | None, list[str]]:
    """Return (staff_id, notes). region=None searches every hub. Skips staff on leave and follows
    ns:coveredBy (MEMO-2026-11), e.g. STF-106 (on leave) -> STF-118."""
    g = build_graph()
    notes: list[str] = []
    hubs = REGION_HUBS.get(region, []) if region else [None]
    if prefer_hub in hubs:
        hubs = [prefer_hub] + [h for h in hubs if h != prefer_hub]
    for hub in hubs:
        for s in sorted(g.subjects(NS.role, Literal(role))):
            if hub and local(g.value(s, NS.primaryHub)) != hub:
                continue
            if g.value(s, NS.isActive).toPython():
                return local(s), notes
            cover = g.value(s, NS.coveredBy)
            notes.append(f"{local(s)} ({g.value(s, RDFS.label)}) is {g.value(s, NS.availability)}"
                         + (f"; routed to cover {local(cover)}" if cover else ""))
            if cover is not None and g.value(cover, NS.isActive).toPython():
                return local(cover), notes
    return None, notes


def route(queue: str, region: str, prefer_hub: str | None = None) -> tuple[str | None, list[str]]:
    """Pick the active person for an escalation queue: in-region roles first, then any region."""
    notes: list[str] = []
    for scope in (region, None):
        for role in QUEUE_ROLES[queue]:
            sid, n = find_active(role, scope, prefer_hub)
            notes += [x for x in n if x not in notes]
            if sid:
                return sid, notes
    return None, notes + [f"no active staff for queue {queue}"]
