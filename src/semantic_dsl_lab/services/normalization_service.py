import re

from semantic_dsl_lab.models.normalization import NormalizationEntry, NormalizationTarget
from semantic_dsl_lab.repositories.normalization_repository import NormalizationRepository


class NormalizationService:
    """rule-based 正規化辞書を引く service。"""

    def __init__(self, entries: list[NormalizationEntry] | None = None) -> None:
        self.entries = entries or NormalizationRepository().load()

    @staticmethod
    def _normalize_key(text: str) -> str:
        return re.sub(r"\s+", " ", text.strip().lower())

    def normalize_surface(self, text: str, target: NormalizationTarget) -> str:
        normalized_text = self._normalize_key(text)
        if not normalized_text:
            return text.strip()
        for entry in self.entries:
            if target not in entry.targets:
                continue
            surfaces = [entry.canonical, *entry.variants]
            if any(self._normalize_key(surface) == normalized_text for surface in surfaces):
                return entry.canonical
        return text.strip()

    def expand_aliases(
        self,
        surfaces: list[str],
        target: NormalizationTarget,
    ) -> list[str]:
        expanded: list[str] = []
        normalized_inputs = {
            self._normalize_key(surface) for surface in surfaces if self._normalize_key(surface)
        }
        for surface in surfaces:
            if surface and surface not in expanded:
                expanded.append(surface)
        for entry in self.entries:
            if target not in entry.targets:
                continue
            entry_surfaces = [entry.canonical, *entry.variants]
            normalized_entry_surfaces = {
                self._normalize_key(surface) for surface in entry_surfaces if surface
            }
            if not normalized_inputs.intersection(normalized_entry_surfaces):
                continue
            for surface in entry_surfaces:
                if surface and surface not in expanded:
                    expanded.append(surface)
        return expanded
