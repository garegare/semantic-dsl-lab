from pathlib import Path

from semantic_dsl_lab.models.bootstrap import ResourceBootstrapResult
from semantic_dsl_lab.models.resource_bundle import ResolvedResourceBundle, ResourceInputOverrides
from semantic_dsl_lab.repositories.bootstrap_seed_repository import BootstrapSeedRepository
from semantic_dsl_lab.repositories.concept_repository import ConceptRepository
from semantic_dsl_lab.repositories.profile_repository import ProfileRepository
from semantic_dsl_lab.repositories.result_repository import ResultRepository
from semantic_dsl_lab.repositories.template_repository import TemplateRepository
from semantic_dsl_lab.services.ai_candidate_review_input_builder import (
    AICandidateReviewInputBuilder,
)
from semantic_dsl_lab.services.bootstrap_review_service import BootstrapReviewService
from semantic_dsl_lab.services.candidate_similarity_service import CandidateSimilarityService
from semantic_dsl_lab.services.concept_candidate_extractor import ConceptCandidateExtractor
from semantic_dsl_lab.services.document_parser_service import DocumentParserService
from semantic_dsl_lab.services.effective_profile_service import EffectiveProfileService
from semantic_dsl_lab.services.fragment_service import FragmentService
from semantic_dsl_lab.services.normalization_service import NormalizationService
from semantic_dsl_lab.services.parse_service import ParseService
from semantic_dsl_lab.services.profile_candidate_extractor import ProfileCandidateExtractor
from semantic_dsl_lab.services.resource_bundle_resolver import ResourceBundleResolver
from semantic_dsl_lab.services.resource_draft_writer import ResourceDraftWriter
from semantic_dsl_lab.services.result_candidate_extractor import ResultCandidateExtractor
from semantic_dsl_lab.services.template_candidate_extractor import TemplateCandidateExtractor


