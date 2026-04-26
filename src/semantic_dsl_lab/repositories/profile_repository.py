import json
from pathlib import Path

from semantic_dsl_lab.models.profile import BaseProfile, DocumentProfile


class ProfileRepository:
    """base/document profile を読み込む repository。"""

    def load_base(self, path: Path) -> BaseProfile:
        """共通分割ルールを読み込む。"""
        data = json.loads(path.read_text(encoding="utf-8"))
        return BaseProfile.model_validate(data)

    def load_document(self, path: Path) -> DocumentProfile:
        """文書固有の追加ルールを読み込む。"""
        data = json.loads(path.read_text(encoding="utf-8"))
        return DocumentProfile.model_validate(data)
