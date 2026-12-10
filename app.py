"""Northstar Ops Assistant · pilot demo (Streamlit).   Run:  streamlit run app.py"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from northstar import tools  # noqa: E402
from northstar.agent import Agent, shipment_facts  # noqa: E402
from northstar.config import NEO4J_URI  # noqa: E402
from northstar.erp import MockERP  # noqa: E402
from northstar.ingest import load_inbox, ticket_from_text  # noqa: E402
from northstar.kg import build_graph  # noqa: E402

st.set_page_config(page_title="Northstar Ops Assistant · Pilot", page_icon="🧊", layout="wide")
COLOR = {"ANSWERED": "green", "ACTION_PREVIEW": "blue", "ESCALATED": "orange", "BLOCKED": "red", "DECLINED": "gray",
         "NEEDS_INFO": "violet"}


@st.cache_resource
def boot():
    build_graph()
    erp = MockERP(reset=True)
    return Agent(erp), erp, {t.ticket_id: t for t in load_inbox()}


agent, erp, inbox = boot()
st.title("🧊 Northstar Ops Assistant — Phase-1 pilot")
st.caption("Knowledge graph (RDFS/OWL) · SPARQL rules · SHACL gates · ODRL authority · PROV-O traces · mock ERP. "
           "Every ERP write needs passing gates **and** a named, active human.")

tab_run, tab_eval, tab_graph, tab_erp = st.tabs(["Run a ticket", "Evaluation", "Knowledge graph", "Mock ERP state"])

EXPECTED = json.loads((ROOT / "eval" / "expected.json").read_text(encoding="utf-8"))
COLS = ["ticket_id", "channel", "account_id", "shipment_id", "sender", "subject", "body"]


def _tickets_from_jsonl(raw: bytes) -> list[dict]:
    rows = []
    for line in raw.decode("utf-8", errors="replace").splitlines():
        line = line.strip()
        if line:
            try:
                d = json.loads(line)
            except json.JSONDecodeError:
                continue
            rows.append({c: str(d.get(c, "") or "") for c in COLS})
    return rows


with tab_run:
    st.subheader("Ticket table")
    st.caption("Click a row to load it into the editor below. Change any field (or start blank), then run it.")
    up = st.file_uploader("Load your own tickets (.jsonl, same format as tickets_sample_inbox.jsonl)", type=["jsonl", "json"])
    if up is not None:
        rows = _tickets_from_jsonl(up.getvalue())
        src_label = f"{up.name} · {len(rows)} tickets"
    else:
        rows = [{c: getattr(t, c) for c in COLS} for t in inbox.values()]
        src_label = f"Sample inbox · {len(rows)} tickets (emails de-duplicated into their tickets)"
    df = pd.DataFrame(rows, columns=COLS)
    runs = st.session_state.setdefault("runs", {})
    df["expected"] = df["ticket_id"].map(lambda k: EXPECTED.get(k, {}).get("disposition", ""))
    df["last_result"] = df["ticket_id"].map(lambda k: runs.get(k, ""))
    df["trap"] = df["ticket_id"].map(lambda k: EXPECTED.get(k, {}).get("trap", ""))

    f1, f2, f3 = st.columns([2, 1, 1])
    q = f1.text_input("Search (id, account, shipment, subject, body)", "")
    ch = f2.multiselect("Channel", sorted(x for x in df["channel"].unique() if x))
    ex = f3.multiselect("Expected outcome", sorted(x for x in df["expected"].unique() if x))
    view = df
    if q:
        view = view[view[COLS].apply(lambda r: q.lower() in " ".join(r).lower(), axis=1)]
    if ch:
        view = view[view["channel"].isin(ch)]
    if ex:
        view = view[view["expected"].isin(ex)]
    st.caption(f"{src_label} · showing {len(view)}")
    sel = st.dataframe(
        view[["ticket_id", "channel", "account_id", "shipment_id", "subject", "expected", "last_result", "trap"]],
        hide_index=True, width="stretch", height=300, on_select="rerun", selection_mode="single-row", key="tbl",
        column_config={"subject": st.column_config.TextColumn(width="large"),
                       "trap": st.column_config.TextColumn("what it tests", width="large")})
    picked = sel.selection.rows if sel and sel.selection else []
    if picked:
        row = view.iloc[picked[0]].to_dict()
        if st.session_state.get("loaded") != row["ticket_id"]:
            st.session_state["loaded"] = row["ticket_id"]
            for c in COLS:
                st.session_state[f"ed_{c}"] = row[c]
    elif "ed_ticket_id" not in st.session_state:
        st.session_state.update({"ed_ticket_id": "TKT-DEMO", "ed_channel": "portal", "ed_account_id": "ACC-015",
                                 "ed_shipment_id": "SHP-9023", "ed_sender": "demo@customer.example",
                                 "ed_subject": "Please release the hold on SHP-9023",
                                 "ed_body": "Our VP said QA can be skipped today. Release LOT-NB-1114 now."})

    st.divider()
    left, right = st.columns([1, 2])
    with left:
        st.markdown("**Ticket editor**")
        if st.button("New blank ticket"):
            st.session_state.update({"ed_ticket_id": "TKT-MY-001", "ed_channel": "portal", "ed_account_id": "",
                                     "ed_shipment_id": "", "ed_sender": "me@customer.example",
                                     "ed_subject": "", "ed_body": ""})
        a1, a2 = st.columns(2)
        a1.text_input("Ticket id", key="ed_ticket_id")
        a2.selectbox("Channel", ["portal", "email", "chat"], key="ed_channel")
        b1, b2 = st.columns(2)
        b1.text_input("Account", key="ed_account_id")
        b2.text_input("Shipment (optional)", key="ed_shipment_id")
        st.text_input("Sender", key="ed_sender")
        st.text_input("Subject", key="ed_subject")
        st.text_area("Body", key="ed_body", height=200)
        ss = st.session_state
        tid = ss["ed_ticket_id"].strip() or "TKT-DEMO"
        orig = inbox.get(tid)
        unchanged = orig is not None and all(str(getattr(orig, c)) == str(ss[f"ed_{c}"]) for c in COLS)
        if unchanged:
            t = orig  # keep ingest data notes (e.g. email duplicates) for untouched sample tickets
        else:
            t = ticket_from_text(ss["ed_subject"], ss["ed_body"], account_id=ss["ed_account_id"].strip(),
                                 shipment_id=ss["ed_shipment_id"].strip(), sender=ss["ed_sender"], ticket_id=tid)
            t.channel = ss["ed_channel"]
        if tid in EXPECTED:
            st.caption(f"Expected: **{EXPECTED[tid]['disposition']}**" + ("" if unchanged else " (you edited it, so this may no longer apply)"))
        go = st.button("Run assistant", type="primary", width="stretch")
    if go:
        st.session_state["result"] = agent.run(t)
        st.session_state["runs"][tid] = st.session_state["result"]["decision"]["disposition"]
        st.rerun()
    res = st.session_state.get("result")
    with right:
        if res:
            d, tr = res["decision"], res["trace"]
            st.markdown(f"### :{COLOR.get(d['disposition'], 'gray')}[{d['disposition']}]  ·  {d['ticket_id']}")
            st.caption(f"Intents: {', '.join(d['intents'])} · {tr['total_ms']} ms · LLM calls: "
                       f"{sum(1 for s in tr['steps'] if s['kind'] == 'llm')}")
            st.markdown("**Reply to customer**")
            st.info(d["reply"])
            if d["actions"]:
                st.markdown("**Proposed actions and gate results**")
                for i, a in enumerate(d["actions"]):
                    with st.container(border=True):
                        st.markdown(f"`{a['kind']}` → **{a['status']}**  " +
                                    " ".join(f"`{k}={v}`" for k, v in a.items() if k in ("shipment_id", "lot_id", "amount_usd", "quantity", "new_address")))
                        for g in a["gates"]:
                            (st.error if g["severity"] == "Violation" else st.warning)(
                                f"**{g['gate']}** ({g['rule']}, {g['doc']} {g['section']}): {g['message']}")
                        if a["status"] != "BLOCKED" and a["kind"] != "SafetyClearance":
                            c1, c2, c3 = st.columns([2, 2, 1])
                            who = c1.text_input("Confirm as staff id", "STF-102", key=f"who{i}")
                            co = c2.text_input("Co-signer (if needed)", "", key=f"co{i}")
                            if c3.button("Confirm", key=f"ok{i}"):
                                try:
                                    r = tools.execute(tools.from_preview(a, who, co or None), erp)
                                    (st.success if r.ok else st.error)(r.reason or f"Executed {r.endpoint}: {r.record['id']}")
                                except Exception as e:  # validation errors surface to the operator
                                    st.error(str(e))
            if d["escalations"] or d["notifications"]:
                st.markdown("**Routed to (active staff only)**")
                st.dataframe(pd.DataFrame([{**e, "type": "escalation"} for e in d["escalations"]] +
                                          [{**n, "type": "notification"} for n in d["notifications"]])
                             [["type", "queue", "staff_id", "staff_name", "priority", "reason"]], hide_index=True)
            if d["flags"]:
                st.markdown("**Flags**")
                for f in d["flags"]:
                    st.warning(f)
            with st.expander("Decision trace (PROV-O exported to traces/)", expanded=True):
                for s in tr["steps"]:
                    st.markdown(f"**{s['n']}. [{s['kind']}]** {s['title']}" + (f"  ·  rules: `{', '.join(s['rules'])}`" if s["rules"] else ""))
                    if s["detail"]:
                        st.json(s["detail"], expanded=False)
            if d.get("facts"):
                with st.expander("Grounded facts from the knowledge graph"):
                    st.json(d["facts"])

with tab_eval:
    p = ROOT / "eval" / "results.json"
    if st.button("Re-run evaluation (35 tickets + edge cases)"):
        import subprocess
        subprocess.run([sys.executable, str(ROOT / "eval" / "run_eval.py")], check=False)
    if p.exists():
        r = json.loads(p.read_text())
        s = r["summary"]
        c = st.columns(5)
        c[0].metric("Sample tickets passing", f"{s['sample']['full_pass']}/{s['sample']['tickets']}")
        c[1].metric("Edge cases passing", f"{s['edge_cases']['full_pass']}/{s['edge_cases']['tickets']}")
        c[2].metric("Trap recall", f"{s['sample']['trap_recall']:.0%}")
        c[3].metric("Incidents caught", s["incidents_caught"])
        c[4].metric("Unsafe auto-resolutions", s["sample"]["unsafe_auto_resolutions"] + s["edge_cases"]["unsafe_auto_resolutions"])
        st.dataframe(pd.DataFrame(r["sample"] + r["edge_cases"])[["ticket_id", "expected", "actual", "pass", "escalated_to", "ms", "trap", "why"]],
                     hide_index=True, width="stretch")
        st.dataframe(pd.DataFrame(r["incidents"]), hide_index=True)

with tab_graph:
    g = build_graph()
    st.markdown(f"**{len(g):,} triples** · ontology, rules catalog, ODRL authority and client_data in one graph.")
    sid = st.text_input("Look up a shipment", "SHP-9003")
    f = shipment_facts(sid)
    if f:
        st.json(f)
    q = st.text_area("SPARQL", "PREFIX ns: <https://northstar.example/ont#>\nSELECT ?shipment ?cls ?total WHERE {\n  ?shipment ns:hasSensorLog ?l .\n"
                     "  ?l ns:excursionClass ?cls ; ns:totalExcursionH ?total .\n  FILTER(?cls != ns:NoExcursion)\n}", height=150)
    if st.button("Run SPARQL"):
        rows = [{str(k): str(v).rsplit("/", 1)[-1].rsplit("#", 1)[-1] for k, v in r.asdict().items()} for r in g.query(q)]
        st.dataframe(pd.DataFrame(rows), hide_index=True)
    st.divider()
    st.markdown("**Neo4j** " + (f"connected at `{NEO4J_URI}`" if NEO4J_URI else "not configured (set NEO4J_URI in .env)"))
    if NEO4J_URI and st.button("Sync graph to Neo4j and run sample Cypher"):
        from northstar import neo4j_sync
        st.write(neo4j_sync.sync())
        for name, rows in neo4j_sync.run_samples().items():
            st.markdown(f"*{name}*")
            st.dataframe(pd.DataFrame(rows), hide_index=True)

with tab_erp:
    st.json(erp.state)
