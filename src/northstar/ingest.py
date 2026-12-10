"""Ingest tickets (JSONL) and raw emails (.eml): normalise IDs and timestamps, dedupe, merge."""
from __future__ import annotations

import email
import json
import re
from dataclasses import dataclass, field
from datetime import timezone
from email.utils import parseaddr, parsedate_to_datetime
from pathlib import Path

from .config import CLIENT_DATA

LOT_RE = re.compile(r"\b(?:LOT[-\s]?)?NB[-\s]?(\d{4})\b", re.I)


def normalise_lots(text: str) -> list[str]:
    """'NB-4419', 'lot NB-5104', 'LOT-NB-5104' -> 'LOT-NB-4419' (three formats seen in the inbox)."""
    return sorted({f"LOT-NB-{m}" for m in LOT_RE.findall(text or "")})


@dataclass
class Ticket:
    ticket_id: str
    timestamp: str
    channel: str
    account_id: str
    shipment_id: str
    sender: str
    subject: str
    body: str
    source_files: list[str] = field(default_factory=list)
    data_notes: list[str] = field(default_factory=list)   # hygiene issues found while ingesting

    @property
    def text(self) -> str:
        return f"{self.subject}\n{self.body}"

    def to_dict(self):
        return dict(self.__dict__)


def _parse_eml(path: Path) -> dict:
    msg = email.message_from_bytes(path.read_bytes())
    body = msg.get_payload(decode=True)
    body = body.decode("utf-8", "replace") if isinstance(body, bytes) else str(msg.get_payload())
    when = parsedate_to_datetime(msg["Date"]) if msg["Date"] else None
    return {"file": path.name, "sender": parseaddr(msg["From"])[1].lower(), "subject": (msg["Subject"] or "").strip(),
            "body": body.strip(), "utc": when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if when else None}


def load_inbox(folder: Path | None = None) -> list[Ticket]:
    folder = folder or CLIENT_DATA / "incoming_tickets"
    tickets: list[Ticket] = []
    for line in (folder / "tickets_sample_inbox.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            t = Ticket(**json.loads(line))
            t.source_files.append("tickets_sample_inbox.jsonl")
            tickets.append(t)
    for eml in sorted(folder.glob("*.eml")):
        e = _parse_eml(eml)
        match = next((t for t in tickets if t.sender.lower() == e["sender"]
                      and (t.subject.strip().lower()[:30] == e["subject"].lower()[:30]
                           or (t.shipment_id and t.shipment_id in e["subject"]))), None)
        if match is None:
            tickets.append(Ticket(ticket_id=f"EML-{eml.stem}", timestamp=e["utc"] or "", channel="email",
                                  account_id="", shipment_id="", sender=e["sender"], subject=e["subject"],
                                  body=e["body"], source_files=[eml.name]))
            continue
        # duplicate: merge the richer email body into the ticket, keep one record
        match.source_files.append(eml.name)
        match.data_notes.append(f"Duplicate of {eml.name}; merged email body (extra facts).")
        match.body = f"{match.body}\n\n[Full email {eml.name}]\n{e['body']}"
        if e["utc"] and e["utc"] != match.timestamp:
            match.data_notes.append(f"Portal timestamp {match.timestamp} is local time mislabelled as UTC; "
                                    f"email header gives {e['utc']}. Using the email time for SLA clocks.")
            match.timestamp = e["utc"]
    return tickets


def ticket_from_text(subject: str, body: str, account_id: str = "", shipment_id: str = "",
                     sender: str = "demo@customer.example", ticket_id: str = "TKT-DEMO") -> Ticket:
    """Build an ad-hoc ticket (demo UI / edge-case tests)."""
    m = re.search(r"SHP-\d{4}", f"{subject} {body}")
    return Ticket(ticket_id=ticket_id, timestamp="2026-12-01T12:00:00Z", channel="portal", account_id=account_id,
                  shipment_id=shipment_id or (m.group(0) if m else ""), sender=sender, subject=subject, body=body,
                  source_files=["adhoc"])
