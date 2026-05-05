from pathlib import Path

from pydantic import BaseModel, Field

from semantic_dsl_lab.models.profile import BaseProfile, ProfileModel
from semantic_dsl_lab.repositories.profile_repository import ProfileRepository


class ProfileValidationMessage(BaseModel):
    """profile validation の 1 件分。"""

    level: str
    profile_id: str
    path: str
    message: str


class ProfileValidationResult(BaseModel):
    """validate-profiles の返却値。"""

    messages: list[ProfileValidationMessage] = Field(default_factory=list)

    @property
    def errors(self) -> list[ProfileValidationMessage]:
        return [message for message in self.messages if message.level == "error"]

    @property
    def warnings(self) -> list[ProfileValidationMessage]:
        return [message for message in self.messages if message.level == "warning"]


class ProfileValidationService:
    """profile 配置と責務分離を確認する service。"""

    DOCUMENT_SPECIFIC_TERMS = {
        "Azure Key Vault",
        "HashiCorp Vault",
        "1Password",
        "Codespaces シークレット",
        "GitHub Actions ワークフロー",
    }
    API_SECURITY_CONTEXT_TERMS = {
        "コード",
        "使用",
        "スクリプト",
        "セキュリティ",
        "認証",
        "ワークフロー",
        "プッシュ",
    }
    PRODUCT_LIKE_TERM_MARKERS = (
        "Vault",
        "Token",
        "GITHUB_TOKEN",
        "GitHub Actions",
        "Codespaces",
        "Azure",
        "HashiCorp",
        "1Password",
    )

    def __init__(self, profile_repository: ProfileRepository | None = None) -> None:
        self.profile_repository = profile_repository or ProfileRepository()

    def _add_message(
        self,
        result: ProfileValidationResult,
        *,
        level: str,
        profile: ProfileModel,
        path: Path,
        message: str,
    ) -> None:
        result.messages.append(
            ProfileValidationMessage(
                level=level,
                profile_id=profile.profile_id,
                path=str(path),
                message=message,
            )
        )

    def _has_term_settings(self, profile: ProfileModel) -> bool:
        settings = profile.ai_candidate_review
        return any(
            bool(getattr(settings, field_name).add or getattr(settings, field_name).remove)
            for field_name in (
                "protected_phrases",
                "protected_singleton_terms",
                "contextual_protected_terms",
                "context_terms",
                "suppressed_terms",
                "manual_terms",
            )
        )

    def _iter_profile_terms(self, profile: ProfileModel) -> list[str]:
        settings = profile.ai_candidate_review
        terms: list[str] = list(settings.contextual_merge_blocklist)
        for field_name in (
            "protected_phrases",
            "protected_singleton_terms",
            "contextual_protected_terms",
            "context_terms",
            "suppressed_terms",
            "manual_terms",
        ):
            changes = getattr(settings, field_name)
            terms.extend(changes.add)
        return list(dict.fromkeys(term for term in terms if term))

    def validate_directory(self, profiles_root: Path) -> ProfileValidationResult:
        """profiles 配下を走査して warning/error を返す。"""
        result = ProfileValidationResult()
        profiles_by_path: dict[Path, ProfileModel] = {}
        profile_paths_by_id: dict[str, list[Path]] = {}
        paths_by_type_and_id: dict[tuple[str, str], list[Path]] = {}

        for path in sorted(profiles_root.glob("**/*.json")):
            profile = self.profile_repository.load_profile(path)
            profiles_by_path[path] = profile
            profile_paths_by_id.setdefault(profile.profile_id, []).append(path)
            paths_by_type_and_id.setdefault(
                (profile.profile_type, profile.profile_id),
                [],
            ).append(path)

        for profile_id, paths in sorted(profile_paths_by_id.items()):
            if len(paths) > 1:
                profile = profiles_by_path[paths[0]]
                self._add_message(
                    result,
                    level="error",
                    profile=profile,
                    path=paths[0],
                    message=(
                        "duplicate profile_id found: "
                        f"{profile_id} -> {', '.join(str(path) for path in paths)}"
                    ),
                )
        for profile_id in sorted(
            set(
                key[1]
                for key in paths_by_type_and_id
                if ("generated", key[1]) in paths_by_type_and_id
                and ("document", key[1]) in paths_by_type_and_id
            )
        ):
            generated_path = paths_by_type_and_id[("generated", profile_id)][0]
            profile = profiles_by_path[generated_path]
            self._add_message(
                result,
                level="warning",
                profile=profile,
                path=generated_path,
                message=(
                    "generated and document profiles share the same profile_id: "
                    f"{profile_id}"
                ),
            )

        profiles_by_id = {
            profile.profile_id: profile
            for profile in profiles_by_path.values()
        }
        path_by_id = {
            profile.profile_id: path
            for path, profile in profiles_by_path.items()
        }

        for path, profile in profiles_by_path.items():
            self._validate_profile_shape(result, path, profile)
            self._validate_profile_terms(result, path, profile)
            self._validate_extends(result, path, profile, profiles_by_id)

        self._validate_cycles(result, profiles_by_id, path_by_id)

        return result

    def _validate_profile_shape(
        self,
        result: ProfileValidationResult,
        path: Path,
        profile: ProfileModel,
    ) -> None:
        if profile.ai_candidate_review.contextual_merge_blocklist:
            self._add_message(
                result,
                level="warning",
                profile=profile,
                path=path,
                message="deprecated contextual_merge_blocklist is still used",
            )
        if isinstance(profile, BaseProfile):
            if profile.extends is not None:
                self._add_message(
                    result,
                    level="error",
                    profile=profile,
                    path=path,
                    message="base profile must not have extends",
                )
            if self._has_term_settings(profile):
                self._add_message(
                    result,
                    level="warning",
                    profile=profile,
                    path=path,
                    message="base profile should keep only generic structural rules",
                )
        if profile.profile_type == "domain" and profile.target_document is not None:
            self._add_message(
                result,
                level="error",
                profile=profile,
                path=path,
                message="domain profile must not have target_document",
            )
        if profile.profile_type in {"document", "generated"} and not profile.target_document:
            self._add_message(
                result,
                level="error",
                profile=profile,
                path=path,
                message="document/generated profile must declare target_document",
            )
        if profile.profile_type == "generated" and profile.status == "approved":
            self._add_message(
                result,
                level="warning",
                profile=profile,
                path=path,
                message="generated profile should stay draft and not be approved",
            )
        if profile.profile_type == "document" and profile.status == "draft":
            self._add_message(
                result,
                level="warning",
                profile=profile,
                path=path,
                message="document profile is still draft",
            )

    def _validate_profile_terms(
        self,
        result: ProfileValidationResult,
        path: Path,
        profile: ProfileModel,
    ) -> None:
        terms = self._iter_profile_terms(profile)
        if profile.profile_type in {"base", "domain"}:
            risky_terms = sorted(
                term
                for term in terms
                if term in self.DOCUMENT_SPECIFIC_TERMS or self._looks_document_specific(term)
            )
            if risky_terms:
                self._add_message(
                    result,
                    level="warning",
                    profile=profile,
                    path=path,
                    message=(
                        "document-specific terms found outside document profile: "
                        + ", ".join(risky_terms)
                    ),
                )
        if profile.profile_id == "login_spec_profile":
            leaked_terms = sorted(
                term for term in terms if term in self.API_SECURITY_CONTEXT_TERMS
            )
            if leaked_terms:
                self._add_message(
                    result,
                    level="warning",
                    profile=profile,
                    path=path,
                    message=(
                        "API credential security terms should not stay in login profile: "
                        + ", ".join(leaked_terms)
                    ),
                )

    def _validate_extends(
        self,
        result: ProfileValidationResult,
        path: Path,
        profile: ProfileModel,
        profiles_by_id: dict[str, ProfileModel],
    ) -> None:
        if profile.profile_type in {"domain", "document", "generated"} and profile.extends is None:
            self._add_message(
                result,
                level="error",
                profile=profile,
                path=path,
                message="non-base profile must declare extends",
            )
        if profile.extends is not None and profile.extends not in profiles_by_id:
            self._add_message(
                result,
                level="error",
                profile=profile,
                path=path,
                message=f"extends target does not exist: {profile.extends}",
            )

    def _validate_cycles(
        self,
        result: ProfileValidationResult,
        profiles_by_id: dict[str, ProfileModel],
        path_by_id: dict[str, Path],
    ) -> None:
        visited: set[str] = set()
        visiting: set[str] = set()

        def walk(profile_id: str) -> None:
            if profile_id in visited:
                return
            if profile_id in visiting:
                profile = profiles_by_id[profile_id]
                self._add_message(
                    result,
                    level="error",
                    profile=profile,
                    path=path_by_id[profile_id],
                    message=f"cyclic extends detected at profile_id: {profile_id}",
                )
                return
            visiting.add(profile_id)
            parent_id = profiles_by_id[profile_id].extends
            if parent_id is not None and parent_id in profiles_by_id:
                walk(parent_id)
            visiting.remove(profile_id)
            visited.add(profile_id)

        for profile_id in sorted(profiles_by_id):
            walk(profile_id)

    def _looks_document_specific(self, term: str) -> bool:
        if term in self.DOCUMENT_SPECIFIC_TERMS:
            return True
        if any(marker in term for marker in self.PRODUCT_LIKE_TERM_MARKERS):
            return True
        return len(term) >= 12 and (" " in term or "_" in term)
