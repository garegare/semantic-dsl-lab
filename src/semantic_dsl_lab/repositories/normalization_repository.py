import json
from pathlib import Path

from semantic_dsl_lab.config import RESOURCES_DIR
from semantic_dsl_lab.models.normalization import NormalizationCluster


class NormalizationRepository:
    """正規化 cluster resource を読み込む repository。"""

    DEFAULT_NORMALIZATION_DIR = RESOURCES_DIR / "normalization"

    def load(self, path: Path | None = None) -> list[NormalizationCluster]:
        """正規化 cluster JSON を読み込む。"""
        normalization_path = path or self.DEFAULT_NORMALIZATION_DIR
        if normalization_path.is_dir():
            paths = sorted(normalization_path.glob("*.json"))
            data = [
                item
                for json_path in paths
                for item in json.loads(json_path.read_text(encoding="utf-8"))
            ]
        else:
            data = json.loads(normalization_path.read_text(encoding="utf-8"))
        return [NormalizationCluster.model_validate(item) for item in data]
