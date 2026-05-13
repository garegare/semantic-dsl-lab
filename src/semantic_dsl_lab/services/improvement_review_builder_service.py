from __future__ import annotations

from semantic_dsl_lab.models.ast_quality import AstQualityFinding
from semantic_dsl_lab.models.improvement import (
    ImprovementPatchAction,
    ImprovementReviewItem,
    ImprovementTarget,
)
from semantic_dsl_lab.models.spec_knowledge import SpecKnowledgeNode


class ImprovementReviewBuilderService:
    """finding / suggestion から improvement review item を組み立てる。"""

    def build(
        self,
        *,
        findings: list[AstQualityFinding],
        spec_knowledge_nodes: list[SpecKnowledgeNode],
    ) -> list[ImprovementReviewItem]:
        items: list[ImprovementReviewItem] = []
        review_index = 1
        for finding in findings:
            actions = self._recommended_actions_for_finding(finding.finding_type)
            if not actions:
                continue
            items.append(
                ImprovementReviewItem(
                    review_id=f"IR-{review_index:04d}",
                    source_type="finding",
                    source_id=finding.finding_id,
                    finding_type=finding.finding_type,
                    target_type=self._target_type_for_finding(finding.finding_type),
                    title=finding.finding_type,
                    summary=finding.message,
                    recommended_actions=actions,
                    related_ast_ids=list(finding.related_ast_ids),
                    related_fragment_ids=list(finding.related_fragment_ids),
                    target_concept_id=finding.target_concept_id,
                    payload=finding.model_dump(mode="json"),
                )
            )
            review_index += 1

        for node in spec_knowledge_nodes:
            if node.kind != "glossary" or not node.needs_review or node.structure is None:
                continue
            if not any(
                reason.startswith("glossary_subject_candidate_review")
                for reason in node.review_reasons
            ):
                continue
            source_term = node.structure.get("term")
            if not isinstance(source_term, str):
                continue
            items.append(
                ImprovementReviewItem(
                    review_id=f"IR-{review_index:04d}",
                    source_type="spec_knowledge_suggestion",
                    source_id=node.node_id,
                    target_type="concept_registry",
                    title="glossary_subject_candidate_review",
                    summary=f"glossary term `{source_term}` の concept 紐付け候補を確認する",
                    recommended_actions=["add_alias", "mark_rejected"],
                    related_fragment_ids=[node.fragment_id],
                    target_concept_id=node.concept_ids[0] if len(node.concept_ids) == 1 else None,
                    source_term=source_term,
                    source_concept_ids=list(node.concept_ids),
                    source_node_id=node.node_id,
                    payload=node.model_dump(mode="json"),
                )
            )
            review_index += 1
        return items

    def _recommended_actions_for_finding(
        self,
        finding_type: str,
    ) -> list[ImprovementPatchAction]:
        if finding_type == "missing_glossary":
            return ["add_glossary_node", "suppress_finding"]
        if finding_type == "missing_rationale":
            return ["add_rationale_node", "suppress_finding"]
        if finding_type == "contradiction":
            return ["convert_to_issue"]
        return []

    def _target_type_for_finding(self, finding_type: str) -> ImprovementTarget:
        if finding_type in {"missing_glossary", "missing_rationale"}:
            return "spec_knowledge"
        if finding_type == "contradiction":
            return "issue"
        return "quality_policy"
