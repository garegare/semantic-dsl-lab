from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from semantic_dsl_lab.models.candidate_graph import CandidateGraph
from semantic_dsl_lab.models.document_block import (
    DocumentBlock,
    DocumentBlockValidationReport,
    DocumentParseResult,
)
from semantic_dsl_lab.models.external_document import AdaptedDocument
from semantic_dsl_lab.models.fragment import (
    AnalysisFragment,
    FragmentValidationReport,
    RawFragment,
)
from semantic_dsl_lab.models.link import Link, LinkReviewItem
from semantic_dsl_lab.models.profile import ProfileImprovementCandidate
from semantic_dsl_lab.models.queue_handling import LlmAssistPayload, QueueHandlingPlan
from semantic_dsl_lab.models.resource_bundle import (
    ResolvedResourceBundle,
    ResourceInputOverrides,
    SharedRegistryPathRef,
)
from semantic_dsl_lab.models.review import QueueItem, ReviewItem
from semantic_dsl_lab.models.rule import Rule
from semantic_dsl_lab.models.spec_knowledge import SpecKnowledgeNode, SpecKnowledgeSummary
from semantic_dsl_lab.models.template import TemplateMatchResult
from semantic_dsl_lab.models.trace import ConfidenceBreakdown, ParseTrace
from semantic_dsl_lab.repositories.concept_registry_repository import (
    ConceptRegistryRepository,
)
from semantic_dsl_lab.repositories.concept_repository import ConceptRepository
from semantic_dsl_lab.repositories.profile_repository import ProfileRepository
from semantic_dsl_lab.repositories.result_repository import ResultRepository
from semantic_dsl_lab.repositories.template_repository import TemplateRepository
from semantic_dsl_lab.services.ast_builder_service import AstBuilderService
from semantic_dsl_lab.services.candidate_graph_service import CandidateGraphService
from semantic_dsl_lab.services.concept_registry_resolver import ConceptRegistryResolver
from semantic_dsl_lab.services.confidence_service import ConfidenceService
from semantic_dsl_lab.services.document_parser_service import DocumentParserService
from semantic_dsl_lab.services.document_validation_service import DocumentValidationService
from semantic_dsl_lab.services.dsl_renderer_service import DslRendererService
from semantic_dsl_lab.services.effective_profile_service import EffectiveProfileService
from semantic_dsl_lab.services.fragment_service import FragmentService
from semantic_dsl_lab.services.fragment_validation_service import FragmentValidationService
from semantic_dsl_lab.services.link_review_service import LinkReviewService
from semantic_dsl_lab.services.link_service import LinkService
from semantic_dsl_lab.services.llm_assist_payload_service import LlmAssistPayloadService
from semantic_dsl_lab.services.normalization_service import NormalizationService
from semantic_dsl_lab.services.parse_service import ParseService
from semantic_dsl_lab.services.profile_improvement_service import ProfileImprovementService
from semantic_dsl_lab.services.queue_planner_service import QueuePlannerService
from semantic_dsl_lab.services.queue_policy_service import QueuePolicyService
from semantic_dsl_lab.services.regeneration_service import RegenerationService
from semantic_dsl_lab.services.resource_bundle_resolver import ResourceBundleResolver
from semantic_dsl_lab.services.review_service import ReviewService
from semantic_dsl_lab.services.rule_relation_resolver import RuleRelationResolver
from semantic_dsl_lab.services.rule_service import RuleService
from semantic_dsl_lab.services.spec_knowledge_index_service import SpecKnowledgeIndexService
from semantic_dsl_lab.services.template_match_service import TemplateMatchService
from semantic_dsl_lab.services.trace_service import TraceService


