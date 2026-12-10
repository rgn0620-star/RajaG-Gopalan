"""Draft the customer reply. Templates by default; an LLM may only rephrase, never add facts."""
from __future__ import annotations

from .config import COMPLEX_MODEL, FAST_MODEL, USE_LLM

OPENERS = {
    "ANSWERED": "Thank you for your message.",
    "ACTION_PREVIEW": "Thank you, we have prepared your request.",
    "ESCALATED": "Thank you, your request has been routed to the right team.",
    "BLOCKED": "Thank you for contacting us. We have reviewed this against our safety and compliance rules.",
    "DECLINED": "Thank you for reaching out.",
    "NEEDS_INFO": "Thank you for your message.",
}


def template_reply(d) -> str:
    lines = [OPENERS.get(d.disposition, "Thank you.")] + d.say
    if d.escalations:
        names = ", ".join(sorted({e["staff_name"] or e["queue"] for e in d.escalations}))
        lines.append(f"Assigned to: {names}.")
    if d.citations:
        lines.append("Reference: " + "; ".join(d.citations[:4]) + ".")
    return "\n\n".join(lines)


def compose_reply(ticket, d, trace) -> str:
    draft = template_reply(d)
    if not USE_LLM:
        return draft
    model = COMPLEX_MODEL if len(d.intents) > 1 or d.disposition in ("BLOCKED", "ESCALATED") else FAST_MODEL
    try:
        import anthropic
        client = anthropic.Anthropic()
        resp = client.messages.create(
            model=model, max_tokens=2000, output_config={"effort": "low"},
            system=("Rewrite the DRAFT reply to a hospital pharmacy so it reads warmly and clearly. Keep every fact, "
                    "number, lot ID, name and reference exactly. Do not add facts, promises or advice. Output only the reply."),
            messages=[{"role": "user", "content": f"<draft>\n{draft}\n</draft>"}],
        )
        if resp.stop_reason == "refusal":
            return draft
        text = "".join(b.text for b in resp.content if b.type == "text").strip()
        trace.add("llm", f"Reply polished by {model}", {"input_tokens": resp.usage.input_tokens,
                                                         "output_tokens": resp.usage.output_tokens})
        return text or draft
    except Exception as e:
        why = "no API credentials" if isinstance(e, TypeError) else type(e).__name__
        trace.add("llm", f"LLM unavailable ({why}); template reply used")
        return draft
