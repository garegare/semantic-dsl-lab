from semantic_dsl_lab.models.candidate_graph import CandidateGraph
from semantic_dsl_lab.models.fragment import AnalysisFragment, FragmentValidationReport, RawFragment
from semantic_dsl_lab.models.link import Link
from semantic_dsl_lab.models.template import TemplateMatchResult
from semantic_dsl_lab.models.trace import ConceptMatch, ConfidenceBreakdown, ParseTrace


class TraceService:
    """抽出過程の根拠を ParseTrace にまとめる service。"""

    def create(
        self,
        rule_id: str,
        fragment: AnalysisFragment,
        raw_fragments: list[RawFragment],
        fragment_validation_report: FragmentValidationReport,
        candidate_graph: CandidateGraph,
        match_result: TemplateMatchResult,
        breakdown: ConfidenceBreakdown,
        link_summary: list[str],
        link_review_summary: list[str],
        links: list[Link],
    ) -> ParseTrace:
        """候補抽出から template 選択までの根拠を trace として残す。"""
        matches = [
            ConceptMatch(
                surface=node.surface,
                concept_id=node.concept_id,
                result_id=node.result_id,
                score=max((e.score for e in node.evidences), default=0.0),
            )
            for node in candidate_graph.nodes
        ]
        profile_rules = sorted(
            {
                rule_id
                for raw_fragment in raw_fragments
                for rule_id in raw_fragment.applied_rules
            }
        )
        split_logs = [
            (
                f"fragment_split:{raw_fragment.fragment_id}:"
                f"rule={decision.rule_id}:effect={decision.effect}:"
                f"boundary={decision.boundary}:priority={decision.priority}:"
                f"confidence={decision.confidence:.2f}"
            )
            for raw_fragment in raw_fragments
            for decision in raw_fragment.split_decisions
        ]
        validation_logs = [
            f"fragment_validation:{fragment.fragment_id}:blocking_issue={issue.error_label}"
            for issue in fragment_validation_report.blocking_issues
        ]
        validation_logs.extend(
            [
                f"fragment_validation:{fragment.fragment_id}:warning_issue={issue.error_label}"
                for issue in fragment_validation_report.warning_issues
            ]
        )
        validation_logs.extend(
            f"fragment_validation:{fragment.fragment_id}:needs_context={need.error_label}"
            for need in fragment_validation_report.needs_context
        )
        # trace は誤解析時の見返し用なので、最小でも template と confidence は残す。
        return ParseTrace(
            trace_id=f"PT-{rule_id}",
            rule_id=rule_id,
            fragment_ids=[fragment.fragment_id, *fragment.raw_fragment_ids],
            block_ids=[
                source_block_id
                for source_block_id in fragment.source_block_ids
                if source_block_id is not None
            ],
            template_id=match_result.template_id,
            concept_matches=matches,
            profile_rules=profile_rules,
            decision_log=[
                *[
                    f"document_block:{raw_fragment.source_block_id}:"
                    f"heading_path={' > '.join(raw_fragment.heading_path) or '-'}"
                    for raw_fragment in raw_fragments
                    if raw_fragment.source_block_id is not None
                ],
                *[
                    f"fragment_from_block:{raw_fragment_id}:block={source_block_id}"
                    for raw_fragment_id, source_block_id in zip(
                        fragment.raw_fragment_ids,
                        [
                            raw_fragment.source_block_id
                            for raw_fragment in raw_fragments
                        ],
                        strict=False,
                    )
                    if source_block_id is not None
                ],
                *[
                    f"analysis_fragment:{fragment.fragment_id}:raw={raw_fragment_id}"
                    for raw_fragment_id in fragment.raw_fragment_ids
                ],
                (
                    f"heading_context:{fragment.fragment_id}:"
                    f"{' > '.join(fragment.heading_path) or '-'}"
                ),
                *split_logs,
                *validation_logs,
                "candidate graph built",
                *[
                    f"candidate:{candidate.template_id}:matched={candidate.matched}:score={candidate.score:.2f}"
                    for candidate in match_result.candidate_scores
                ],
                *[
                    f"candidate_missing:{candidate.template_id}:{message}"
                    for candidate in match_result.candidate_scores
                    for message in candidate.missing_requirements
                ],
                *match_result.reasons,
                *[f"binding:{binding.name}={binding.value}" for binding in match_result.bindings],
                *[
                    (
                        f"link:{link.role}:{link.to_type}:{link.to_id}:"
                        f"status={link.status}:confidence={link.confidence:.2f}"
                    )
                    for link in links
                ],
                "template matched" if match_result.matched else "template missing",
            ],
            link_summary=link_summary,
            link_review_summary=link_review_summary,
            confidence_breakdown=breakdown,
        )
