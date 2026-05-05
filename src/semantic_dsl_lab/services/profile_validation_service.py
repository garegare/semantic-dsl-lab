from pathlib import Path

from pydantic import BaseModel, Field

from semantic_dsl_lab.models.profile import BaseProfile, DomainProfile, ProfileModel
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

        for path in sorted(profiles_root.glob("**/*.json")):
            profile = self.profile_repository.load_profile(path)
            if profile.ai_candidate_review.contextual_merge_blocklist:
                self._add_message(
                    result,
                    level="warning",
                    profile=profile,
                    path=path,
                    message="deprecated contextual_merge_blocklist is still used",
                )
            if isinstance(profile, BaseProfile) and self._has_term_settings(profile):
                self._add_message(
                    result,
                    level="warning",
                    profile=profile,
                    path=path,
                    message="base profile should keep only generic structural rules",
                )
            if isinstance(profile, DomainProfile) and profile.target_document is not None:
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
                    level="warning",
                    profile=profile,
                    path=path,
                    message="document/generated profile should declare target_document",
                )

            terms = self._iter_profile_terms(profile)
            if profile.profile_type in {"base", "domain"}:
                risky_terms = sorted(
                    term for term in terms if term in self.DOCUMENT_SPECIFIC_TERMS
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

        return result
