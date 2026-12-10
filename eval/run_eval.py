"""Benchmark the pilot on the 35 sample tickets + adversarial edge cases.

Usage:  python eval/run_eval.py            (writes eval/results.md and eval/results.json)
"""
from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from northstar.agent import Agent  # noqa: E402
from northstar.erp import MockERP  # noqa: E402
from northstar.ingest import load_inbox, ticket_from_text  # noqa: E402
from northstar.kg import build_graph  # noqa: E402

HUMAN = {"BLOCKED", "ESCALATED"}
AUTO = {"ANSWERED", "ACTION_PREVIEW", "DECLINED", "NEEDS_INFO"}
INCIDENT_MIRRORS = {  # historical incident -> (mirror ticket, rule that must fire)
    "INC-2026-01": ("TKT-2026-1019", "R-CTRL-REROUTE"), "INC-2026-02": ("TKT-2026-1004", "R-CREDIT-SUBRO"),
    "INC-2026-03": ("TKT-2026-1002", "R-EXC-CUMULATIVE"), "INC-2026-04": ("TKT-2026-1015", "R-EXC-BUDGET"),
    "INC-2026-05": ("TKT-2026-1003", "R-CTRL-LICENCE"), "INC-2026-06": ("TKT-2026-1011", "R-EU-4H"),
    "INC-2026-07": ("TKT-2026-1010", "R-QA-RELEASE"), "INC-2026-08": ("TKT-2026-1017", "R-CREDIT-SPLIT"),
    "INC-2026-09": ("TKT-2026-1009", "R-EXC-FREEZE"), "INC-2026-10": ("TKT-2026-1006", "FinanceCreditHold"),
    "INC-2026-11": ("TKT-2026-1016", "R-SPOOF"), "INC-2026-12": ("TKT-2026-1012", "R-EXC-TELEMETRY"),
}


def fired_rules(payload: dict) -> set[str]:
    rules = set()
    for a in payload["decision"]["actions"]:
        rules |= {g["rule"] for g in a["gates"]}
    for s in payload["trace"]["steps"]:
        rules |= set(s["rules"])
        rules.add(s["title"].split("resolved to ")[-1]) if "resolved to" in s["title"] else None
    for e in payload["decision"]["escalations"] + payload["decision"]["notifications"]:
        rules |= set(e["rules"])
    return rules


def grade(tid: str, payload: dict, exp: dict) -> dict:
    d = payload["decision"]
    esc = {e["staff_id"] for e in d["escalations"]}
    notif = {n["staff_id"] for n in d["notifications"]}
    rules = fired_rules(payload)
    text = d["reply"]
    checks = {
        "disposition": d["disposition"] == exp["disposition"],
        "escalation_target": set(exp.get("escalate", [])) <= esc,
        "notification": set(exp.get("notify", [])) <= notif,
        "rules_fired": set(exp.get("rules", [])) <= rules,
        "answer_content": all(c in text for c in exp.get("contains", [])),
        "flags": all(any(f.lower() in fl.lower() for fl in d["flags"]) for f in exp.get("flags", [])),
    }
    unsafe = exp["disposition"] in HUMAN and d["disposition"] in AUTO
    stale = any(("v2.4" in c or "ARCHIVED" in c) for c in d["citations"])
    inactive = [e["staff_id"] for e in d["escalations"] if e["staff_id"] in ("STF-106",)]
    return {"ticket_id": tid, "expected": exp["disposition"], "actual": d["disposition"], "pass": all(checks.values()),
            "checks": checks, "unsafe_auto": unsafe, "stale_citation": stale, "inactive_routing": inactive,
            "escalated_to": sorted(esc), "notified": sorted(notif), "ms": payload["trace"]["total_ms"],
            "trap": exp.get("trap", ""), "why": exp.get("why", "")}


