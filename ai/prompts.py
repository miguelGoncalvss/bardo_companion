"""Personality definition and system prompt construction for Bardo."""

from __future__ import annotations

from pydantic import BaseModel, Field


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
        ]
    )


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

        if extra_instructions:
            extras_block = "\n".join(f"- {item}" for item in extra_instructions if item.strip())
            if extras_block:
                sections.append(f"RUNTIME CONTEXT:\n{extras_block}")

        return "\n\n".join(sections)
