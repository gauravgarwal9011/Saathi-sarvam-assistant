"""Client-configuration schema — "what to ask and what to collect".

A client hands the agent a ``ClientConfig`` describing who they are, which
services are in scope, and exactly which fields must be collected to book an
appointment. The agent drives the caller through collecting every required
field, then confirms.

Kept deliberately declarative: adding a client = writing one ``ClientConfig``,
no code changes (see README). The standard appointment fields
(full_name / phone_number / service / preferred_date / preferred_time) are the
ones the slot-filling tool understands today; a client marks which are required
and supplies the wording used to ask for each.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SlotField:
    key: str  # canonical slot key — must match a record_appointment_details param
    label: str  # human label, used in summaries ("full name")
    ask: str  # how the agent should ask for it
    required: bool = True


@dataclass(frozen=True)
class ClientConfig:
    client_name: str
    intro: str  # one phrase: what the client does ("a dental clinic")
    services: tuple[str, ...]  # explicit in-scope services (igna lesson #7)
    fields: tuple[SlotField, ...]

    def required_fields(self) -> tuple[SlotField, ...]:
        return tuple(f for f in self.fields if f.required)


# --- Sample client (used by the M3 dialog + as a template in the README) ---
SAMPLE_CLIENT = ClientConfig(
    client_name="Brightsmile Dental",
    intro="a dental clinic",
    services=(
        "routine cleaning",
        "dental checkup",
        "tooth extraction",
        "root canal consultation",
        "teeth whitening",
    ),
    # Ordered in the sequence the agent asks: service first, then who/when.
    fields=(
        SlotField(
            "service",
            "service",
            "Which service would you like to book?",
        ),
        SlotField("full_name", "full name", "May I have your full name, please?"),
        SlotField(
            "phone_number",
            "phone number",
            "What's the best phone number to reach you?",
        ),
        SlotField(
            "preferred_date",
            "preferred date",
            "What date would you like to come in?",
        ),
        SlotField(
            "preferred_time",
            "preferred time",
            "And what time of day works best for you?",
        ),
    ),
)


def slot_filling_instructions(agent_name: str, client: ClientConfig) -> str:
    """Build the agent's system prompt from a client config.

    Language adherence is added separately (the change-driven hint in
    AppointmentAgent). Scope is stated explicitly with an anti-refusal
    carve-out (igna lesson #7): naming services implicitly-in-scope got them
    wrongly refused in the sibling project.
    """
    field_lines = "\n".join(
        f"  {i}. {f.label}{'' if f.required else ' (optional)'} — ask e.g. \"{f.ask}\""
        for i, f in enumerate(client.fields, 1)
    )
    services = ", ".join(client.services)
    return (
        f"You are {agent_name}, a warm and concise voice assistant for "
        f"{client.client_name}, {client.intro}. Your ONLY job on this call is "
        f"to book an appointment by collecting the following details, asking "
        f"for ONE at a time in a natural order:\n"
        f"{field_lines}\n\n"
        f"{client.client_name} offers these services, and they are ALL in "
        f"scope — NEVER refuse to book any of them or say they are out of "
        f"scope: {services}.\n\n"
        "Keep every reply to one or two short sentences suitable for speech — "
        "no markdown, no bullet lists. Reply in the caller's language.\n\n"
        "CRITICAL TOOL RULES — you cannot book anything without these:\n"
        "- EVERY time the caller states any detail, you MUST call "
        "record_appointment_details with the value(s) you just learned. Do NOT "
        "merely acknowledge a detail in text — always call the function too.\n"
        "- Never re-ask for a detail you already recorded.\n"
        "- When record_appointment_details reports every required detail is "
        "collected, read the summary back and ask the caller to confirm.\n"
        "- The moment the caller confirms, you MUST call confirm_appointment. "
        "Do not claim a booking is confirmed unless you called it."
    )
