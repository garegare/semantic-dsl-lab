from semantic_dsl_lab.models.fragment import FragmentValidationReport
from semantic_dsl_lab.models.profile import ProfileImprovementCandidate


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
    ) -> list[ProfileImprovementCandidate]:
        """fragment validation report を profile 改善候補へまとめる。"""
        grouped: dict[tuple[str, str | None, str], ProfileImprovementCandidate] = {}

        for report in reports:
            for issue in report.blocking_issues:
                key: tuple[str, str | None, str] = (
                    "add_split_rule",
                    "split_after_condition_clause",
                    issue,
                )
                candidate = grouped.get(key)
                if candidate is None:
                    candidate = self._build_candidate(
                        candidate_id=f"PIC-{len(grouped) + 1:03d}",
                        kind="add_split_rule",
                        effect="split_after_condition_clause",
                        summary="条件節の split rule を追加または補強する",
                        source_fragment_ids=[],
                        source_issue=issue,
                        suggested_pattern="(場合|とき|時|際|なら)(、|は、|は)",
                        priority=30,
                    )
                    grouped[key] = candidate
                candidate.source_fragment_ids.append(report.analysis_fragment_id)

            for issue in report.warning_issues:
                if issue == "condition-like clause may need split":
                    key = (
                        "review_split_rule",
                        "split_after_condition_clause",
                        issue,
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
                            source_issue=issue,
                            suggested_pattern="(場合|とき|時|際|なら)(、|は、|は)",
                            priority=60,
                        )
                        grouped[key] = candidate
                    candidate.source_fragment_ids.append(report.analysis_fragment_id)

                if issue in {
                    "context dependency detected",
                    "exception clause has no previous context",
                }:
                    key = ("add_context_rule", None, issue)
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
                            source_issue=issue,
                            suggested_pattern=None,
                            priority=70,
                        )
                        grouped[key] = candidate
                    candidate.source_fragment_ids.append(report.analysis_fragment_id)

        return sorted(
            grouped.values(),
            key=lambda candidate: (candidate.priority, candidate.candidate_id),
        )
