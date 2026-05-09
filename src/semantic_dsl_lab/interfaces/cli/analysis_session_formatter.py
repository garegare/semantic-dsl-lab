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