class ExtractionResult(BaseModel):
    """抽出パイプラインの返却値をまとめた DTO。"""

    document_parse_result: DocumentParseResult | None = None
    document_blocks: list[DocumentBlock] = Field(default_factory=list)
    document_block_validation_reports: list[DocumentBlockValidationReport] = Field(
        default_factory=list
    )
    raw_fragments: list[RawFragment] = Field(default_factory=list)
    analysis_fragments: list[AnalysisFragment] = Field(default_factory=list)
    fragment_validation_reports: list[FragmentValidationReport] = Field(default_factory=list)
    profile_improvement_candidates: list[ProfileImprovementCandidate] = Field(
        default_factory=list
    )
    fallback_queue: list[QueueItem] = Field(default_factory=list)
    review_queue: list[QueueItem] = Field(default_factory=list)
    queue_handling_plans: list[QueueHandlingPlan] = Field(default_factory=list)
    llm_assist_payloads: list[LlmAssistPayload] = Field(default_factory=list)
    rules: list[Rule] = Field(default_factory=list)
    review_items: list[ReviewItem] = Field(default_factory=list)
    parse_traces: list[ParseTrace] = Field(default_factory=list)
    links: list[Link] = Field(default_factory=list)
    link_review_items: list[LinkReviewItem] = Field(default_factory=list)
    spec_knowledge_nodes: list[SpecKnowledgeNode] = Field(default_factory=list)
    spec_knowledge_summary: SpecKnowledgeSummary = Field(default_factory=SpecKnowledgeSummary)


class RuleBuildContext(BaseModel):
    """Rule 後段生成に必要な中間データ。"""

    rule: Rule
    fragment: AnalysisFragment
    raw_fragments: list[RawFragment] = Field(default_factory=list)
    fragment_validation_report: FragmentValidationReport
    block_type: str | None = None
    candidate_graph: CandidateGraph
    match_result: TemplateMatchResult
    confidence_breakdown: ConfidenceBreakdown
    stage1_links: list[Link] = Field(default_factory=list)


