from semantic_dsl_lab.models.bootstrap import (
    AICandidateManualReviewItem,
    AICandidateReviewInput,
    AICandidateReviewSkippedItem,
    BootstrapReviewItem,
    CandidateSimilarity,
    CandidateSimilarityGroup,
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
        candidate_similarity_groups: list[CandidateSimilarityGroup] | None = None,
        candidate_similarities: list[CandidateSimilarity] | None = None,
    ) -> list[BootstrapReviewItem]:
        """各候補に対する review item をまとめる。"""
        items: list[BootstrapReviewItem] = []
        candidate_similarity_groups = candidate_similarity_groups or []
        candidate_similarities = candidate_similarities or []
        group_ids_by_candidate_id = self._group_ids_by_candidate_id(candidate_similarity_groups)
        similarity_summary_by_candidate_id = self._similarity_summary_by_candidate_id(
            concept_candidates=concept_candidates,
            candidate_similarity_groups=candidate_similarity_groups,
        )
        related_candidate_ids_by_candidate_id = self._related_candidate_ids_by_candidate_id(
            candidate_similarities
        )

        for candidate in concept_candidates:
            items.append(
                BootstrapReviewItem(
                    review_id=f"BR-{len(items) + 1:03d}",
                    candidate_type="concept",
                    candidate_id=candidate.candidate_id,
                    source_text=self._first_evidence_text(candidate.evidence),
                    suggestion=(
                        f"{candidate.surface} -> {candidate.suggested_concept_id}"
                        f" [local={candidate.local_concept_id}]"
                        f" ({candidate.suggested_type})"
                    ),
                    evidence=candidate.evidence,
                    review_priority=candidate.review_priority,
                    warnings=list(candidate.warnings),
                    similarity_group_ids=group_ids_by_candidate_id.get(candidate.candidate_id, []),
                    similarity_summary=similarity_summary_by_candidate_id.get(
                        candidate.candidate_id, ""
                    ),
                    related_candidate_ids=related_candidate_ids_by_candidate_id.get(
                        candidate.candidate_id, []
                    ),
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
        candidate_similarities: list[CandidateSimilarity] | None = None,
        candidate_similarity_groups: list[CandidateSimilarityGroup] | None = None,
        ai_candidate_review_inputs: list[AICandidateReviewInput] | None = None,
        ai_manual_review_items: list[AICandidateManualReviewItem] | None = None,
        ai_review_input_skipped: list[AICandidateReviewSkippedItem] | None = None,
    ) -> ResourceBootstrapResult:
        """review item 付きの bootstrap result を返す。"""
        return ResourceBootstrapResult(
            concept_candidates=concept_candidates,
            result_candidates=result_candidates,
            template_candidates=template_candidates,
            profile_rule_candidates=profile_rule_candidates,
            candidate_similarities=candidate_similarities or [],
            candidate_similarity_groups=candidate_similarity_groups or [],
            ai_candidate_review_inputs=ai_candidate_review_inputs or [],
            ai_manual_review_items=ai_manual_review_items or [],
            ai_review_input_skipped=ai_review_input_skipped or [],
            review_items=self.build_review_items(
                concept_candidates=concept_candidates,
                result_candidates=result_candidates,
                template_candidates=template_candidates,
                profile_rule_candidates=profile_rule_candidates,
                candidate_similarity_groups=candidate_similarity_groups,
                candidate_similarities=candidate_similarities,
            ),
        )

    @staticmethod
    def _group_ids_by_candidate_id(
        candidate_similarity_groups: list[CandidateSimilarityGroup],
    ) -> dict[str, list[str]]:
        mapping: dict[str, list[str]] = {}
        for group in candidate_similarity_groups:
            for candidate_id in group.candidate_ids:
                mapping.setdefault(candidate_id, []).append(group.group_id)
        return mapping

    @staticmethod
    def _related_candidate_ids_by_candidate_id(
        candidate_similarities: list[CandidateSimilarity],
    ) -> dict[str, list[str]]:
        mapping: dict[str, list[str]] = {}
        for similarity in candidate_similarities:
            mapping.setdefault(similarity.left_candidate_id, []).append(
                similarity.right_candidate_id
            )
            mapping.setdefault(similarity.right_candidate_id, []).append(
                similarity.left_candidate_id
            )
        return {
            candidate_id: list(dict.fromkeys(related_ids))
            for candidate_id, related_ids in mapping.items()
        }

    @staticmethod
    def _similarity_summary_by_candidate_id(
        concept_candidates: list[ConceptCandidate],
        candidate_similarity_groups: list[CandidateSimilarityGroup],
    ) -> dict[str, str]:
        surface_by_id = {
            candidate.candidate_id: candidate.surface for candidate in concept_candidates
        }
        summaries: dict[str, list[str]] = {}
        for group in candidate_similarity_groups:
            labels = [
                surface_by_id[candidate_id]
                for candidate_id in group.candidate_ids
                if candidate_id in surface_by_id
            ]
            label_text = ", ".join(labels[:3])
            if len(labels) > 3:
                label_text += ", ..."
            summary = f"{group.group_type}: {label_text}"
            for candidate_id in group.candidate_ids:
                summaries.setdefault(candidate_id, []).append(summary)
        return {
            candidate_id: " | ".join(items)
            for candidate_id, items in summaries.items()
        }
