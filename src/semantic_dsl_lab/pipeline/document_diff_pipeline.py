from __future__ import annotations

from pathlib import Path

from semantic_dsl_lab.models.diff import AstDiff, DocumentDiffResult, FragmentDiff
from semantic_dsl_lab.pipeline.extraction_pipeline import ExtractionPipeline
from semantic_dsl_lab.services.ast_diff_service import AstDiffService
from semantic_dsl_lab.services.fragment_diff_service import FragmentDiffService
from semantic_dsl_lab.services.fragment_lineage_service import FragmentLineageService


class DocumentDiffPipeline:
    """旧/新文書の Fragment 差分と AST 差分を組み立てる。"""

    def __init__(self) -> None:
        self.extraction_pipeline = ExtractionPipeline()
        self.fragment_diff_service = FragmentDiffService()
        self.fragment_lineage_service = FragmentLineageService()
        self.ast_diff_service = AstDiffService()

    def diff(
        self,
        *,
        old_source_ref: str,
        old_source_text: str,
        new_source_ref: str,
        new_source_text: str,
        old_base_profile_path: Path | None = None,
        old_document_profile_path: Path | None = None,
        old_concepts_path: Path | None = None,
        old_results_path: Path | None = None,
        old_templates_path: Path | None = None,
        new_base_profile_path: Path | None = None,
        new_document_profile_path: Path | None = None,
        new_concepts_path: Path | None = None,
        new_results_path: Path | None = None,
        new_templates_path: Path | None = None,
    ) -> DocumentDiffResult:
        old_result = self.extraction_pipeline.extract(
            source_ref=old_source_ref,
            source_text=old_source_text,
            base_profile_path=old_base_profile_path,
            document_profile_path=old_document_profile_path,
            concepts_path=old_concepts_path,
            results_path=old_results_path,
            templates_path=old_templates_path,
        )
        new_result = self.extraction_pipeline.extract(
            source_ref=new_source_ref,
            source_text=new_source_text,
            base_profile_path=new_base_profile_path,
            document_profile_path=new_document_profile_path,
            concepts_path=new_concepts_path,
            results_path=new_results_path,
            templates_path=new_templates_path,
        )
        fragment_diffs = self.fragment_diff_service.compare(
            old_result.analysis_fragments,
            new_result.analysis_fragments,
        )
        self.fragment_lineage_service.apply(
            old_result.analysis_fragments,
            new_result.analysis_fragments,
            old_result.rules,
            new_result.rules,
            fragment_diffs,
        )
        ast_diffs = self.ast_diff_service.compare(
            old_result.rules,
            new_result.rules,
            fragment_diffs,
        )
        return DocumentDiffResult(
            old_document_id=old_source_ref,
            new_document_id=new_source_ref,
            fragment_diffs=fragment_diffs,
            ast_diffs=ast_diffs,
            summary=self._summarize(fragment_diffs, ast_diffs),
        )

    @staticmethod
    def _summarize(
        fragment_diffs: list[FragmentDiff],
        ast_diffs: list[AstDiff],
    ) -> dict[str, int]:
        summary: dict[str, int] = {
            "fragments_unchanged": 0,
            "fragments_moved": 0,
            "fragments_heading_changed": 0,
            "fragments_text_changed": 0,
            "fragments_added": 0,
            "fragments_removed": 0,
            "fragments_possibly_same": 0,
            "ast_unchanged": 0,
            "ast_modified": 0,
            "ast_added": 0,
            "ast_removed": 0,
        }
        for fragment_diff in fragment_diffs:
            key = f"fragments_{fragment_diff.diff_type}"
            summary[key] = summary.get(key, 0) + 1
        for ast_diff in ast_diffs:
            key = f"ast_{ast_diff.diff_type}"
            summary[key] = summary.get(key, 0) + 1
        return summary