class ResourceBootstrapPipeline:
    """実文から resource 候補の draft を作る pipeline。"""

    def __init__(self) -> None:
        self.bootstrap_seed_repository = BootstrapSeedRepository()
        self.concept_repository = ConceptRepository()
        self.result_repository = ResultRepository()
        self.template_repository = TemplateRepository()
        self.profile_repository = ProfileRepository()
        self.effective_profile_service = EffectiveProfileService(self.profile_repository)
        self.resource_bundle_resolver = ResourceBundleResolver()

        self.document_parser_service = DocumentParserService()
        self.fragment_service = FragmentService()
        self.parse_service = ParseService()
        self.result_candidate_extractor = ResultCandidateExtractor()
        self.template_candidate_extractor = TemplateCandidateExtractor()
        self.profile_candidate_extractor = ProfileCandidateExtractor()
        self.candidate_similarity_service = CandidateSimilarityService()
        self.ai_candidate_review_input_builder = AICandidateReviewInputBuilder()
        self.bootstrap_review_service = BootstrapReviewService()
        self.resource_draft_writer = ResourceDraftWriter()

    def bootstrap(
        self,
        source_ref: str,
        source_text: str,
        base_profile_path: Path | None = None,
        document_profile_path: Path | None = None,
        concepts_path: Path | None = None,
        results_path: Path | None = None,
        templates_path: Path | None = None,
        normalization_dir: Path | None = None,
        concept_seed_path: Path | None = None,
        output_dir: Path | None = None,
        resource_bundle: ResolvedResourceBundle | None = None,
    ) -> ResourceBootstrapResult:
        """source_text から draft resource 候補を作る。"""
        runtime_bundle = self.resource_bundle_resolver.resolve(
            input_overrides=ResourceInputOverrides.from_paths(
                base_profile_path=str(base_profile_path) if base_profile_path is not None else None,
                overlay_profile_paths=(
                    [str(document_profile_path)] if document_profile_path is not None else None
                ),
                concepts_path=str(concepts_path) if concepts_path is not None else None,
                results_path=str(results_path) if results_path is not None else None,
                templates_path=str(templates_path) if templates_path is not None else None,
                normalization_dir=str(normalization_dir) if normalization_dir is not None else None,
            ),
            saved_bundle=resource_bundle,
        )
        normalization_service = NormalizationService(
            normalization_path=Path(runtime_bundle.normalization_dir)
        )
        concepts = self.concept_repository.load(Path(runtime_bundle.concepts_path))
        results = self.result_repository.load(Path(runtime_bundle.results_path))
        # bootstrap は既存 template も参照するが、現段では重複排除用途のみで保持する。
        self.template_repository.load(Path(runtime_bundle.templates_path))
        base_profile, effective_profile = self.effective_profile_service.resolve_stack(
            runtime_bundle.profile_stack
        )
        concept_seed_entries = (
            self.bootstrap_seed_repository.load_concept_seeds(concept_seed_path)
            if concept_seed_path is not None
            else []
        )
        concept_candidate_extractor = ConceptCandidateExtractor(
            concept_seed_entries=concept_seed_entries,
            context_terms=list(effective_profile.ai_candidate_review.context_terms),
            suppressed_terms=list(effective_profile.ai_candidate_review.suppressed_terms),
            manual_terms=list(effective_profile.ai_candidate_review.manual_terms),
            normalization_service=normalization_service,
        )
        self.result_candidate_extractor = ResultCandidateExtractor(
            normalization_service=normalization_service
        )
        self.template_candidate_extractor = TemplateCandidateExtractor(
            normalization_service=normalization_service
        )
        self.profile_candidate_extractor = ProfileCandidateExtractor(
            normalization_service=normalization_service
        )
        self.candidate_similarity_service = CandidateSimilarityService(
            normalization_service=normalization_service
        )

        document_parse_result = self.document_parser_service.parse(
            source_ref=source_ref,
            source_text=source_text,
        )
        raw_fragments, analysis_fragments = self.fragment_service.create_fragments(
            parse_result=document_parse_result,
            base_profile=base_profile,
            document_profile=effective_profile,
        )
        parsed_fragments = {
            fragment.fragment_id: self.parse_service.parse(fragment)
            for fragment in analysis_fragments
        }
        concept_candidates = concept_candidate_extractor.extract(
            analysis_fragments=analysis_fragments,
            existing_concepts=concepts,
            parsed_fragments=parsed_fragments,
        )
        result_candidates = self.result_candidate_extractor.extract(
            analysis_fragments=analysis_fragments,
            existing_results=results,
        )
        template_candidates = self.template_candidate_extractor.extract(
            analysis_fragments=analysis_fragments,
            concept_candidates=concept_candidates,
        )
        profile_rule_candidates = self.profile_candidate_extractor.extract(
            analysis_fragments=analysis_fragments,
            document_blocks=document_parse_result.blocks,
            concept_candidates=concept_candidates,
        )
        (
            candidate_similarities,
            candidate_similarity_groups,
            _ai_candidate_review_inputs,
        ) = self.candidate_similarity_service.analyze_concept_candidates(concept_candidates)
        review_items = self.bootstrap_review_service.build_review_items(
            concept_candidates=concept_candidates,
            result_candidates=result_candidates,
            template_candidates=template_candidates,
            profile_rule_candidates=profile_rule_candidates,
            candidate_similarity_groups=candidate_similarity_groups,
            candidate_similarities=candidate_similarities,
        )
        ai_review_artifacts = AICandidateReviewInputBuilder(
            contextual_merge_blocklist=list(
                effective_profile.ai_candidate_review.contextual_merge_blocklist
            ),
            protected_phrases=list(effective_profile.ai_candidate_review.protected_phrases),
            protected_singleton_terms=list(
                effective_profile.ai_candidate_review.protected_singleton_terms
            ),
            contextual_protected_terms=list(
                effective_profile.ai_candidate_review.contextual_protected_terms
            ),
            context_terms=list(effective_profile.ai_candidate_review.context_terms),
            suppressed_terms=list(effective_profile.ai_candidate_review.suppressed_terms),
            manual_terms=list(effective_profile.ai_candidate_review.manual_terms),
        ).build_review_artifacts(
            concept_candidates=concept_candidates,
            review_items=review_items,
            similarities=candidate_similarities,
            similarity_groups=candidate_similarity_groups,
        )
        result = self.bootstrap_review_service.build_result(
            concept_candidates=concept_candidates,
            result_candidates=result_candidates,
            template_candidates=template_candidates,
            profile_rule_candidates=profile_rule_candidates,
            candidate_similarities=candidate_similarities,
            candidate_similarity_groups=candidate_similarity_groups,
            ai_candidate_review_inputs=ai_review_artifacts.ai_review_inputs,
            ai_manual_review_items=ai_review_artifacts.ai_manual_review_items,
            ai_review_input_skipped=ai_review_artifacts.ai_review_input_skipped,
        )

        if output_dir is not None:
            self.resource_draft_writer.write(output_dir=output_dir, result=result)

        return result
