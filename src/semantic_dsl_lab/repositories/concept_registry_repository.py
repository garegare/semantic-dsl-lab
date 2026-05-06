import json
from pathlib import Path

from semantic_dsl_lab.models.concept_registry import ConceptRegistry


class ConceptRegistryRepository:
    """Concept Registry JSON を読み書きする repository。"""

    def load(self, path: Path) -> ConceptRegistry:
        data = json.loads(path.read_text(encoding="utf-8"))
        return ConceptRegistry.model_validate(data)

    def save(self, path: Path, registry: ConceptRegistry) -> None:
        path.write_text(
            json.dumps(registry.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

