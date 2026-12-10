"""Command line demo.

  python -m northstar.cli run TKT-2026-1003        # one ticket, prints decision + trace
  python -m northstar.cli run-all                  # every ticket, one line each
  python -m northstar.cli ask "subject" "body" --account ACC-026
  python -m northstar.cli neo4j-sync               # push the graph to Neo4j and run sample Cypher
"""
from __future__ import annotations

import argparse
import json

from .agent import Agent
from .erp import MockERP
from .ingest import load_inbox, ticket_from_text

ICON = {"ANSWERED": "✅", "ACTION_PREVIEW": "📝", "ESCALATED": "📨", "BLOCKED": "⛔", "DECLINED": "🚫", "NEEDS_INFO": "❓"}


def show(p: dict, verbose: bool = True):
    d, tr = p["decision"], p["trace"]
    print(f"\n{ICON.get(d['disposition'], '')} {d['ticket_id']}  →  {d['disposition']}   intents={d['intents']}")
    for a in d["actions"]:
        print(f"   action {a['kind']:<18} {a['status']}")
        for g in a["gates"]:
            print(f"      {'BLOCK' if g['severity'] == 'Violation' else 'WARN '} {g['gate']}: {g['message']}")
    for e in d["escalations"]:
        print(f"   → escalate {e['queue']:<13} {e['staff_id']} {e['staff_name']}  [{e['priority']}]")
    for n in d["notifications"]:
        print(f"   → notify   {n['queue']:<13} {n['staff_id']} {n['staff_name']}")
    for f in d["flags"]:
        print(f"   ⚑ {f}")
    if verbose:
        print("\n--- reply ---\n" + d["reply"])
        print("\n--- trace ---")
        for s in tr["steps"]:
            rules = f"  rules={s['rules']}" if s["rules"] else ""
            print(f"  {s['n']:>2}. [{s['kind']:<8}] {s['title']}{rules}")
        print(f"  total {tr['total_ms']} ms")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="northstar")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run"); r.add_argument("ticket_id"); r.add_argument("--json", action="store_true")
    sub.add_parser("run-all")
    a = sub.add_parser("ask"); a.add_argument("subject"); a.add_argument("body"); a.add_argument("--account", default="")
    sub.add_parser("neo4j-sync")
    args = ap.parse_args(argv)

    if args.cmd == "neo4j-sync":
        from . import neo4j_sync
        print(neo4j_sync.sync())
        for name, rows in neo4j_sync.run_samples().items():
            print(f"\n## {name}")
            for row in rows:
                print("  ", row)
        return
    agent = Agent(MockERP(reset=True))
    if args.cmd == "ask":
        show(agent.run(ticket_from_text(args.subject, args.body, account_id=args.account)))
        return
    inbox = {t.ticket_id: t for t in load_inbox()}
    if args.cmd == "run":
        p = agent.run(inbox[args.ticket_id])
        print(json.dumps(p, indent=2, default=str)) if args.json else show(p)
    else:
        for t in inbox.values():
            show(agent.run(t), verbose=False)


if __name__ == "__main__":
    main()
