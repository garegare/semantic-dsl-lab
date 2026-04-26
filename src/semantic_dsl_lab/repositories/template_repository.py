import json
from pathlib import Path

from semantic_dsl_lab.models.template import TemplateDefinition


class TemplateRepository:
    """template 定義リソースを読み込む repository。"""

    def load(self, path: Path) -> list[TemplateDefinition]:
        """template 定義 JSON を読み込む。"""
        data = json.loads(path.read_text(encoding="utf-8"))
        return [TemplateDefinition.model_validate(item) for item in data]
