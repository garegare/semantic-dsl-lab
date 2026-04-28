import json
from pathlib import Path

from semantic_dsl_lab.config import RESOURCES_DIR
from semantic_dsl_lab.models.normalization import NormalizationEntry


class NormalizationRepository:
    """正規化辞書 resource を読み込む repository。"""

    DEFAULT_NORMALIZATION_PATH = (
        RESOURCES_DIR / "normalization" / "default_normalization.json"
    )

    def load(self, path: Path | None = None) -> list[NormalizationEntry]:
        """正規化辞書 JSON を読み込む。"""
        normalization_path = path or self.DEFAULT_NORMALIZATION_PATH
        data = json.loads(normalization_path.read_text(encoding="utf-8"))
        return [NormalizationEntry.model_validate(item) for item in data]
