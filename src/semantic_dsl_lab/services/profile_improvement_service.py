from semantic_dsl_lab.models.fragment import FragmentValidationReport
from semantic_dsl_lab.models.profile import ProfileImprovementCandidate
from semantic_dsl_lab.models.review import ReviewItem


class ProfileImprovementService:
    """fragment validation から profile 改善候補を集約する service。"""

    @staticmethod
    def _build_candidate(
        candidate_id: str,
        kind: str,
        effect: str | None,
        summary: str,
        source_fragment_ids: list[str],
        source_issue: str,
        suggested_pattern: str | None,
        priority: int,
    ) -> ProfileImprovementCandidate:
        """候補モデルを作る。"""
        return ProfileImprovementCandidate(
            candidate_id=candidate_id,
            kind=kind,
            effect=effect,
            summary=summary,
            source_fragment_ids=source_fragment_ids,
            source_issue=source_issue,
            suggested_pattern=suggested_pattern,
            priority=priority,
        )

    def collect(
        self,
        reports: list[FragmentValidationReport],
        review_items: list[ReviewItem] | None = None,
    ) -> list[ProfileImprovementCandidate]:
        """fragment validation report を profile 改善候補へまとめる。"""
        grouped: dict[tuple[str, str | None, str], ProfileImprovementCandidate] = {}

        for report in reports:
            for issue in report.blocking_issues:
                label = issue.error_label
                key: tuple[str, str | None, str] = (
                    "add_split_rule",
                    "split_after_condition_clause",
                    label,
                )
                candidate = grouped.get(key)
                if candidate is None:
                    candidate = self._build_candidate(
                        candidate_id=f"PIC-{len(grouped) + 1:03d}",
                        kind="add_split_rule",
                        effect="split_after_condition_clause",
                        summary="条件節の split rule を追加または補強する",
                        source_fragment_ids=[],
                        source_issue=label,
                        suggested_pattern="(場合|とき|時|際|なら)(、|は、|は)",
                        priority=30,
                    )
                    grouped[key] = candidate
                candidate.source_fragment_ids.append(report.analysis_fragment_id)

            for issue in report.warning_issues:
                label = issue.error_label
                if label == "condition-like clause may need split":
                    key = (
                        "review_split_rule",
                        "split_after_condition_clause",
                        label,
                    )
                    candidate = grouped.get(key)
                    if candidate is None:
                        candidate = self._build_candidate(
                            candidate_id=f"PIC-{len(grouped) + 1:03d}",
                            kind="review_split_rule",
                            effect="split_after_condition_clause",
                            summary=(
                                "条件節の split rule を追加する前に "
                                "review と validation を行う"
                            ),
                            source_fragment_ids=[],
                            source_issue=label,
                            suggested_pattern="(場合|とき|時|際|なら)(、|は、|は)",
                            priority=60,
                        )
                        grouped[key] = candidate
                    candidate.source_fragment_ids.append(report.analysis_fragment_id)

                if label in {
                    "context dependency detected",
                    "unresolved_exception_scope",
                    "ambiguous_note_scope",
                    "missing_list_parent_context",
                }:
                    key = ("add_context_rule", None, label)
                    candidate = grouped.get(key)
                    if candidate is None:
                        candidate = self._build_candidate(
                            candidate_id=f"PIC-{len(grouped) + 1:03d}",
                            kind="add_context_rule",
                            effect=None,
                            summary=(
                                "context 参照を review と trace に残す "
                                "profile 補助ルールを検討する"
                            ),
                            source_fragment_ids=[],
                            source_issue=label,
                            suggested_pattern=None,
                            priority=70,
                        )
                        grouped[key] = candidate
                    candidate.source_fragment_ids.append(report.analysis_fragment_id)

                if label == "missing_table_header_context":
                    key = ("add_table_rule", "capture_table_header_context", label)
                    candidate = grouped.get(key)
                    if candidate is None:
                        candidate = self._build_candidate(
                            candidate_id=f"PIC-{len(grouped) + 1:03d}",
                            kind="add_table_rule",
                            effect="capture_table_header_context",
                            summary="table header を parser metadata と review に残す",
                            source_fragment_ids=[],
                            source_issue=label,
                            suggested_pattern=r"^\|.+\|$",
                            priority=65,
                        )
                        grouped[key] = candidate
                    candidate.source_fragment_ids.append(report.analysis_fragment_id)

        for review_item in review_items or []:
            fragment_id = review_item.analysis_fragment_id
            if fragment_id is None:
                continue
            for issue_label in review_item.fragment_validation_summary:
                if (
                    issue_label == "ambiguous_note_scope"
                    and review_item.block_type == "note"
                ):
                    key = ("refine_note_rule", "clarify_note_scope", issue_label)
                    candidate = grouped.get(key)
                    if candidate is None:
                        candidate = self._build_candidate(
                            candidate_id=f"PIC-{len(grouped) + 1:03d}",
                            kind="refine_note_rule",
                            effect="clarify_note_scope",
                            summary="note block の適用範囲を section または前文へ結び付ける",
                            source_fragment_ids=[],
                            source_issue=issue_label,
                            suggested_pattern=r"^>\s+",
                            priority=62,
                        )
                        grouped[key] = candidate
                    candidate.source_fragment_ids.append(fragment_id)

            if review_item.reviewer_note.strip():
                key = ("review_feedback", None, "reviewer_note")
                candidate = grouped.get(key)
                if candidate is None:
                    candidate = self._build_candidate(
                        candidate_id=f"PIC-{len(grouped) + 1:03d}",
                        kind="review_feedback",
                        effect=None,
                        summary="reviewer note を profile 改善 backlog として集約する",
                        source_fragment_ids=[],
                        source_issue="reviewer_note",
                        suggested_pattern=None,
                        priority=80,
                    )
                    grouped[key] = candidate
                candidate.source_fragment_ids.append(fragment_id)

        return sorted(
            grouped.values(),
            key=lambda candidate: (candidate.priority, candidate.candidate_id),
        )