class ExtractionPipeline:
    """resource 読み込みから Rule 生成までを束ねる pipeline。"""

    EXPERIMENTAL_TEMPLATE_IDS = {"T009"}

    @staticmethod
    def _collect_ast_concept_ids(payload: Any) -> list[str]:
        concept_ids: list[str] = []
        if isinstance(payload, str):
            if payload.startswith("C_"):
                concept_ids.append(payload)
            return concept_ids
        if isinstance(payload, list):
            for item in payload:
                concept_ids.extend(ExtractionPipeline._collect_ast_concept_ids(item))
            return concept_ids
        if isinstance(payload, dict):
            for value in payload.values():
                concept_ids.extend(ExtractionPipeline._collect_ast_concept_ids(value))
            return concept_ids
        return concept_ids

    def __init__(self) -> None:
        """リソース読み込みと各 service をまとめる入口。"""
        self.concept_repository = ConceptRepository()
        self.concept_registry_repository = ConceptRegistryRepository()
        self.result_repository = ResultRepository()
        self.template_repository = TemplateRepository()
        self.profile_repository = ProfileRepository()
        self.effective_profile_service = EffectiveProfileService(self.profile_repository)

        self.document_parser_service = DocumentParserService()
        self.document_validation_service = DocumentValidationService()
        self.fragment_service = FragmentService()
        self.fragment_validation_service = FragmentValidationService()
        self.profile_improvement_service = ProfileImprovementService()
        self.queue_policy_service = QueuePolicyService()
        self.queue_planner_service = QueuePlannerService(self.queue_policy_service)
        self.llm_assist_payload_service = LlmAssistPayloadService()
        self.parse_service = ParseService()
        self.resource_bundle_resolver = ResourceBundleResolver()
        self.candidate_graph_service = CandidateGraphService()
        self.template_match_service = TemplateMatchService()
        self.ast_builder_service = AstBuilderService()
        self.confidence_service = ConfidenceService()
        self.concept_registry_resolver = ConceptRegistryResolver()
        self.rule_service = RuleService()
        self.dsl_renderer_service = DslRendererService()
        self.regeneration_service = RegenerationService()
        self.review_service = ReviewService()
        self.trace_service = TraceService()
        self.link_service = LinkService()
        self.link_review_service = LinkReviewService()
        self.rule_relation_resolver = RuleRelationResolver()
        self.spec_knowledge_index_service = SpecKnowledgeIndexService()

    def _load_resources(
        self,
        *,
        resource_bundle: ResolvedResourceBundle,
    ) -> tuple[Any, Any | None, Any, Any, Any, Any]:
        normalization_service = NormalizationService(
            normalization_path=Path(resource_bundle.normalization_dir)
        )
        if hasattr(self.candidate_graph_service, "normalization_service"):
            self.candidate_graph_service.normalization_service = normalization_service
        concepts = self.concept_repository.load(Path(resource_bundle.concepts_path))
        registry_ref = resource_bundle.concept_registry_ref
        registry_path = resource_bundle.materialized_registry_view_path
        loadable_registry_path = (
            registry_ref.path if isinstance(registry_ref, SharedRegistryPathRef) else registry_path
        )
        concept_registry = (
            self.concept_registry_repository.load(Path(loadable_registry_path))
            if loadable_registry_path is not None
            else None
        )
        results = self.result_repository.load(Path(resource_bundle.results_path))
        templates = self.template_repository.load(Path(resource_bundle.templates_path))
        base_profile, effective_profile = self.effective_profile_service.resolve_stack(
            resource_bundle.profile_stack
        )
        return concepts, concept_registry, results, templates, base_profile, effective_profile

    def _resolve_runtime_bundle(
        self,
        *,
        resource_bundle: ResolvedResourceBundle | None,
        base_profile_path: Path | None,
        document_profile_path: Path | None,
        concepts_path: Path | None,
        concept_registry_path: Path | None,
        results_path: Path | None,
        templates_path: Path | None,
        normalization_dir: Path | None = None,
    ) -> ResolvedResourceBundle:
        input_overrides = self.resource_bundle_resolver_input(
            base_profile_path=base_profile_path,
            document_profile_path=document_profile_path,
            concepts_path=concepts_path,
            concept_registry_path=concept_registry_path,
            results_path=results_path,
            templates_path=templates_path,
            normalization_dir=normalization_dir,
        )
        return self.resource_bundle_resolver.resolve(
            input_overrides=input_overrides,
            saved_bundle=resource_bundle,
        )

    @staticmethod
    def resource_bundle_resolver_input(
        *,
        base_profile_path: Path | None,
        document_profile_path: Path | None,
        concepts_path: Path | None,
        concept_registry_path: Path | None,
        results_path: Path | None,
        templates_path: Path | None,
        normalization_dir: Path | None = None,
    ) -> ResourceInputOverrides:
        return ResourceInputOverrides.from_paths(
            base_profile_path=str(base_profile_path) if base_profile_path is not None else None,
            overlay_profile_paths=(
                [str(document_profile_path)] if document_profile_path is not None else None
            ),
            concepts_path=str(concepts_path) if concepts_path is not None else None,
            concept_registry_path=(
                str(concept_registry_path) if concept_registry_path is not None else None
            ),
            results_path=str(results_path) if results_path is not None else None,
            templates_path=str(templates_path) if templates_path is not None else None,
            normalization_dir=str(normalization_dir) if normalization_dir is not None else None,
        )

    def _extract_from_canonical_inputs(
        self,
        document_parse_result: DocumentParseResult,
        raw_fragments: list[RawFragment],
        analysis_fragments: list[AnalysisFragment],
        *,
        source_ref: str,
        concepts: Any,
        concept_registry: Any | None,
        results: Any,
        templates: Any,
        base_profile: Any,
        effective_profile: Any,
    ) -> ExtractionResult:
        """canonical block/fragment input を既存 downstream pipeline へ流す。"""
        document_block_validation_reports = self.document_validation_service.validate(
            document_parse_result
        )
        fragment_validation_reports = self.fragment_validation_service.validate(
            analysis_fragments=analysis_fragments,
            raw_fragments=raw_fragments,
            document_blocks=document_parse_result.blocks,
        )
        profile_improvement_candidates: list[ProfileImprovementCandidate] = []

        rules: list[Rule] = []
        fallback_queue: list[QueueItem] = []
        review_queue: list[QueueItem] = []
        review_items: list[ReviewItem] = []
        parse_traces: list[ParseTrace] = []
        links: list[Link] = []
        link_review_items: list[LinkReviewItem] = []
        rule_contexts: list[RuleBuildContext] = []
        candidate_slots_by_fragment_id: dict[str, list[str]] = {}
        validation_report_by_fragment = {
            report.analysis_fragment_id: report for report in fragment_validation_reports
        }
        block_by_id = {block.block_id: block for block in document_parse_result.blocks}

        for index, fragment in enumerate(analysis_fragments, start=1):
            # 断片ごとに CandidateGraph -> Template -> AST -> Rule の順で処理する。
            fragment_raw_fragments = [
                raw_fragment
                for raw_fragment in raw_fragments
                if raw_fragment.fragment_id in fragment.raw_fragment_ids
            ]
            fragment_validation_report = validation_report_by_fragment.get(
                fragment.fragment_id,
                FragmentValidationReport(
                    analysis_fragment_id=fragment.fragment_id,
                    raw_fragment_ids=fragment.raw_fragment_ids,
                ),
            )
            block_type = (
                block_by_id[fragment.source_block_ids[0]].block_type
                if fragment.source_block_ids and fragment.source_block_ids[0] in block_by_id
                else None
            )
            parsed = self.parse_service.parse(fragment)
            allowed_concept_ids = {concept.concept_id for concept in concepts}
            if concept_registry is not None:
                allowed_concept_ids.update(
                    concept.concept_id for concept in concept_registry.concepts
                )
            candidate_graph = self.candidate_graph_service.build(
                fragment,
                parsed,
                concepts,
                results,
                document_parse_result.blocks,
                allowed_concept_ids=allowed_concept_ids,
            )
            if concept_registry is not None:
                candidate_graph = self.concept_registry_resolver.resolve_candidate_graph(
                    candidate_graph,
                    concept_registry,
                )
            candidate_slots_by_fragment_id[fragment.fragment_id] = list(
                dict.fromkeys(
                    [
                        *[slot.name for slot in candidate_graph.resolved_slots],
                        *[slot.name for slot in candidate_graph.slots],
                    ]
                )
            )
            match_result = self.template_match_service.match(candidate_graph, templates)
            ast, unresolved = self.ast_builder_service.build(
                fragment,
                fragment_raw_fragments,
                match_result,
            )
            if ast is None:
                # まだ Rule に落とせない断片はスキップする。
                fallback_reasons = [
                    *[issue.error_label for issue in fragment_validation_report.blocking_issues],
                    *[issue.error_label for issue in fragment_validation_report.needs_context],
                ]
                fallback_queue.append(
                    QueueItem(
                        queue_id=f"FQ-{len(fallback_queue) + 1:03d}",
                        queue_type="fallback",
                        analysis_fragment_id=fragment.fragment_id,
                        block_type=block_type,
                        source_text=fragment.text,
                        reasons=[
                            *fallback_reasons,
                            *unresolved,
                            *candidate_graph.unresolved,
                            "ast_build_failed",
                        ],
                        status="needs_attention",
                    )
                )
                continue

            combined_unresolved = list(
                dict.fromkeys(
                    [
                        *unresolved,
                        *candidate_graph.unresolved,
                    ]
                )
            )
            if concept_registry is not None:
                registry_status_by_id = {
                    concept.concept_id: concept.status for concept in concept_registry.concepts
                }
                deprecated_concepts = [
                    concept_id
                    for concept_id in self._collect_ast_concept_ids(ast.model_dump(mode="json"))
                    if registry_status_by_id.get(concept_id) == "deprecated"
                ]
                if deprecated_concepts:
                    combined_unresolved.extend(
                        [
                            f"deprecated_concept_in_ast:{concept_id}"
                            for concept_id in sorted(set(deprecated_concepts))
                        ]
                    )
                    combined_unresolved = list(dict.fromkeys(combined_unresolved))
            if match_result.template_id in self.EXPERIMENTAL_TEMPLATE_IDS:
                combined_unresolved.append("experimental_table_template")
                combined_unresolved = list(dict.fromkeys(combined_unresolved))
            confidence, breakdown = self.confidence_service.evaluate(
                candidate_graph=candidate_graph,
                has_template=match_result.matched,
                unresolved=combined_unresolved,
            )
            if match_result.template_id in self.EXPERIMENTAL_TEMPLATE_IDS:
                confidence = min(confidence, 0.7)
            rule = self.rule_service.create(
                rule_id=f"R-{index:03d}",
                source_ref=source_ref,
                source_text=fragment.text,
                fragment_id=fragment.fragment_id,
                ast=ast,
                confidence=confidence,
                unresolved=combined_unresolved,
            )
            rule.dsl = self.dsl_renderer_service.render(rule.ast)
            rule.generated_text = self.regeneration_service.regenerate(rule.ast)
            rule_links = self.link_service.build(
                rule,
                fragment,
                fragment_raw_fragments,
                candidate_graph,
            )
            rule.stage1_link_ids = [link.link_id for link in rule_links]
            rule.source_refs = list(
                dict.fromkeys(
                    [
                        *rule.source_refs,
                        *[
                            raw_fragment.fragment_id
                            for raw_fragment in fragment_raw_fragments
                        ],
                        *[
                            raw_fragment.source_block_id
                            for raw_fragment in fragment_raw_fragments
                            if raw_fragment.source_block_id is not None
                        ],
                    ]
                )
            )

            rules.append(rule)
            rule_contexts.append(
                RuleBuildContext(
                    rule=rule,
                    fragment=fragment,
                    raw_fragments=fragment_raw_fragments,
                    fragment_validation_report=fragment_validation_report,
                    block_type=block_type,
                    candidate_graph=candidate_graph,
                    match_result=match_result,
                    confidence_breakdown=breakdown,
                    stage1_links=rule_links,
                )
            )

        stage1_links_by_rule_id = {
            context.rule.rule_id: context.stage1_links for context in rule_contexts
        }
        relation_links = self.rule_relation_resolver.resolve(
            rules,
            {context.rule.rule_id: context.fragment for context in rule_contexts},
            stage1_links_by_rule_id,
        )
        links = [
            *[link for context in rule_contexts for link in context.stage1_links],
            *relation_links,
        ]
        spec_knowledge_nodes, spec_knowledge_summary, spec_knowledge_links = (
            self.spec_knowledge_index_service.build(
                analysis_fragments=analysis_fragments,
                raw_fragments=raw_fragments,
                fragment_validation_reports=fragment_validation_reports,
                rules=rules,
                links=links,
                fallback_queue=fallback_queue,
                review_queue=review_queue,
                concepts=[
                    *concepts,
                    *(concept_registry.concepts if concept_registry is not None else []),
                ],
            )
        )
        links.extend(spec_knowledge_links)

        links_by_rule_id = {
            rule.rule_id: [link for link in links if link.from_id == rule.rule_id]
            for rule in rules
        }
        link_review_items = self.link_review_service.create_items(links)
        link_review_items_by_rule_id = {
            rule.rule_id: [
                item for item in link_review_items if item.from_id == rule.rule_id
            ]
            for rule in rules
        }

        for context in rule_contexts:
            related_link_reviews = link_review_items_by_rule_id.get(context.rule.rule_id, [])
            rule_link_summary = [
                self.link_service.summarize(link)
                for link in links_by_rule_id.get(context.rule.rule_id, [])
            ]
            trace = self.trace_service.create(
                context.rule.rule_id,
                context.fragment,
                context.raw_fragments,
                context.fragment_validation_report,
                context.candidate_graph,
                context.match_result,
                context.confidence_breakdown,
                rule_link_summary,
                [item.summary for item in related_link_reviews],
                links_by_rule_id.get(context.rule.rule_id, []),
            )
            review_item = self.review_service.create(
                context.rule,
                context.fragment,
                context.block_type,
                context.raw_fragments,
                context.fragment_validation_report,
                trace,
                context.match_result,
                related_link_reviews,
            )
            review_items.append(review_item)
            parse_traces.append(trace)
            review_reasons = [
                *[
                    issue.error_label
                    for issue in context.fragment_validation_report.warning_issues
                ],
                *context.rule.unresolved,
                *(
                    ["experimental_template_requires_review"]
                    if context.match_result.template_id in self.EXPERIMENTAL_TEMPLATE_IDS
                    else []
                ),
                *[
                    summary
                    for summary in rule_link_summary
                    if "candidate " in summary or "needs_review " in summary
                ],
            ]
            if review_reasons or context.rule.confidence < 0.95:
                review_queue.append(
                    QueueItem(
                        queue_id=f"RQ-{len(review_queue) + 1:03d}",
                        queue_type="review",
                        analysis_fragment_id=context.fragment.fragment_id,
                        block_type=context.block_type,
                        source_text=context.fragment.text,
                        reasons=review_reasons or ["low_confidence_review"],
                        review_id=review_item.review_id,
                        status="ready",
                    )
                )

        queued_fragment_ids = {item.analysis_fragment_id for item in review_queue}
        fragment_by_id = {fragment.fragment_id: fragment for fragment in analysis_fragments}
        for node in spec_knowledge_nodes:
            if not node.needs_review or node.fragment_id in queued_fragment_ids:
                continue
            matched_fragment: AnalysisFragment | None = fragment_by_id.get(node.fragment_id)
            review_queue.append(
                QueueItem(
                    queue_id=f"RQ-{len(review_queue) + 1:03d}",
                    queue_type="review",
                    analysis_fragment_id=node.fragment_id,
                    block_type=(
                        block_by_id[matched_fragment.source_block_ids[0]].block_type
                        if matched_fragment is not None
                        and matched_fragment.source_block_ids
                        and matched_fragment.source_block_ids[0] in block_by_id
                        else None
                    ),
                    source_text=node.source_text,
                    reasons=node.review_reasons or ["spec_knowledge_requires_review"],
                    status="ready",
                )
            )

        profile_improvement_candidates = self.profile_improvement_service.collect(
            fragment_validation_reports,
            review_items=review_items,
        )
        queue_handling_plans = self.queue_planner_service.create_plans(
            fallback_queue=fallback_queue,
            review_queue=review_queue,
        )
        llm_assist_payloads = self.llm_assist_payload_service.build_payloads(
            plans=queue_handling_plans,
            analysis_fragments=analysis_fragments,
            candidate_slots_by_fragment_id=candidate_slots_by_fragment_id,
        )

        # 返却値は後段の UI や review 導線でそのまま使う。
        return ExtractionResult(
            document_parse_result=document_parse_result,
            document_blocks=document_parse_result.blocks,
            document_block_validation_reports=document_block_validation_reports,
            raw_fragments=raw_fragments,
            analysis_fragments=analysis_fragments,
            fragment_validation_reports=fragment_validation_reports,
            profile_improvement_candidates=profile_improvement_candidates,
            fallback_queue=fallback_queue,
            review_queue=review_queue,
            queue_handling_plans=queue_handling_plans,
            llm_assist_payloads=llm_assist_payloads,
            rules=rules,
            review_items=review_items,
            parse_traces=parse_traces,
            links=links,
            link_review_items=link_review_items,
            spec_knowledge_nodes=spec_knowledge_nodes,
            spec_knowledge_summary=spec_knowledge_summary,
        )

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
        """source_text を Fragment / Rule / ReviewItem まで一気通しで変換する。"""
        runtime_bundle = self._resolve_runtime_bundle(
            resource_bundle=resource_bundle,
            base_profile_path=base_profile_path,
            document_profile_path=document_profile_path,
            concepts_path=concepts_path,
            concept_registry_path=concept_registry_path,
            results_path=results_path,
            templates_path=templates_path,
            normalization_dir=normalization_dir,
        )
        concepts, concept_registry, results, templates, base_profile, effective_profile = (
            self._load_resources(resource_bundle=runtime_bundle)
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
        return self._extract_from_canonical_inputs(
            document_parse_result,
            raw_fragments,
            analysis_fragments,
            source_ref=source_ref,
            concepts=concepts,
            concept_registry=concept_registry,
            results=results,
            templates=templates,
            base_profile=base_profile,
            effective_profile=effective_profile,
        )

    def extract_from_document_parse_result(
        self,
        document_parse_result: DocumentParseResult,
        base_profile_path: Path | None = None,
        document_profile_path: Path | None = None,
        concepts_path: Path | None = None,
        concept_registry_path: Path | None = None,
        results_path: Path | None = None,
        templates_path: Path | None = None,
        normalization_dir: Path | None = None,
        resource_bundle: ResolvedResourceBundle | None = None,
    ) -> ExtractionResult:
        """canonical blocks だけを持つ呼び出し元向けの再生成ルート。

        `DocumentParseResult` は持っているが fragment artifact は持っていない場合に使う。
        `FragmentService` を再実行して raw / analysis fragment を作り直すため、
        phase 境界の厳密比較よりも block 互換性確認向けの入口である。
        """
        runtime_bundle = self._resolve_runtime_bundle(
            resource_bundle=resource_bundle,
            base_profile_path=base_profile_path,
            document_profile_path=document_profile_path,
            concepts_path=concepts_path,
            concept_registry_path=concept_registry_path,
            results_path=results_path,
            templates_path=templates_path,
            normalization_dir=normalization_dir,
        )
        concepts, concept_registry, results, templates, base_profile, effective_profile = (
            self._load_resources(resource_bundle=runtime_bundle)
        )
        raw_fragments, analysis_fragments = self.fragment_service.create_fragments(
            parse_result=document_parse_result,
            base_profile=base_profile,
            document_profile=effective_profile,
        )
        return self._extract_from_canonical_inputs(
            document_parse_result,
            raw_fragments,
            analysis_fragments,
            source_ref=document_parse_result.source_ref,
            concepts=concepts,
            concept_registry=concept_registry,
            results=results,
            templates=templates,
            base_profile=base_profile,
            effective_profile=effective_profile,
        )

    def extract_from_canonical_inputs(
        self,
        document_parse_result: DocumentParseResult,
        raw_fragments: list[RawFragment],
        analysis_fragments: list[AnalysisFragment],
        base_profile_path: Path | None = None,
        document_profile_path: Path | None = None,
        concepts_path: Path | None = None,
        concept_registry_path: Path | None = None,
        results_path: Path | None = None,
        templates_path: Path | None = None,
        normalization_dir: Path | None = None,
        resource_bundle: ResolvedResourceBundle | None = None,
    ) -> ExtractionResult:
        """canonical block/fragment artifacts をそのまま使う入口。

        呼び出し元が `DocumentParseResult` と対応する `RawFragment` /
        `AnalysisFragment` をすでに持っている場合に使う。
        fragment は再生成せず、そのまま downstream へ渡す。
        """
        runtime_bundle = self._resolve_runtime_bundle(
            resource_bundle=resource_bundle,
            base_profile_path=base_profile_path,
            document_profile_path=document_profile_path,
            concepts_path=concepts_path,
            concept_registry_path=concept_registry_path,
            results_path=results_path,
            templates_path=templates_path,
            normalization_dir=normalization_dir,
        )
        concepts, concept_registry, results, templates, base_profile, effective_profile = (
            self._load_resources(resource_bundle=runtime_bundle)
        )
        return self._extract_from_canonical_inputs(
            document_parse_result,
            raw_fragments,
            analysis_fragments,
            source_ref=document_parse_result.source_ref,
            concepts=concepts,
            concept_registry=concept_registry,
            results=results,
            templates=templates,
            base_profile=base_profile,
            effective_profile=effective_profile,
        )

    def extract_from_adapted_document(
        self,
        adapted_document: AdaptedDocument,
        base_profile_path: Path | None = None,
        document_profile_path: Path | None = None,
        concepts_path: Path | None = None,
        concept_registry_path: Path | None = None,
        results_path: Path | None = None,
        templates_path: Path | None = None,
        normalization_dir: Path | None = None,
        resource_bundle: ResolvedResourceBundle | None = None,
    ) -> ExtractionResult:
        """external adapter 利用者向けの推奨入口。

        `ExternalDocumentAdapter` が生成した block/fragment/diagnostic を保ったまま
        後段処理へ渡す。adapter artifact と抽出入力を一致させたい場合はこちらを使う。
        """
        return self.extract_from_canonical_inputs(
            adapted_document.document_parse_result,
            adapted_document.raw_fragments,
            adapted_document.analysis_fragments,
            base_profile_path=base_profile_path,
            document_profile_path=document_profile_path,
            concepts_path=concepts_path,
            concept_registry_path=concept_registry_path,
            results_path=results_path,
            templates_path=templates_path,
            normalization_dir=normalization_dir,
            resource_bundle=resource_bundle,
        )
