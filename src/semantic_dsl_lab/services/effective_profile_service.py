from pathlib import Path

from semantic_dsl_lab.models.profile import (
    BaseLayeredProfile,
    BaseProfile,
    EffectiveProfile,
    ResolvableProfile,
)
from semantic_dsl_lab.repositories.profile_repository import ProfileRepository
from semantic_dsl_lab.services.profile_merge_service import ProfileMergeService


class EffectiveProfileService:
    """base/domain/document/generated の継承を解決する service。"""

    def __init__(
        self,
        profile_repository: ProfileRepository | None = None,
        profile_merge_service: ProfileMergeService | None = None,
    ) -> None:
        self.profile_repository = profile_repository or ProfileRepository()
        self.profile_merge_service = profile_merge_service or ProfileMergeService()

    def _resolve_chain(
        self,
        base_profile: BaseProfile,
        profile_path: Path,
    ) -> list[BaseLayeredProfile]:
        profiles_root = self.profile_repository.infer_profiles_root(profile_path)
        profile_index = self.profile_repository.index_profiles(profiles_root)
        current = self.profile_repository.load_resolvable(profile_path)
        chain: list[BaseLayeredProfile] = [base_profile]

        def append_profile(
            profile: ResolvableProfile,
            seen_profile_ids: set[str],
        ) -> None:
            if profile.profile_id in seen_profile_ids:
                raise ValueError(f"cyclic profile extends: {profile.profile_id}")
            if profile.extends is None:
                raise ValueError(f"profile {profile.profile_id} must extend a parent profile")
            if profile.extends != base_profile.profile_id:
                parent_path = profile_index.get(profile.extends)
                if parent_path is None:
                    raise ValueError(f"unknown parent profile: {profile.extends}")
                parent = self.profile_repository.load_resolvable(parent_path)
                append_profile(parent, seen_profile_ids | {profile.profile_id})
            chain.append(profile)

        append_profile(current, set())
        return chain

    def resolve(self, base_profile: BaseProfile, profile_path: Path) -> EffectiveProfile:
        """base + leaf profile を解決して runtime 用 profile を返す。"""
        chain = self._resolve_chain(base_profile, profile_path)
        leaf_profile = chain[-1]
        overlay_rules = [
            rule.model_copy(deep=True)
            for profile in chain[1:]
            for rule in profile.rules
        ]
        effective_review = self.profile_merge_service.merge_ai_candidate_review(chain)
        return EffectiveProfile(
            profile_id=leaf_profile.profile_id,
            profile_type=leaf_profile.profile_type,
            rules=overlay_rules,
            ai_candidate_review=effective_review,
            status=leaf_profile.status,
            version=leaf_profile.version,
            extends=base_profile.profile_id,
            target_document=leaf_profile.target_document,
            source_profile_ids=[profile.profile_id for profile in chain],
        )
