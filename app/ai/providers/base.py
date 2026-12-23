"""Abstract AI provider interface.

The application talks to this interface only. A real provider can be added
later by implementing the same methods — no application redesign needed.
Every provider must declare whether its output is simulated.
"""
from abc import ABC, abstractmethod


class AIProvider(ABC):
    provider_id: str = "unknown"
    is_simulated: bool = True

    @abstractmethod
    def generate_draft(self, inputs: dict, skill_text: str) -> str:
        """Skill 01 — draft proposal from requirement inputs."""

    @abstractmethod
    def critique(self, draft: str, mandate: str, skill_text: str) -> list[dict]:
        """Skill 02 — critique findings (MAJ / MIN)."""

    @abstractmethod
    def verify_and_format(self, draft: str, findings: list[dict], skill_text: str) -> dict:
        """Skill 03 — verification gate decision + formatted draft."""
