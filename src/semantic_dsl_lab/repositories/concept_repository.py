import json
from pathlib import Path

from semantic_dsl_lab.models.concept import Concept


class ConceptRepository:
    """概念辞書リソースを読み込む repository。"""

    def load(self, path: Path) -> list[Concept]:
        """概念辞書 JSON を読み込んで Concept 一覧へ変換する。"""
        data = json.loads(path.read_text(encoding="utf-8"))
        return [Concept.model_validate(item) for item in data]
