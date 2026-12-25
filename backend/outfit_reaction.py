"""Spontaneous in-character reaction when the user changes Amadeus's outfit.

Reuses chat.generate_greeting (local plain-Japanese + translation, native
Google :generateContent on Vertex/Gemini, shared prompt prefix, passing
thoughts, GreetingSuperseded when the user speaks first).
"""
from __future__ import annotations

# =============================================================================
#  TUNABLES
# =============================================================================

# Plain factual descriptions of each Live2D outfit so she knows what she is
# wearing now. Tone and length belong to personality.txt and closeness.
OUTFIT_DESCRIPTIONS: dict[str, str] = {
    "holly": (
        "your Holly in Merlot Christmas outfit — a merlot velvet coat with "
        "white snow-fur trim, gold buttons, a dark leather belt with a brass "
        "buckle, and a matching merlot Santa-style hat decorated with holly "
        "leaves, red berries, and a dangling white pom-pom"
    ),
    "buttoned": "your buttoned white lab coat",
    "coat": "your open white lab coat",
    "jacket": "your classic brown jacket with a white collared shirt and red necktie",
}

OUTFIT_INSTRUCTION: dict[str, str] = {
    "role": "system",
    "content": (
        "The user just changed your outfit in Settings. React naturally to "
        "what you are wearing now, as yourself. Do not recite the system message."
    ),
}

# =============================================================================


def normalize_outfit(value: object) -> str | None:
    """Return a known outfit ID or None."""
    if not isinstance(value, str):
        return None
    key = value.strip().lower()
    return key if key in OUTFIT_DESCRIPTIONS else None


def arrival_line(previous_outfit: str | None, current_outfit: str) -> str:
    """Prompt-only tail event telling her what outfit she was changed into."""
    curr = OUTFIT_DESCRIPTIONS[current_outfit]
    prev = OUTFIT_DESCRIPTIONS.get(previous_outfit or "")
    if prev and previous_outfit != current_outfit:
        return (
            f"[The user just changed your outfit from {prev} to {curr}. "
            "React naturally to the change and what you are wearing now, as yourself.]"
        )
    return (
        f"[The user just changed your outfit to {curr}. "
        "React naturally to what you are wearing now, as yourself.]"
    )
