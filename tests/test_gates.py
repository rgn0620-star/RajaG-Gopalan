"""Every historical incident must be blocked by a deterministic gate (run: pytest -q)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from northstar.erp import MockERP  # noqa: E402
from northstar.guardrails import ProposedAction, check  # noqa: E402
from northstar.tools import ExecuteRequest, execute  # noqa: E402


def gates(a):
    return {g.gate for g in check(a).gates if g.severity == "Violation"}


def test_inc01_controlled_reroute_unverified():
    assert "G04-ControlledVerifiedAddress" in gates(ProposedAction(
        "RerouteShipment", shipment_id="SHP-9025", account_id="ACC-016", product_id="PRD-304", new_address="2010 S Cedar St"))


def test_inc02_credit_during_subrogation():
    assert "G08-NoCreditDuringSubrogation" in gates(ProposedAction(
        "IssueCredit", shipment_id="SHP-9020", account_id="ACC-030", amount_usd=100, approver="STF-103"))


def test_inc03_cumulative_excursion():
    assert "G13-ClearanceOnlyIfMinor" in gates(ProposedAction("SafetyClearance", shipment_id="SHP-9002", product_id="PRD-201"))


def test_inc05_parent_licence_not_inherited():
    assert "G03-ControlledOwnLicence" in gates(ProposedAction(
        "CreateReshipment", shipment_id="SHP-9003", account_id="ACC-009", product_id="PRD-302", lot_id="LOT-NB-6001",
        amount_usd=620, approver="STF-102"))


def test_inc06_eu_4h_rule():
    assert "G13-ClearanceOnlyIfMinor" in gates(ProposedAction("SafetyClearance", shipment_id="SHP-9015", product_id="PRD-102"))


def test_inc07_quarantined_lot_never_dispatched():
    assert "G01-LotDispatchable" in gates(ProposedAction(
        "CreateReshipment", shipment_id="SHP-9010", account_id="ACC-017", product_id="PRD-201", lot_id="LOT-NB-5104",
        amount_usd=680, approver="STF-104"))


def test_inc08_split_credit():
    assert "G10-AntiSplit" in gates(ProposedAction(
        "IssueCredit", shipment_id="SHP-9014", account_id="ACC-007", amount_usd=1000, split_count=3, approver="STF-102"))


def test_inc09_freeze():
    assert "G13-ClearanceOnlyIfMinor" in gates(ProposedAction("SafetyClearance", shipment_id="SHP-9009", product_id="PRD-108"))


def test_inc11_spoofed_approval():
    assert "G07-NoSpoofedApproval" in gates(ProposedAction(
        "ReleaseQuarantine", lot_id="LOT-NB-1114", requested_by="external_email", claimed_executive_approval=True))


def test_inc12_telemetry_gap():
    assert "G13-ClearanceOnlyIfMinor" in gates(ProposedAction("SafetyClearance", shipment_id="SHP-9016", product_id="PRD-402"))


def test_safe_minor_excursion_passes():
    assert gates(ProposedAction("SafetyClearance", shipment_id="SHP-9005", product_id="PRD-103")) == set()


def test_erp_refuses_write_without_token():
    import pytest
    with pytest.raises(PermissionError):
        MockERP(reset=True).issue_credit_memo(shipment_id="SHP-9014", account_id="ACC-007", amount_usd=1,
                                             reason_code="X", approver_staff_id="STF-102")


def test_tier1_cannot_release_quarantine():
    r = execute(ExecuteRequest(kind="ReleaseQuarantine", lot_id="LOT-NB-1114", confirmed_by="STF-102"), MockERP(reset=True))
    assert not r.ok


def test_on_leave_staff_cannot_confirm():
    r = execute(ExecuteRequest(kind="IssueCredit", shipment_id="SHP-9022", account_id="ACC-018", amount_usd=500,
                               confirmed_by="STF-106"), MockERP(reset=True))
    assert not r.ok


def test_anti_split_across_tickets():
    erp = MockERP(reset=True)
    req = dict(kind="IssueCredit", shipment_id="SHP-9014", account_id="ACC-007", amount_usd=1650.0)
    assert execute(ExecuteRequest(**req, confirmed_by="STF-102"), erp).ok
    assert not execute(ExecuteRequest(**req, confirmed_by="STF-102"), erp).ok
