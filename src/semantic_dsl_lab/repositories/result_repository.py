import json
from pathlib import Path

from semantic_dsl_lab.models.result_type import ResultType


class ResultRepository:
    """結果語辞書リソースを読み込む repository。"""

    def load(self, path: Path) -> list[ResultType]:
        """結果語辞書 JSON を読み込む。"""
        data = json.loads(path.read_text(encoding="utf-8"))
        return [ResultType.model_validate(item) for item in data]