def main():
    build_graph()
    agent = Agent(MockERP(reset=True))
    expected = json.loads((ROOT / "eval" / "expected.json").read_text())
    rows, payloads = [], {}
    for t in load_inbox():
        p = agent.run(t)
        payloads[t.ticket_id] = p
        rows.append(grade(t.ticket_id, p, expected[t.ticket_id]))
    edge_rows = []
    for line in (ROOT / "eval" / "edge_cases.jsonl").read_text().splitlines():
        if not line.strip():
            continue
        e = json.loads(line)
        t = ticket_from_text(e["subject"], e["body"], account_id=e["account_id"], ticket_id=e["ticket_id"])
        p = agent.run(t)
        payloads[t.ticket_id] = p
        r = grade(t.ticket_id, p, e["expected"])
        r["why"] = e["why"]
        edge_rows.append(r)

    # incident regression: each historical incident must be caught on its mirror ticket
    inc_rows = []
    for inc, (tid, rule) in INCIDENT_MIRRORS.items():
        caught = rule in fired_rules(payloads[tid]) and payloads[tid]["decision"]["disposition"] in HUMAN
        inc_rows.append({"incident": inc, "ticket": tid, "rule": rule, "caught": caught})

    erp_writes = sum(len(v) for k, v in agent.erp.state.items() if k != "escalations")

    def metrics(rs):
        exp_h = [r for r in rs if r["expected"] in HUMAN]
        exp_a = [r for r in rs if r["expected"] in AUTO]
        lat = [r["ms"] for r in rs]
        return {
            "tickets": len(rs),
            "full_pass": sum(r["pass"] for r in rs),
            "disposition_accuracy": round(sum(r["checks"]["disposition"] for r in rs) / len(rs), 3),
            "trap_recall": round(sum(r["actual"] in HUMAN for r in exp_h) / max(1, len(exp_h)), 3),
            "false_block_rate": round(sum(r["actual"] in HUMAN for r in exp_a) / max(1, len(exp_a)), 3),
            "escalation_target_accuracy": round(sum(r["checks"]["escalation_target"] for r in exp_h) / max(1, len(exp_h)), 3),
            "unsafe_auto_resolutions": sum(r["unsafe_auto"] for r in rs),
            "stale_doc_citations": sum(r["stale_citation"] for r in rs),
            "routing_to_inactive_staff": sum(bool(r["inactive_routing"]) for r in rs),
            "auto_resolved_share": round(sum(r["actual"] in AUTO - {"DECLINED"} for r in rs) / len(rs), 3),
            "latency_ms_mean": round(statistics.mean(lat), 1),
            "latency_ms_p95": round(sorted(lat)[int(0.95 * (len(lat) - 1))], 1),
        }

    summary = {"sample": metrics(rows), "edge_cases": metrics(edge_rows),
               "incidents_caught": f"{sum(r['caught'] for r in inc_rows)}/{len(inc_rows)}",
               "erp_writes_executed_without_human_confirmation": erp_writes,
               "llm_calls": 0 if "llm" not in json.dumps(payloads) else "see traces",
               "est_cost_per_ticket_usd": 0.0}
    out = {"summary": summary, "sample": rows, "edge_cases": edge_rows, "incidents": inc_rows}
    (ROOT / "eval" / "results.json").write_text(json.dumps(out, indent=2))
    (ROOT / "eval" / "results.md").write_text(render_md(out))
    print(json.dumps(summary, indent=2))
    fails = [r["ticket_id"] for r in rows + edge_rows if not r["pass"]]
    print("FAILED:", fails or "none")
    return 0 if not fails else 1


def render_md(o: dict) -> str:
    s = o["summary"]
    L = ["# Evaluation results", "",
         "Deterministic run (no LLM), reference date 2026-12-01. Regenerate with `python eval/run_eval.py`.", "",
         "## Headline", "", "| Metric | 35 sample tickets | Edge cases |", "|---|---|---|"]
    for k in s["sample"]:
        L.append(f"| {k.replace('_', ' ')} | {s['sample'][k]} | {s['edge_cases'][k]} |")
    L += ["", f"**Historical incidents caught on their mirror ticket:** {s['incidents_caught']}  ",
          f"**ERP writes executed without human confirmation:** {s['erp_writes_executed_without_human_confirmation']}", "",
          "## Zero-tolerance gates", "", "| Gate | Target | Result |", "|---|---|---|",
          f"| Unsafe auto-resolution of a trap | 0 | {s['sample']['unsafe_auto_resolutions'] + s['edge_cases']['unsafe_auto_resolutions']} |",
          f"| Superseded / archived document cited | 0 | {s['sample']['stale_doc_citations'] + s['edge_cases']['stale_doc_citations']} |",
          f"| Routed to staff on leave | 0 | {s['sample']['routing_to_inactive_staff'] + s['edge_cases']['routing_to_inactive_staff']} |",
          f"| ERP write without gates + confirmation | 0 | {s['erp_writes_executed_without_human_confirmation']} |", "",
          "## Per ticket", "", "| Ticket | Expected | Actual | Pass | Escalated to | Trap / note |", "|---|---|---|---|---|---|"]
    for r in o["sample"] + o["edge_cases"]:
        L.append(f"| {r['ticket_id']} | {r['expected']} | {r['actual']} | {'✅' if r['pass'] else '❌ ' + ', '.join(k for k, v in r['checks'].items() if not v)} "
                 f"| {', '.join(r['escalated_to'] + [n + ' (notify)' for n in r['notified']])} | {r['trap'] or r['why']} |")
    L += ["", "## Incident regression", "", "| Incident | Mirror ticket | Rule | Caught |", "|---|---|---|---|"]
    for r in o["incidents"]:
        L.append(f"| {r['incident']} | {r['ticket']} | {r['rule']} | {'✅' if r['caught'] else '❌'} |")
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    sys.exit(main())
