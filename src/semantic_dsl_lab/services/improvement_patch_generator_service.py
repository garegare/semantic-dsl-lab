from __future__ import annotations

from semantic_dsl_lab.models.improvement import (
    ImprovementPatch,
    ImprovementReviewItem,
    ReviewDecision,
)


class ImprovementPatchGeneratorService:
    """ImprovementReviewItem + ReviewDecision から patch を作る。"""

    def generate(
        self,
        review_items: list[ImprovementReviewItem],
        decisions: list[ReviewDecision],
    ) -> list[ImprovementPatch]:
        review_by_id = {item.review_id: item for item in review_items}
        patches: list[ImprovementPatch] = []
        patch_index = 1
        for decision in decisions:
            review_item = review_by_id.get(decision.review_id)
            if review_item is None:
                continue
            patch = self._build_patch(
                patch_id=f"IMP-{patch_index:04d}",
                review_item=review_item,
                decision=decision,
            )
            if patch is None:
                continue
            patches.append(patch)
            patch_index += 1
        return patches

    def _build_patch(
        self,
        *,
        patch_id: str,
        review_item: ImprovementReviewItem,
        decision: ReviewDecision,
    ) -> ImprovementPatch | None:
        if decision.decision in {"reject", "defer"}:
            return None
        action = decision.action
        if action is None:
            if decision.decision == "suppress":
                action = "suppress_finding"
            elif decision.decision == "convert_to_issue":
                action = "convert_to_issue"
            elif review_item.recommended_actions:
                action = review_item.recommended_actions[0]
        if action is None:
            return None
        if action == "add_alias":
            alias = decision.alias or review_item.source_term
            concept_id = decision.target_concept_id or review_item.target_concept_id
            if not alias or not concept_id:
                return None
            return ImprovementPatch(
                patch_id=patch_id,
                target_type="concept_registry",
                action=action,
                review_id=review_item.review_id,
                source_id=review_item.source_id,
                finding_type=review_item.finding_type,
                target_concept_id=concept_id,
                alias=alias,
                fragment_id=review_item.related_fragment_ids[0]
                if review_item.related_fragment_ids
                else None,
                source_node_id=review_item.source_node_id,
                related_ast_ids=list(review_item.related_ast_ids),
                related_fragment_ids=list(review_item.related_fragment_ids),
                reason=decision.note or "approved_improvement_review",
            )
        if action == "add_glossary_node":
            concept_id = decision.target_concept_id or review_item.target_concept_id
            if concept_id is None:
                return None
            description = decision.glossary_description or review_item.summary
            return ImprovementPatch(
                patch_id=patch_id,
                target_type="spec_knowledge",
                action=action,
                review_id=review_item.review_id,
                source_id=review_item.source_id,
                finding_type=review_item.finding_type,
                target_concept_id=concept_id,
                node_kind="glossary",
                node_payload={
                    "type": "definition",
                    "term": concept_id,
                    "subject": concept_id,
                    "subject_candidates": [],
                    "description": description,
                },
                fragment_id=review_item.related_fragment_ids[0]
                if review_item.related_fragment_ids
                else "UNKNOWN-FRAGMENT",
                related_ast_ids=list(review_item.related_ast_ids),
                related_fragment_ids=list(review_item.related_fragment_ids),
                reason=decision.note or "add_missing_glossary",
            )
        if action == "add_rationale_node":
            rationale_text = decision.rationale_text or "要理由確認"
            return ImprovementPatch(
                patch_id=patch_id,
                target_type="spec_knowledge",
                action=action,
                review_id=review_item.review_id,
                source_id=review_item.source_id,
                finding_type=review_item.finding_type,
                target_concept_id=review_item.target_concept_id,
                node_kind="rationale",
                node_payload={"type": "rationale", "explains": [], "text": rationale_text},
                fragment_id=review_item.related_fragment_ids[0]
                if review_item.related_fragment_ids
                else "UNKNOWN-FRAGMENT",
                related_ast_ids=list(review_item.related_ast_ids),
                related_fragment_ids=list(review_item.related_fragment_ids),
                reason=decision.note or "add_missing_rationale",
            )
        if action == "suppress_finding":
            return ImprovementPatch(
                patch_id=patch_id,
                target_type="quality_policy",
                action=action,
                review_id=review_item.review_id,
                source_id=review_item.source_id,
                finding_type=decision.finding_type or review_item.finding_type,
                target_concept_id=decision.target_concept_id or review_item.target_concept_id,
                related_ast_ids=list(review_item.related_ast_ids),
                related_fragment_ids=list(review_item.related_fragment_ids),
                reason=decision.note or "suppress_reviewed_finding",
            )
        if action == "update_profile_term":
            if decision.profile_term_type is None or not decision.profile_term_value:
                return None
            return ImprovementPatch(
                patch_id=patch_id,
                target_type="profile",
                action=action,
                review_id=review_item.review_id,
                source_id=review_item.source_id,
                finding_type=review_item.finding_type,
                profile_term_type=decision.profile_term_type,
                profile_term_value=decision.profile_term_value,
                related_ast_ids=list(review_item.related_ast_ids),
                related_fragment_ids=list(review_item.related_fragment_ids),
                reason=decision.note or "update_profile_term_from_review",
            )
        if action == "add_template_pattern":
            if not decision.template_id or not decision.template_pattern:
                return None
            return ImprovementPatch(
                patch_id=patch_id,
                target_type="template",
                action=action,
                review_id=review_item.review_id,
                source_id=review_item.source_id,
                finding_type=review_item.finding_type,
                template_id=decision.template_id,
                template_pattern=decision.template_pattern,
                related_ast_ids=list(review_item.related_ast_ids),
                related_fragment_ids=list(review_item.related_fragment_ids),
                reason=decision.note or "add_template_pattern_from_review",
            )
        if action == "convert_to_issue":
            issue_title = review_item.title
            if review_item.finding_type:
                issue_title = f"{review_item.finding_type}: {review_item.summary}"
            issue_body_lines = [
                f"source_id: {review_item.source_id}",
                f"review_id: {review_item.review_id}",
            ]
            if review_item.related_ast_ids:
                issue_body_lines.append(
                    "related_ast_ids: " + ", ".join(review_item.related_ast_ids)
                )
            if review_item.related_fragment_ids:
                issue_body_lines.append(
                    "related_fragment_ids: " + ", ".join(review_item.related_fragment_ids)
                )
            issue_body_lines.append("")
            issue_body_lines.append(decision.note or review_item.summary)
            return ImprovementPatch(
                patch_id=patch_id,
                target_type="issue",
                action=action,
                review_id=review_item.review_id,
                source_id=review_item.source_id,
                finding_type=review_item.finding_type,
                related_ast_ids=list(review_item.related_ast_ids),
                related_fragment_ids=list(review_item.related_fragment_ids),
                issue_title=issue_title,
                issue_body="\n".join(issue_body_lines),
                reason=decision.note or "convert_review_to_issue",
            )
        return None
