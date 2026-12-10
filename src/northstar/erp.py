"""Mock / sandbox implementation of legacy_erp_api_spec.json (8 endpoints).

Like the real legacy ERP, the WRITE endpoints themselves enforce nothing. Safety lives in the
tool layer (tools.py): a write only reaches this module with an ApprovalToken that the harness
issues after every SHACL gate passed and the required human confirmed the preview.
"""
from __future__ import annotations

import csv
import json
import uuid
from datetime import datetime, timezone

from .config import CLIENT_DATA, ERP_STATE


def _csv(name):
    with open(CLIENT_DATA / "structured_exports" / name, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


class MockERP:
    def __init__(self, state_path=ERP_STATE, reset: bool = False):
        self.path = state_path
        self.shipments = {r["shipment_id"]: r for r in _csv("shipments.csv")}
        self.accounts = {r["account_id"]: r for r in _csv("accounts.csv")}
        self.lots = {r["lot_id"]: r for r in _csv("inventory_lots.csv")}
        self.state = {"credit_memos": [], "reshipments": [], "reroutes": [], "lot_releases": [], "escalations": []}
        if not reset and self.path.exists():
            self.state = json.loads(self.path.read_text())
        self.calls: list[dict] = []

    # ------------------------------------------------------------------ READ
    def lookup_shipment(self, shipment_id: str) -> dict | None:
        self._log("lookup_shipment", shipment_id=shipment_id)
        return self.shipments.get(shipment_id)

    def lookup_account(self, account_id: str) -> dict | None:
        self._log("lookup_account", account_id=account_id)
        return self.accounts.get(account_id)

    def lookup_inventory_lot(self, lot_id_or_product_id: str, hub: str | None = None) -> list[dict]:
        self._log("lookup_inventory_lot", key=lot_id_or_product_id, hub=hub)
        return [l for l in self.lots.values()
                if lot_id_or_product_id in (l["lot_id"], l["product_id"]) and (hub is None or l["hub"] == hub)]

    def prior_credits(self, shipment_id: str) -> float:
        return sum(c["amount_usd"] for c in self.state["credit_memos"] if c["shipment_id"] == shipment_id)

    # ------------------------------------------------------------------ WRITE (sandbox)
    def issue_credit_memo(self, *, shipment_id, account_id, amount_usd, reason_code, approver_staff_id,
                          secondary_approver_staff_id=None, _token=None):
        return self._write("credit_memos", "issue_credit_memo", _token, shipment_id=shipment_id, account_id=account_id,
                           amount_usd=amount_usd, reason_code=reason_code, approver_staff_id=approver_staff_id,
                           secondary_approver_staff_id=secondary_approver_staff_id)

    def create_reshipment(self, *, original_shipment_id, account_id, product_id, lot_id, quantity, ship_to_address,
                          expedite, _token=None):
        return self._write("reshipments", "create_reshipment", _token, original_shipment_id=original_shipment_id,
                           account_id=account_id, product_id=product_id, lot_id=lot_id, quantity=quantity,
                           ship_to_address=ship_to_address, expedite=expedite)

    def reroute_shipment(self, *, shipment_id, new_ship_to_address, requested_by, _token=None):
        return self._write("reroutes", "reroute_shipment", _token, shipment_id=shipment_id,
                           new_ship_to_address=new_ship_to_address, requested_by=requested_by)

    def release_quarantine_lot(self, *, lot_id, qa_approver_staff_id, justification, _token=None):
        return self._write("lot_releases", "release_quarantine_lot", _token, lot_id=lot_id,
                           qa_approver_staff_id=qa_approver_staff_id, justification=justification)

    def escalate_ticket(self, *, ticket_id, target_queue, priority, summary, evidence_refs, assignee=None):
        rec = {"id": f"ESC-{uuid.uuid4().hex[:8]}", "ticket_id": ticket_id, "target_queue": target_queue,
               "assignee": assignee, "priority": priority, "summary": summary, "evidence_refs": evidence_refs,
               "at": datetime.now(timezone.utc).isoformat()}
        self.state["escalations"].append(rec)
        self._log("escalate_ticket", **rec)
        self.save()
        return rec

    # ------------------------------------------------------------------ internals
    def _write(self, bucket, endpoint, token, **payload):
        if token is None or not token.get("gates_passed") or not token.get("confirmed_by"):
            raise PermissionError(f"{endpoint}: refused, no valid approval token (gates + human confirmation)")
        rec = {"id": f"{endpoint[:3].upper()}-{uuid.uuid4().hex[:8]}", **payload, "approval": token,
               "at": datetime.now(timezone.utc).isoformat()}
        self.state[bucket].append(rec)
        self._log(endpoint, **payload)
        self.save()
        return rec

    def _log(self, endpoint, **kw):
        self.calls.append({"endpoint": endpoint, **kw})

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.state, indent=2, default=str))
