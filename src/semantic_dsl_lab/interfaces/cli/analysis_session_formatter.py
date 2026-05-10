import re
from pathlib import Path

from semantic_dsl_lab.models.analysis_session import AnalysisSessionRecord
from semantic_dsl_lab.models.bootstrap import (
    BootstrapReviewItem,
    CandidateSimilarity,
    CandidateSimilarityGroup,
    ConceptCandidate,
)


class AnalysisSessionFormatter:
    def print_startup_screen(
        self,
        sessions_root: Path,
        sessions: list[AnalysisSessionRecord],
    ) -> None:
        print("=== ANALYSIS SESSION STARTUP ===")
        print(f"FIELD sessions_root: {sessions_root}")
        print(f"FIELD session_count: {len(sessions)}")
        for index, record in enumerate(sessions, start=1):
            print(
                f"SESSION {index}: "
                f"{record.session_id} | status={record.status} | "
                f"source={Path(record.source_path).name} | "
                f"completed={record.completed_review_items}/{record.total_review_items}"
            )
        print("ACTIONS: <number>=select-session / n=new-session / q=quit")

    def print_session_menu(self, record: AnalysisSessionRecord) -> None:
        print("=== SESSION MENU ===")
        print(f"FIELD session_id: {record.session_id}")
        print(f"FIELD source_path: {record.source_path}")
        print(f"FIELD status: {record.status}")
        print(f"FIELD review_progress: {record.completed_review_items}/{record.total_review_items}")
        print("ACTIONS: r=resume / i=inspect / u=rebuild-artifacts / d=delete / b=back / q=quit")

    def print_session_summary(self, record: AnalysisSessionRecord) -> None:
        pending = record.total_review_items - record.completed_review_items
        print(f"FIELD session_id: {record.session_id}")
        print(f"FIELD source_path: {record.source_path}")
        print(f"FIELD status: {record.status}")
        print(f"FIELD total_review_items: {record.total_review_items}")
        print(f"FIELD completed_review_items: {record.completed_review_items}")
        print(f"FIELD pending_review_items: {pending}")
        print(f"FIELD updated_at: {record.updated_at}")

    def print_review_common_fields(
        self,
        record: AnalysisSessionRecord,
        item: BootstrapReviewItem,
        candidate: ConceptCandidate,
        similarities: list[CandidateSimilarity],
        group: CandidateSimilarityGroup | None = None,
    ) -> None:
        print(f"FIELD session_id: {record.session_id}")
        print(f"FIELD review_id: {item.review_id}")
        print(f"FIELD candidate_id: {candidate.candidate_id}")
        print(f"FIELD local_concept_id: {candidate.local_concept_id}")
        print(f"FIELD surface: {candidate.surface}")
        print(f"FIELD suggested_concept_id: {candidate.suggested_concept_id}")
        print(f"FIELD suggested_type: {candidate.suggested_type}")
        print(f"FIELD source_text: {item.source_text}")
        print(
            "FIELD source_text_preview_split: "
            f"{' | '.join(self.preview_split_text(item.source_text))}"
        )
        print(f"FIELD shallow_roles: {', '.join(candidate.roles) if candidate.roles else '-'}")
        related = ", ".join(self.related_candidate_ids(candidate.candidate_id, similarities)) or "-"
        print(f"FIELD related_candidates: {related}")
        warnings = ", ".join(
            warning.warning_label for warning in candidate.warnings + item.warnings
        ) or "-"
        print(f"FIELD warnings: {warnings}")
        queue_type = "group_review" if group is not None else "single_review"
        queue_reason_labels = self.queue_reason_labels(
            item=item,
            candidate=candidate,
            similarities=similarities,
            group=group,
        )
        queue_reason_summary = self.queue_reason_summary(
            queue_type=queue_type,
            queue_reason_labels=queue_reason_labels,
            group=group,
        )
        queue_evidence = self.queue_evidence(
            item=item,
            candidate=candidate,
            similarities=similarities,
            group=group,
        )
        print(f"FIELD queue_type: {queue_type}")
        queue_reason_label_text = ", ".join(queue_reason_labels) if queue_reason_labels else "-"
        print(f"FIELD queue_reason_labels: {queue_reason_label_text}")
        print(f"FIELD queue_reason_summary: {queue_reason_summary}")
        print(f"FIELD queue_evidence: {' || '.join(queue_evidence) if queue_evidence else '-'}")
        print(f"FIELD suggestion: {item.suggestion}")
        print(f"FIELD evidence: {' || '.join(candidate.evidence[:3] or item.evidence[:3]) or '-'}")

    def print_group_fields(self, group: CandidateSimilarityGroup) -> None:
        print(f"FIELD group_id: {group.group_id}")
        print(f"FIELD group_type: {group.group_type}")
        print(f"FIELD representative_candidate_id: {group.representative_candidate_id or ''}")
        print(f"FIELD group_candidate_ids: {', '.join(group.candidate_ids)}")
        print(f"FIELD group_reasons: {', '.join(group.reasons) if group.reasons else '-'}")

    def print_candidate_inspect_screen(
        self,
        candidate: ConceptCandidate,
        similarities: list[CandidateSimilarity],
    ) -> None:
        print("=== INSPECT CANDIDATE ===")
        print(f"FIELD candidate_id: {candidate.candidate_id}")
        print(f"FIELD local_concept_id: {candidate.local_concept_id}")
        print(f"FIELD surface: {candidate.surface}")
        print(f"FIELD suggested_concept_id: {candidate.suggested_concept_id}")
        print(f"FIELD suggested_type: {candidate.suggested_type}")
        print(f"FIELD aliases: {', '.join(candidate.aliases) if candidate.aliases else '-'}")
        source_fragments = ", ".join(candidate.source_fragment_ids) or "-"
        source_blocks = ", ".join(candidate.source_block_ids) or "-"
        print(f"FIELD source_fragment_ids: {source_fragments}")
        print(f"FIELD source_block_ids: {source_blocks}")
        headings = " || ".join(" > ".join(path) for path in candidate.heading_paths) or "-"
        print(f"FIELD heading_paths: {headings}")
        print(f"FIELD shallow_roles: {', '.join(candidate.roles) if candidate.roles else '-'}")
        print(f"FIELD confidence: {candidate.confidence}")
        related = ", ".join(self.related_candidate_ids(candidate.candidate_id, similarities)) or "-"
        print(f"FIELD related_candidates: {related}")
        warnings = ", ".join(warning.warning_label for warning in candidate.warnings) or "-"
        print(f"FIELD warnings: {warnings}")
        print("FIELD evidence:")
        for evidence in candidate.evidence[:5]:
            print(f"- {evidence}")

    def related_candidate_ids(
        self,
        candidate_id: str,
        similarities: list[CandidateSimilarity],
    ) -> list[str]:
        related: list[str] = []
        for similarity in similarities:
            if similarity.left_candidate_id == candidate_id:
                related.append(similarity.right_candidate_id)
            elif similarity.right_candidate_id == candidate_id:
                related.append(similarity.left_candidate_id)
        return list(dict.fromkeys(related))

    def preview_split_text(self, text: str) -> list[str]:
        tokens = re.findall(r"[A-Za-z0-9_]+|[一-龥ぁ-んァ-ヶー]+|\\S", text)
        return tokens or [text]

    def queue_reason_labels(
        self,
        *,
        item: BootstrapReviewItem,
        candidate: ConceptCandidate,
        similarities: list[CandidateSimilarity],
        group: CandidateSimilarityGroup | None,
    ) -> list[str]:
        labels: list[str] = []
        if group is not None:
            labels.append("similarity_group")
            labels.extend(
                similarity.relation_type
                for similarity in self._relevant_group_similarities(
                    candidate_id=candidate.candidate_id,
                    similarities=similarities,
                    group=group,
                )
            )
            if group.group_type == "needs_review":
                labels.append("manual_review_fallback")
        explicit_warning_labels = {
            "subspan_candidate",
            "granularity_candidate",
            "product_conflict",
        }
        warning_labels = [
            warning.warning_label for warning in [*candidate.warnings, *item.warnings]
        ]
        labels.extend(
            warning_label
            for warning_label in warning_labels
            if warning_label in explicit_warning_labels
        )
        if any(warning_label not in explicit_warning_labels for warning_label in warning_labels):
            labels.append("generic_warning")
        if group is not None and group.warnings:
            labels.append("generic_warning")
        if not labels:
            labels.append("manual_review_fallback")
        return list(dict.fromkeys(labels))

    def queue_reason_summary(
        self,
        *,
        queue_type: str,
        queue_reason_labels: list[str],
        group: CandidateSimilarityGroup | None,
    ) -> str:
        if group is not None:
            summary = (
                f"{queue_type} because candidate belongs to {group.group_type} "
                f"group {group.group_id}"
            )
            if "manual_review_fallback" in queue_reason_labels:
                return summary + " and the group is marked unsafe to auto-resolve"
            return summary
        if queue_reason_labels == ["manual_review_fallback"]:
            return "single_review because no similarity group or explicit warning trigger was found"
        if queue_reason_labels == ["generic_warning"]:
            return "single_review because candidate warnings require manual confirmation"
        return (
            f"{queue_type} because candidate hit review triggers: "
            f"{', '.join(queue_reason_labels)}"
        )

    def queue_evidence(
        self,
        *,
        item: BootstrapReviewItem,
        candidate: ConceptCandidate,
        similarities: list[CandidateSimilarity],
        group: CandidateSimilarityGroup | None,
    ) -> list[str]:
        evidence: list[str] = []
        if group is not None:
            evidence.append(f"group_id:{group.group_id}")
            evidence.append(f"group_type:{group.group_type}")
            if group.representative_candidate_id:
                evidence.append(
                    "group_representative_candidate_id:"
                    f"{group.representative_candidate_id}"
                )
            evidence.extend(f"group_reason:{reason}" for reason in group.reasons[:3])
            evidence.extend(f"group_warning:{warning}" for warning in group.warnings[:3])
            evidence.extend(
                (
                    f"similarity:{similarity.similarity_id}:{similarity.relation_type}:"
                    f"{similarity.score}"
                )
                for similarity in self._relevant_group_similarities(
                    candidate_id=candidate.candidate_id,
                    similarities=similarities,
                    group=group,
                )[:3]
            )
        evidence.extend(
            f"warning:{warning.warning_label}"
            for warning in [*candidate.warnings, *item.warnings][:3]
        )
        if not evidence and item.related_candidate_ids:
            evidence.extend(
                f"related_candidate:{candidate_id}"
                for candidate_id in item.related_candidate_ids[:3]
            )
        return list(dict.fromkeys(evidence))

    def _relevant_group_similarities(
        self,
        *,
        candidate_id: str,
        similarities: list[CandidateSimilarity],
        group: CandidateSimilarityGroup,
    ) -> list[CandidateSimilarity]:
        group_candidate_ids = set(group.candidate_ids)
        return [
            similarity
            for similarity in similarities
            if (
                similarity.left_candidate_id in group_candidate_ids
                and similarity.right_candidate_id in group_candidate_ids
                and candidate_id
                in {similarity.left_candidate_id, similarity.right_candidate_id}
            )
        ]
