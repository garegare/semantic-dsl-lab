import json
import re
from pathlib import Path

from pydantic import BaseModel, Field

from semantic_dsl_lab.models.profile import (
    AICandidateReviewProfileSettings,
    GeneratedProfile,
    ProfileTermChanges,
)
from semantic_dsl_lab.repositories.profile_repository import ProfileRepository


class ProfileTermSuggestions(BaseModel):
    """draft 生成時の候補一覧。"""

    protected_phrases: list[str] = Field(default_factory=list)
    context_terms: list[str] = Field(default_factory=list)
    suppressed_terms: list[str] = Field(default_factory=list)
    manual_terms: list[str] = Field(default_factory=list)


class DocumentProfileDraftService:
    """対象文書から generated document profile draft を作る service。"""

    KNOWN_PROTECTED_PHRASES = (
        "Azure Key Vault",
        "HashiCorp Vault",
        "GitHub Actions ワークフロー",
        "personal access token",
        "GITHUB_TOKEN",
        "Codespaces シークレット",
        "1Password",
    )
    CONTEXT_TERMS = ("コード", "使用", "プッシュ", "認証", "ワークフロー", "スクリプト")
    SUPPRESSED_TERMS = ("付与", "ライン", "格納し", "格納したり")
    MANUAL_TERMS = ("IAM", "ID")

    def __init__(self, profile_repository: ProfileRepository | None = None) -> None:
        self.profile_repository = profile_repository or ProfileRepository()

    @staticmethod
    def _dedupe_preserve(values: list[str]) -> list[str]:
        return list(dict.fromkeys(value for value in values if value))

    def _extract_protected_phrases(self, source_text: str) -> list[str]:
        phrases = [phrase for phrase in self.KNOWN_PROTECTED_PHRASES if phrase in source_text]
        phrases.extend(re.findall(r"`([^`]+)`", source_text))
        phrases.extend(
            match.group(0)
            for match in re.finditer(
                r"\b[A-Z][A-Za-z0-9]+(?:\s+[A-Z][A-Za-z0-9]+){1,3}\b",
                source_text,
            )
        )
        return self._dedupe_preserve(phrases)

    def _extract_context_terms(self, source_text: str) -> list[str]:
        return [term for term in self.CONTEXT_TERMS if term in source_text]

    def _extract_suppressed_terms(self, source_text: str) -> list[str]:
        return [term for term in self.SUPPRESSED_TERMS if term in source_text]

    def _extract_manual_terms(self, source_text: str) -> list[str]:
        manual_terms = [term for term in self.MANUAL_TERMS if term in source_text]
        manual_terms.extend(re.findall(r"\b[A-Z]{2,4}\b", source_text))
        return self._dedupe_preserve(manual_terms)

    def build_suggestions(self, source_text: str) -> ProfileTermSuggestions:
        """source_text から最低限の term suggestion を抽出する。"""
        return ProfileTermSuggestions(
            protected_phrases=self._extract_protected_phrases(source_text),
            context_terms=self._extract_context_terms(source_text),
            suppressed_terms=self._extract_suppressed_terms(source_text),
            manual_terms=self._extract_manual_terms(source_text),
        )

    def bootstrap_profile(
        self,
        *,
        source_ref: str,
        source_text: str,
        domain_profile_path: Path,
        output_path: Path,
    ) -> tuple[GeneratedProfile, ProfileTermSuggestions]:
        """generated document profile draft を生成して返す。"""
        domain_profile = self.profile_repository.load_resolvable(domain_profile_path)
        suggestions = self.build_suggestions(source_text)
        profile_id = output_path.name.removesuffix(".json").replace(".draft", "")
        generated_profile = GeneratedProfile(
            profile_id=profile_id,
            profile_type="generated",
            extends=domain_profile.profile_id,
            target_document=source_ref,
            rules=[],
            ai_candidate_review=AICandidateReviewProfileSettings(
                protected_phrases=ProfileTermChanges(add=suggestions.protected_phrases),
                context_terms=ProfileTermChanges(add=suggestions.context_terms),
                suppressed_terms=ProfileTermChanges(add=suggestions.suppressed_terms),
                manual_terms=ProfileTermChanges(add=suggestions.manual_terms),
            ),
            status="draft",
            version="v1",
        )
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(generated_profile.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return generated_profile, suggestions
