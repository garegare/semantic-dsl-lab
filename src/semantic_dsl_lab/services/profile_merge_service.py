from semantic_dsl_lab.models.profile import (
    AICandidateReviewProfileSettings,
    BaseLayeredProfile,
    EffectiveAICandidateReviewProfileSettings,
)


class ProfileMergeService:
    """profile の差分設定をマージする service。"""

    TERM_FIELDS = (
        "protected_phrases",
        "protected_singleton_terms",
        "contextual_protected_terms",
        "context_terms",
        "suppressed_terms",
        "manual_terms",
    )

    @staticmethod
    def _dedupe_preserve(items: list[str]) -> list[str]:
        return list(dict.fromkeys(item for item in items if item))

    def _apply_term_changes(
        self,
        current: list[str],
        settings: AICandidateReviewProfileSettings,
        field_name: str,
    ) -> list[str]:
        changes = getattr(settings, field_name)
        merged = [item for item in current if item not in changes.remove]
        merged.extend(changes.add)
        return self._dedupe_preserve(merged)

    def merge_ai_candidate_review(
        self,
        profiles: list[BaseLayeredProfile],
    ) -> EffectiveAICandidateReviewProfileSettings:
        """継承 chain の add/remove を順に適用する。"""
        merged_terms: dict[str, list[str]] = {
            field_name: []
            for field_name in self.TERM_FIELDS
        }
        legacy_blocklist: list[str] = []

        for profile in profiles:
            settings = profile.ai_candidate_review
            legacy_blocklist = [
                item
                for item in legacy_blocklist
                if item not in settings.context_terms.remove
                and item not in settings.suppressed_terms.remove
                and item not in settings.manual_terms.remove
                and item not in settings.contextual_protected_terms.remove
            ]
            legacy_blocklist.extend(settings.contextual_merge_blocklist)
            legacy_blocklist = self._dedupe_preserve(legacy_blocklist)
            for field_name in self.TERM_FIELDS:
                merged_terms[field_name] = self._apply_term_changes(
                    merged_terms[field_name],
                    settings,
                    field_name,
                )

        contextual_merge_blocklist = self._dedupe_preserve(
            [
                *legacy_blocklist,
                *merged_terms["context_terms"],
                *merged_terms["suppressed_terms"],
                *merged_terms["manual_terms"],
                *merged_terms["contextual_protected_terms"],
            ]
        )
        return EffectiveAICandidateReviewProfileSettings(
            protected_phrases=merged_terms["protected_phrases"],
            protected_singleton_terms=merged_terms["protected_singleton_terms"],
            contextual_protected_terms=merged_terms["contextual_protected_terms"],
            context_terms=merged_terms["context_terms"],
            suppressed_terms=merged_terms["suppressed_terms"],
            manual_terms=merged_terms["manual_terms"],
            contextual_merge_blocklist=contextual_merge_blocklist,
        )

    def merge_profile_settings(
        self,
        current: AICandidateReviewProfileSettings,
        incoming: AICandidateReviewProfileSettings,
    ) -> AICandidateReviewProfileSettings:
        """同一 layer の差分設定を 1 つに畳み込む。"""
        merged = current.model_copy(deep=True)
        for field_name in self.TERM_FIELDS:
            current_changes = getattr(merged, field_name)
            incoming_changes = getattr(incoming, field_name)
            current_changes.add = self._dedupe_preserve(
                [*current_changes.add, *incoming_changes.add]
            )
            current_changes.remove = self._dedupe_preserve(
                [*current_changes.remove, *incoming_changes.remove]
            )
        merged.contextual_merge_blocklist = self._dedupe_preserve(
            [*merged.contextual_merge_blocklist, *incoming.contextual_merge_blocklist]
        )
        return merged
