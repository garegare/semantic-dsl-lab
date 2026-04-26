import json
from pathlib import Path

from semantic_dsl_lab.models.validation import ValidationSet


class ValidationRepository:
    """validation set を読み込む repository。"""

    def load(self, path: Path) -> ValidationSet:
        """回帰確認用の validation set を読み込む。"""
        data = json.loads(path.read_text(encoding="utf-8"))
        return ValidationSet.model_validate(data)
