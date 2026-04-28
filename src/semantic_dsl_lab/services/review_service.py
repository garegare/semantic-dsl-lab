from semantic_dsl_lab.models.fragment import AnalysisFragment, FragmentValidationReport, RawFragment
from semantic_dsl_lab.models.link import LinkReviewItem
from semantic_dsl_lab.models.review import (
    ReviewItem,
    ReviewTemplateCandidateStatus,
    ReviewTemplateCandidateSummary,
    ReviewTemplateMatchSummary,
)
from semantic_dsl_lab.models.rule import Rule
from semantic_dsl_lab.models.template import TemplateMatchResult
from semantic_dsl_lab.models.trace import ParseTrace


class ReviewService:
    """Rule を ReviewItem へ変換する service。"""

    @staticmethod
    def _format_candidate_summary(
        template_id: str,
        status: ReviewTemplateCandidateStatus,
        matched: bool,
        score: float,
        reasons: list[str],
        missing_requirements: list[str],
    ) -> ReviewTemplateCandidateSummary:
        """候補 template を review 向けに短く要約する。"""
        status_labels = {
            "selected": "採用",
            "matched": "成立",
            "rejected": "不採用",
        }
        details: list[str] = []
        if reasons:
            details.append("理由: " + ", ".join(reasons))
        if missing_requirements:
            details.append("不足: " + ", ".join(missing_requirements))
        summary = f"{status_labels[status]} / score={score:.2f}"
        if details:
            summary += " / " + " / ".join(details)
        return ReviewTemplateCandidateSummary(
            template_id=template_id,
            status=status,
            matched=matched,
            score=score,
            summary=summary,
            reasons=reasons,
            missing_requirements=missing_requirements,
        )

    def _build_template_summary(
        self, match_result: TemplateMatchResult
    ) -> ReviewTemplateMatchSummary:
        """TemplateMatchResult を review UI 用に整形する。"""
        candidates: list[ReviewTemplateCandidateSummary] = []
        for candidate in match_result.candidate_scores:
            status: ReviewTemplateCandidateStatus = "rejected"
            if candidate.template_id == match_result.template_id:
                status = "selected"
            elif candidate.matched:
                status = "matched"
            candidates.append(
                self._format_candidate_summary(
                    template_id=candidate.template_id,
                    status=status,
                    matched=candidate.matched,
                    score=candidate.score,
                    reasons=candidate.reasons,
                    missing_requirements=candidate.missing_requirements,
                )
            )

        selected_summary = "template は未確定"
        if match_result.template_id is not None:
            selected_summary = f"{match_result.template_id} を採用"
            if match_result.reasons:
                selected_summary += " (" + ", ".join(match_result.reasons) + ")"

        binding_summaries = [
            f"{binding.name}={binding.value} ({binding.source}, score={binding.score:.2f})"
            for binding in match_result.bindings
        ]
        missing_binding_summaries = [
            f"{binding_name} の binding が不足" for binding_name in match_result.missing_bindings
        ]
        return ReviewTemplateMatchSummary(
            selected_template_id=match_result.template_id,
            selected_summary=selected_summary,
            selected_reasons=match_result.reasons,
            binding_summaries=binding_summaries,
            missing_binding_summaries=missing_binding_summaries,
            candidates=candidates,
        )

    def create(
        self,
        rule: Rule,
        fragment: AnalysisFragment,
        block_type: str | None,
        raw_fragments: list[RawFragment],
        fragment_validation_report: FragmentValidationReport,
        trace: ParseTrace,
        match_result: TemplateMatchResult,
        related_link_reviews: list[LinkReviewItem],
    ) -> ReviewItem:
        """Rule から review 画面用の項目を作る。"""
        return ReviewItem(
            review_id=f"REV-{rule.rule_id}",
            rule_id=rule.rule_id,
            analysis_fragment_id=fragment.fragment_id,
            source_text=rule.source_text,
            block_type=block_type,
            heading_path=fragment.heading_path,
            raw_fragments=[raw_fragment.text for raw_fragment in raw_fragments],
            analysis_fragment_text=fragment.text,
            generated_text=rule.generated_text,
            confidence=rule.confidence,
            unresolved=rule.unresolved,
            fragment_validation_summary=[
                *[
                    issue.error_label
                    for issue in fragment_validation_report.blocking_issues
                ],
                *[
                    issue.error_label
                    for issue in fragment_validation_report.warning_issues
                ],
            ],
            trace_summary=trace.decision_log[:8],
            link_summary=trace.link_summary,
            related_link_review_ids=[
                link_review.review_id for link_review in related_link_reviews
            ],
            template_match_summary=self._build_template_summary(match_result),
        )
