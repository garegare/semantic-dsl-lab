import json
from pathlib import Path

from semantic_dsl_lab.config import RESOURCES_DIR
from semantic_dsl_lab.models.bootstrap import ConceptSeedEntry


class BootstrapSeedRepository:
    """bootstrap seed resource を読み込む repository。"""

    DEFAULT_CONCEPT_SEED_PATH = (
        RESOURCES_DIR / "bootstrap" / "seeds" / "api_security_concept_seed.json"
    )

    def load_concept_seeds(self, path: Path | None = None) -> list[ConceptSeedEntry]:
        """concept seed JSON を読み込む。"""
        seed_path = path or self.DEFAULT_CONCEPT_SEED_PATH
        data = json.loads(seed_path.read_text(encoding="utf-8"))
        return [ConceptSeedEntry.model_validate(item) for item in data]
