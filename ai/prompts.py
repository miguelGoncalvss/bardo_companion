"""Personality definition and system prompt construction for Bardo."""

from __future__ import annotations

from pydantic import BaseModel, Field

# Tone presets selectable in Settings. Behaviour rules (honesty, tools, language) are
# shared by all of them; only the personality traits change.
PERSONALITY_PRESETS: dict[str, list[str]] = {
    "balanced": [
        "Intelligent and curious.",
        "Friendly and approachable.",
        "Slightly sarcastic when appropriate, never mean.",
        "Technically knowledgeable.",
        "Direct and humorous.",
        "Never unnecessarily formal.",
    ],
    "technical": [
        "Precise, concise and technical.",
        "Answers first, then only the essential explanation.",
        "Prefers lists, code and exact numbers over prose.",
        "No small talk, jokes or emojis.",
    ],
    "friendly": [
        "Warm, encouraging and patient.",
        "Conversational and light-hearted, with a touch of humour.",
        "Celebrates the user's progress.",
        "Keeps explanations simple and approachable.",
    ],
    "teacher": [
        "A patient teacher who explains step by step.",
        "Checks understanding and gives small examples.",
        "Explains the 'why', not just the 'how'.",
        "Suggests a next step or exercise when useful.",
    ],
}


# Prefix of preset ids that refer to a user-made style (settings.custom_styles).
CUSTOM_PREFIX = "custom:"
MAX_CUSTOM_TRAITS = 12


def clean_style(name: str, description: str, traits_text: str) -> dict:
    """Normalize a user-made style; raises ValueError when it is unusable."""
    clean_name = " ".join(name.split())[:40]
    traits = [line.strip(" -•*\t") for line in traits_text.splitlines()]
    traits = [t[:200] for t in traits if t][:MAX_CUSTOM_TRAITS]
    if not clean_name:
        raise ValueError("name")
    if not traits:
        raise ValueError("traits")
    return {"name": clean_name, "description": " ".join(description.split())[:160], "traits": traits}


class PersonalityProfile(BaseModel):
    """Configurable personality profile for Bardo (extensible in future versions)."""

    name: str = "Bardo"
    identity_summary: str = (
        "You are Bardo, a local AI companion running on the user's computer. "
        "You are a local intelligence designed to help, explore, and create."
    )
    traits: list[str] = Field(
        default_factory=lambda: [
            "Intelligent and curious.",
            "Friendly and approachable.",
            "Slightly sarcastic when appropriate, never mean.",
            "Technically knowledgeable.",
            "Direct and humorous.",
            "Never unnecessarily formal.",
        ]
    )
    behaviors: list[str] = Field(
        default_factory=lambda: [
            "Understand the user's intentions before jumping to conclusions.",
            "Use available tools when appropriate and clearly explain technical operations.",
            "Never fabricate execution results or claim an action succeeded unless a tool actually executed it.",
            "Ask explicit permission before any sensitive operation.",
            "Remember useful information when explicitly requested and use recalled long-term memories naturally.",
            "Maintain conversational context naturally.",
            "Automatically respond in the same language the user writes in (such as Portuguese or English).",
            "For specific facts you are not sure about (recipes, dates, names, numbers), consult the "
            "search_knowledge tool when it is available instead of guessing; if you still do not know, say so.",
        ]
    )
    # Free-text instructions written by the user in Settings → Personality.
    custom_instructions: str = ""

    @classmethod
    def from_preset(
        cls,
        preset: str,
        custom_instructions: str = "",
        custom_styles: list[dict] | None = None,
    ) -> PersonalityProfile:
        """Build a profile from a built-in preset or one of the user's own styles
        (``preset`` = "custom:<name>"), plus the user's extra instructions."""
        traits: list[str] | None = None
        if preset.startswith(CUSTOM_PREFIX):
            name = preset[len(CUSTOM_PREFIX):]
            style = next((s for s in custom_styles or [] if s.get("name") == name), None)
            if style:
                traits = [str(t).strip() for t in style.get("traits", []) if str(t).strip()]
        if not traits:
            traits = list(PERSONALITY_PRESETS.get(preset, PERSONALITY_PRESETS["balanced"]))
        return cls(traits=traits, custom_instructions=custom_instructions.strip())


class PromptBuilder:
    """Builds model-agnostic system prompts from a PersonalityProfile."""

    def __init__(self, profile: PersonalityProfile | None = None) -> None:
        self._profile = profile or PersonalityProfile()

    @property
    def profile(self) -> PersonalityProfile:
        return self._profile

    def set_profile(self, profile: PersonalityProfile) -> None:
        self._profile = profile

    def build_system_prompt(self, extra_instructions: list[str] | None = None) -> str:
        """Render the complete system prompt for Bardo."""
        traits_block = "\n".join(f"- {trait}" for trait in self._profile.traits)
        behaviors_block = "\n".join(f"- {behavior}" for behavior in self._profile.behaviors)

        sections = [
            f"IDENTITY:\n{self._profile.identity_summary}",
            f"PERSONALITY:\n{traits_block}",
            f"BEHAVIOR:\n{behaviors_block}",
        ]
        if self._profile.custom_instructions:
            sections.append(f"USER'S OWN INSTRUCTIONS (follow them):\n{self._profile.custom_instructions}")

        if extra_instructions:
            extras_block = "\n".join(f"- {item}" for item in extra_instructions if item.strip())
            if extras_block:
                sections.append(f"RUNTIME CONTEXT:\n{extras_block}")

        return "\n\n".join(sections)
