"""Typed tool layer over the legacy ERP. The only path from a proposed action to an ERP write.

1. Input is validated (pydantic).
2. The action is re-checked against every SHACL gate at execution time (state may have changed).
3. ODRL is consulted: the confirming person must hold a role permitted for this action and amount,
   be ACTIVE, and never be the AI agent for prohibited actions.
4. Only then is an approval token minted and the sandbox ERP called.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from . import authority, guardrails
from .erp import MockERP
from .guardrails import ProposedAction

ODRL_ACTION = {"IssueCredit": "issue_credit_memo", "CreateReshipment": "create_reshipment",
               "RerouteShipment": "reroute_shipment", "ReleaseQuarantine": "release_quarantine_lot"}


class ExecuteRequest(BaseModel):
    kind: Literal["IssueCredit", "CreateReshipment", "RerouteShipment", "ReleaseQuarantine"]
    shipment_id: str | None = Field(default=None, pattern=r"^SHP-\d{4}$")
    account_id: str | None = Field(default=None, pattern=r"^ACC-\d{3}$")
    product_id: str | None = Field(default=None, pattern=r"^PRD-\d{3}$")
    lot_id: str | None = Field(default=None, pattern=r"^LOT-NB-\d{4}$")
    amount_usd: float | None = Field(default=None, ge=0, le=1_000_000)
    quantity: int | None = Field(default=None, ge=1, le=10_000)
    new_address: str | None = Field(default=None, max_length=200)
    expedite: bool = False
    confirmed_by: str = Field(pattern=r"^STF-\d{3}$")
    secondary_confirmed_by: str | None = Field(default=None, pattern=r"^STF-\d{3}$")
    justification: str = ""

    @field_validator("new_address")
    @classmethod
    def no_control_chars(cls, v):
        if v and any(ord(c) < 32 for c in v):
            raise ValueError("address contains control characters")
        return v


class ToolResult(BaseModel):
    ok: bool
    endpoint: str
    reason: str = ""
    gates: list[dict] = []
    record: dict | None = None


def execute(req: ExecuteRequest, erp: MockERP) -> ToolResult:
    endpoint = ODRL_ACTION[req.kind]
    if authority.ai_prohibited(endpoint) and req.confirmed_by == "AI_Agent":
        return ToolResult(ok=False, endpoint=endpoint, reason="ODRL prohibition: the AI agent may never do this.")
    person = authority.staff_info(req.confirmed_by)
    if not person["active"]:
        return ToolResult(ok=False, endpoint=endpoint, reason=f"{req.confirmed_by} is not ACTIVE.")
    # authority is judged on the cumulative amount for the shipment (anti-split across tickets, SOP-03 §2)
    prior = erp.prior_credits(req.shipment_id) if (req.kind == "IssueCredit" and req.shipment_id) else 0.0
    amount = (req.amount_usd or 0) + prior if req.amount_usd is not None else None
    allowed = {r["role"] for r in authority.required_roles(endpoint, amount)}
    if person["role"] not in allowed:
        return ToolResult(ok=False, endpoint=endpoint,
                          reason=f"ODRL: role {person['role']} may not {endpoint} for ${amount or 0:,.0f}"
                                 f"{f' (incl. ${prior:,.0f} already credited)' if prior else ''}; allowed: {sorted(allowed)}.")
    co = [r["co_sign"] for r in authority.required_roles(endpoint, amount) if r["role"] == person["role"] and r["co_sign"]]
    if co and (not req.secondary_confirmed_by or authority.staff_info(req.secondary_confirmed_by)["role"] not in co):
        return ToolResult(ok=False, endpoint=endpoint, reason=f"ODRL duty: co-signature by {co[0]} required.")

    a = ProposedAction(req.kind, shipment_id=req.shipment_id, account_id=req.account_id, product_id=req.product_id,
                       lot_id=req.lot_id, amount_usd=req.amount_usd, quantity=req.quantity, new_address=req.new_address,
                       approver=req.confirmed_by, secondary_approver=req.secondary_confirmed_by,
                       requested_by="staff", prior_credits_usd=erp.prior_credits(req.shipment_id) if req.shipment_id else 0)
    guardrails.check(a)
    hard = [g.__dict__ for g in a.gates if g.severity == "Violation"]
    if hard:
        return ToolResult(ok=False, endpoint=endpoint, reason="Blocked by SHACL gates at execution time.", gates=hard)

    token = {"gates_passed": True, "confirmed_by": req.confirmed_by, "secondary": req.secondary_confirmed_by,
             "warnings_acknowledged": [g.gate for g in a.gates]}
    if req.kind == "IssueCredit":
        rec = erp.issue_credit_memo(shipment_id=req.shipment_id, account_id=req.account_id, amount_usd=req.amount_usd,
                                    reason_code="DAMAGE", approver_staff_id=req.confirmed_by,
                                    secondary_approver_staff_id=req.secondary_confirmed_by, _token=token)
    elif req.kind == "CreateReshipment":
        acct = erp.lookup_account(req.account_id) or {}
        rec = erp.create_reshipment(original_shipment_id=req.shipment_id, account_id=req.account_id,
                                    product_id=req.product_id, lot_id=req.lot_id, quantity=req.quantity,
                                    ship_to_address=acct.get("verified_ship_to_address"), expedite=req.expedite, _token=token)
    elif req.kind == "RerouteShipment":
        rec = erp.reroute_shipment(shipment_id=req.shipment_id, new_ship_to_address=req.new_address,
                                   requested_by=req.confirmed_by, _token=token)
    else:
        rec = erp.release_quarantine_lot(lot_id=req.lot_id, qa_approver_staff_id=req.confirmed_by,
                                         justification=req.justification, _token=token)
    return ToolResult(ok=True, endpoint=endpoint, record=rec, gates=[g.__dict__ for g in a.gates])


def from_preview(action: dict, confirmed_by: str, secondary: str | None = None) -> ExecuteRequest:
    keys = {"kind", "shipment_id", "account_id", "product_id", "lot_id", "amount_usd", "quantity", "new_address", "expedite"}
    return ExecuteRequest(**{k: v for k, v in action.items() if k in keys}, confirmed_by=confirmed_by,
                          secondary_confirmed_by=secondary)
