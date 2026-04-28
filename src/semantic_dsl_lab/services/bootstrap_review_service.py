from semantic_dsl_lab.models.bootstrap import (
    BootstrapReviewItem,
    ConceptCandidate,
    ProfileRuleCandidate,
    ResourceBootstrapResult,
    ResultCandidate,
    TemplateCandidate,
)


class BootstrapReviewService:
    """bootstrap 候補を review item へ変換する。"""

    @staticmethod
    def _first_evidence_text(evidence: list[str]) -> str:
        if not evidence:
            return ""
        _, _, tail = evidence[0].partition(":")
        return tail or evidence[0]

    def build_review_items(
        self,
        concept_candidates: list[ConceptCandidate],
        result_candidates: list[ResultCandidate],
        template_candidates: list[TemplateCandidate],
        profile_rule_candidates: list[ProfileRuleCandidate],
    ) -> list[BootstrapReviewItem]:
        """各候補に対する review item をまとめる。"""
        items: list[BootstrapReviewItem] = []

        for candidate in concept_candidates:
            items.append(
                BootstrapReviewItem(
                    review_id=f"BR-{len(items) + 1:03d}",
                    candidate_type="concept",
                    candidate_id=candidate.candidate_id,
                    source_text=self._first_evidence_text(candidate.evidence),
                    suggestion=(
                        f"{candidate.surface} -> {candidate.suggested_concept_id}"
                        f" ({candidate.suggested_type})"
                    ),
                    evidence=candidate.evidence,
                    review_priority=candidate.review_priority,
                    warnings=list(candidate.warnings),
                )
            )
        for result_candidate in result_candidates:
            items.append(
                BootstrapReviewItem(
                    review_id=f"BR-{len(items) + 1:03d}",
                    candidate_type="result",
                    candidate_id=result_candidate.candidate_id,
                    source_text=self._first_evidence_text(result_candidate.evidence),
                    suggestion=(
                        f"{result_candidate.surface} -> "
                        f"{result_candidate.suggested_result_id}"
                    ),
                    evidence=result_candidate.evidence,
                    review_priority=result_candidate.review_priority,
                    warnings=list(result_candidate.warnings),
                )
            )
        for template_candidate in template_candidates:
            items.append(
                BootstrapReviewItem(
                    review_id=f"BR-{len(items) + 1:03d}",
                    candidate_type="template",
                    candidate_id=template_candidate.candidate_id,
                    source_text=self._first_evidence_text(template_candidate.evidence),
                    suggestion=(
                        f"{template_candidate.pattern_text} -> "
                        f"{template_candidate.suggested_template_id}"
                        f" ({template_candidate.suggested_output_op})"
                    ),
                    evidence=template_candidate.evidence,
                    review_priority=template_candidate.review_priority,
                    warnings=list(template_candidate.warnings),
                )
            )
        for profile_candidate in profile_rule_candidates:
            items.append(
                BootstrapReviewItem(
                    review_id=f"BR-{len(items) + 1:03d}",
                    candidate_type="profile_rule",
                    candidate_id=profile_candidate.candidate_id,
                    source_text=self._first_evidence_text(profile_candidate.evidence),
                    suggestion=(
                        f"{profile_candidate.pattern} -> {profile_candidate.effect}"
                        f" ({profile_candidate.target_layer})"
                    ),
                    evidence=profile_candidate.evidence,
                    review_priority=profile_candidate.review_priority,
                    warnings=list(profile_candidate.warnings),
                )
            )
        items.sort(
            key=lambda item: (
                item.review_priority,
                len(item.warnings),
                len(item.evidence),
            ),
            reverse=True,
        )
        for index, item in enumerate(items, start=1):
            item.review_id = f"BR-{index:03d}"
        return items

    def build_result(
        self,
        concept_candidates: list[ConceptCandidate],
        result_candidates: list[ResultCandidate],
        template_candidates: list[TemplateCandidate],
        profile_rule_candidates: list[ProfileRuleCandidate],
    ) -> ResourceBootstrapResult:
        """review item 付きの bootstrap result を返す。"""
        return ResourceBootstrapResult(
            concept_candidates=concept_candidates,
            result_candidates=result_candidates,
            template_candidates=template_candidates,
            profile_rule_candidates=profile_rule_candidates,
            review_items=self.build_review_items(
                concept_candidates=concept_candidates,
                result_candidates=result_candidates,
                template_candidates=template_candidates,
                profile_rule_candidates=profile_rule_candidates,
            ),
        )
