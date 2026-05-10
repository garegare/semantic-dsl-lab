from pathlib import Path

from semantic_dsl_lab.models.bootstrap import DraftEvaluationResult
from semantic_dsl_lab.pipeline.extraction_pipeline import ExtractionPipeline
from semantic_dsl_lab.services.bootstrap_draft_compiler import BootstrapDraftCompiler
from semantic_dsl_lab.services.resource_bundle_resolver import ResourceBundleResolver


class DraftEvaluationService:
    """temporary resource を使った抽出前後の比較を行う。"""

    def __init__(self) -> None:
        self.bootstrap_draft_compiler = BootstrapDraftCompiler()
        self.extraction_pipeline = ExtractionPipeline()
        self.resource_bundle_resolver = ResourceBundleResolver()

    def evaluate(
        self,
        *,
        source_ref: str,
        source_text: str,
        bootstrap_dir: Path,
        tmp_resource_dir: Path,
        base_profile_path: Path | None = None,
        document_profile_path: Path | None = None,
        concepts_path: Path | None = None,
        results_path: Path | None = None,
        templates_path: Path | None = None,
        normalization_dir: Path | None = None,
        include_candidate_statuses: list[str] | None = None,
    ) -> DraftEvaluationResult:
        """approved resource と temporary resource の抽出件数差分を返す。"""
        runtime_bundle = self.resource_bundle_resolver.resolve(
            input_overrides=ExtractionPipeline.resource_bundle_resolver_input(
                base_profile_path=base_profile_path,
                document_profile_path=document_profile_path,
                concepts_path=concepts_path,
                concept_registry_path=None,
                results_path=results_path,
                templates_path=templates_path,
                normalization_dir=normalization_dir,
            )
        )
        before = self.extraction_pipeline.extract(
            source_ref=source_ref,
            source_text=source_text,
            resource_bundle=runtime_bundle,
        )
        compiled = self.bootstrap_draft_compiler.compile(
            bootstrap_dir=bootstrap_dir,
            output_dir=tmp_resource_dir,
            concepts_path=concepts_path,
            results_path=results_path,
            templates_path=templates_path,
            document_profile_path=document_profile_path,
            include_candidate_statuses=include_candidate_statuses,
        )
        after = self.extraction_pipeline.extract(
            source_ref=source_ref,
            source_text=source_text,
            base_profile_path=Path(runtime_bundle.profile_stack.base_profile_path),
            document_profile_path=Path(compiled.document_profile_path),
            concepts_path=Path(compiled.concepts_path),
            results_path=Path(compiled.results_path),
            templates_path=Path(compiled.templates_path),
            normalization_dir=Path(runtime_bundle.normalization_dir),
        )
        return DraftEvaluationResult(
            before_rules=len(before.rules),
            after_rules=len(after.rules),
            before_fallback_queue=len(before.fallback_queue),
            after_fallback_queue=len(after.fallback_queue),
            before_review_queue=len(before.review_queue),
            after_review_queue=len(after.review_queue),
            notes=list(compiled.notes),
        )
