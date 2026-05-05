import json
from pathlib import Path
from typing import cast

from semantic_dsl_lab.models.profile import (
    BaseProfile,
    DocumentProfile,
    DomainProfile,
    GeneratedProfile,
    ProfileModel,
    ResolvableProfile,
)


class ProfileRepository:
    """base/document profile を読み込む repository。"""

    def _load_json(self, path: Path) -> dict[str, object] | list[object]:
        return cast(
            dict[str, object] | list[object],
            json.loads(path.read_text(encoding="utf-8")),
        )

    def load_profile(self, path: Path) -> ProfileModel:
        """profile_type に応じて profile を読み込む。"""
        data = self._load_json(path)
        if not isinstance(data, dict):
            raise ValueError(f"profile JSON must be an object: {path}")
        profile_type = data.get("profile_type")
        if profile_type == "base":
            return BaseProfile.model_validate(data)
        if profile_type == "domain":
            return DomainProfile.model_validate(data)
        if profile_type == "document":
            return DocumentProfile.model_validate(data)
        if profile_type == "generated":
            return GeneratedProfile.model_validate(data)
        raise ValueError(f"unsupported profile_type: {profile_type}")

    def load_base(self, path: Path) -> BaseProfile:
        """共通分割ルールを読み込む。"""
        return BaseProfile.model_validate(self._load_json(path))

    def load_resolvable(self, path: Path) -> ResolvableProfile:
        """base 以外の profile を読み込む。"""
        profile = self.load_profile(path)
        if isinstance(profile, BaseProfile):
            raise ValueError("expected non-base profile")
        return profile

    def load_document(self, path: Path) -> ResolvableProfile:
        """既存互換のため non-base profile を読み込む。"""
        return self.load_resolvable(path)

    def infer_profiles_root(self, path: Path) -> Path:
        """指定 path から profiles root を推定する。"""
        resolved = path.resolve()
        for parent in (resolved.parent, *resolved.parents):
            if parent.name == "profiles":
                return parent
        return resolved.parent

    def index_profiles(self, profiles_root: Path) -> dict[str, Path]:
        """profile_id -> path の索引を作る。"""
        index: dict[str, Path] = {}
        for candidate in sorted(profiles_root.glob("**/*.json")):
            try:
                data = self._load_json(candidate)
            except json.JSONDecodeError:
                continue
            if not isinstance(data, dict):
                continue
            profile_id = data.get("profile_id")
            if isinstance(profile_id, str) and profile_id not in index:
                index[profile_id] = candidate
        return index
