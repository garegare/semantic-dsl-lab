from semantic_dsl_lab.models.fragment import FragmentValidationReport
from semantic_dsl_lab.models.profile import ProfileImprovementCandidate
from semantic_dsl_lab.models.review import ReviewItem, ReviewNoteSignal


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
        evidence: list[str],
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
            evidence=evidence,
            priority=priority,
        )

    @staticmethod
    def _parse_reviewer_note(review_item: ReviewItem) -> list[ReviewNoteSignal]:
        """reviewer note から profile 改善向けの signal を抽出する。"""
        note = review_item.reviewer_note.strip()
        if not note:
            return []

        signals: list[ReviewNoteSignal] = []
        if "note" in note and "適用範囲" in note:
            signals.append(
                ReviewNoteSignal(
                    kind="clarify_scope",
                    effect="clarify_note_scope",
                    summary="note block の適用範囲を section または前文へ結び付ける",
                    evidence=note,
                    suggested_pattern=r"^>\s+",
                )
            )
        if "table" in note and "header" in note:
            signals.append(
                ReviewNoteSignal(
                    kind="add_table_rule",
                    effect="capture_table_header_context",
                    summary="table header を parser metadata と review に残す",
                    evidence=note,
                    suggested_pattern=r"^\|.+\|$",
                )
            )
        if "文脈" in note or "context" in note:
            signals.append(
                ReviewNoteSignal(
                    kind="add_context_rule",
                    effect=None,
                    summary="前後文脈を review と trace に残す補助ルールを追加する",
                    evidence=note,
                )
            )
        if "split" in note or "分割" in note:
            signals.append(
                ReviewNoteSignal(
                    kind="review_split_rule",
                    effect="split_after_condition_clause",
                    summary="split rule の妥当性を review 起点で再確認する",
                    evidence=note,
                    suggested_pattern="(場合|とき|時|際|なら)(、|は、|は)",
                )
            )

        if not signals:
            signals.append(
                ReviewNoteSignal(
                    kind="review_feedback",
                    effect=None,
                    summary="reviewer note を profile 改善 backlog として集約する",
                    evidence=note,
                )
            )
        return signals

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
                        evidence=[],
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
                            evidence=[],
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
                            evidence=[],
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
                            evidence=[],
                            priority=65,
                        )
                        grouped[key] = candidate
                    candidate.source_fragment_ids.append(report.analysis_fragment_id)

        for review_item in review_items or []:
            fragment_id = review_item.analysis_fragment_id
            if fragment_id is None:
                continue
            note_signals = (
                review_item.reviewer_note_signals
                if review_item.reviewer_note_signals
                else self._parse_reviewer_note(review_item)
            )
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
                            evidence=[],
                            priority=62,
                        )
                        grouped[key] = candidate
                    candidate.source_fragment_ids.append(fragment_id)

            for signal in note_signals:
                key = (signal.kind, signal.effect, signal.summary)
                candidate = grouped.get(key)
                if candidate is None:
                    candidate = self._build_candidate(
                        candidate_id=f"PIC-{len(grouped) + 1:03d}",
                        kind=signal.kind,
                        effect=signal.effect,
                        summary=signal.summary,
                        source_fragment_ids=[],
                        source_issue="reviewer_note",
                        suggested_pattern=signal.suggested_pattern,
                        evidence=[],
                        priority=80,
                    )
                    grouped[key] = candidate
                candidate.source_fragment_ids.append(fragment_id)
                if signal.evidence and signal.evidence not in candidate.evidence:
                    candidate.evidence.append(signal.evidence)

        return sorted(
            grouped.values(),
            key=lambda candidate: (candidate.priority, candidate.candidate_id),
        )
