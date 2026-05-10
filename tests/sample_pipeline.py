from pathlib import Path

from semantic_dsl_lab.models.resource_bundle import ResolvedResourceBundle
from semantic_dsl_lab.pipeline.extraction_pipeline import ExtractionPipeline, ExtractionResult
from tests.resource_paths import TEST_RESOURCES_DIR

SAMPLE_RESOURCE_KWARGS = {
    "base_profile_path": TEST_RESOURCES_DIR / "profiles" / "base_profile.json",
    "document_profile_path": TEST_RESOURCES_DIR
    / "profiles"
    / "domains"
    / "login_spec_profile.json",
    "concepts_path": TEST_RESOURCES_DIR / "concepts" / "login_concepts.json",
    "results_path": TEST_RESOURCES_DIR / "results" / "default_results.json",
    "templates_path": TEST_RESOURCES_DIR / "templates" / "default_templates.json",
}


class SampleExtractionPipeline(ExtractionPipeline):
    def extract(
        self,
        source_ref: str,
        source_text: str,
        base_profile_path: Path | None = None,
        document_profile_path: Path | None = None,
        concepts_path: Path | None = None,
        concept_registry_path: Path | None = None,
        results_path: Path | None = None,
        templates_path: Path | None = None,
        normalization_dir: Path | None = None,
        resource_bundle: ResolvedResourceBundle | None = None,
    ) -> ExtractionResult:
        return super().extract(
            source_ref=source_ref,
            source_text=source_text,
            base_profile_path=base_profile_path or SAMPLE_RESOURCE_KWARGS["base_profile_path"],
            document_profile_path=(
                document_profile_path or SAMPLE_RESOURCE_KWARGS["document_profile_path"]
            ),
            concepts_path=concepts_path or SAMPLE_RESOURCE_KWARGS["concepts_path"],
            concept_registry_path=concept_registry_path,
            results_path=results_path or SAMPLE_RESOURCE_KWARGS["results_path"],
            templates_path=templates_path or SAMPLE_RESOURCE_KWARGS["templates_path"],
            normalization_dir=normalization_dir,
            resource_bundle=resource_bundle,
        )
