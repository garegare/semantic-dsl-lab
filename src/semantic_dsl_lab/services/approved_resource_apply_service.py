import json
from pathlib import Path
from typing import cast

from semantic_dsl_lab.models.bootstrap import (
    ApplyResult,
    ConceptCandidate,
    ProfileRuleCandidate,
    ResultCandidate,
    TemplateCandidate,
)
from semantic_dsl_lab.models.concept import Concept, ConceptType
from semantic_dsl_lab.models.profile import BaseLayeredProfile, FragmentRule, TargetLayer
from semantic_dsl_lab.models.result_type import ResultType
from semantic_dsl_lab.models.template import (
    TemplateConstraint,
    TemplateDefinition,
    TemplatePattern,
)
from semantic_dsl_lab.repositories.concept_repository import ConceptRepository
from semantic_dsl_lab.repositories.profile_repository import ProfileRepository
from semantic_dsl_lab.repositories.result_repository import ResultRepository
from semantic_dsl_lab.repositories.template_repository import TemplateRepository
from semantic_dsl_lab.services.bootstrap_draft_compiler import BootstrapDraftCompiler
from semantic_dsl_lab.services.profile_merge_service import ProfileMergeService


class ApprovedResourceApplyService:
    """approved candidate だけを approved resource へ反映する。"""

    def __init__(self) -> None:
        self.concept_repository = ConceptRepository()
        self.result_repository = ResultRepository()
        self.template_repository = TemplateRepository()
        self.profile_repository = ProfileRepository()
        self.bootstrap_draft_compiler = BootstrapDraftCompiler()
        self.profile_merge_service = ProfileMergeService()

    @staticmethod
    def _dedupe(values: list[str]) -> list[str]:
        return list(dict.fromkeys(value for value in values if value))

    @staticmethod
    def _write_json(path: Path, payload: object) -> None:
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def _load_candidates(
        self,
        bootstrap_dir: Path,
    ) -> tuple[
        list[ConceptCandidate],
        list[ResultCandidate],
        list[TemplateCandidate],
        list[ProfileRuleCandidate],
    ]:
        return self.bootstrap_draft_compiler._load_candidates(bootstrap_dir)

    def _apply_concepts(
        self,
        concepts: list[Concept],
        candidates: list[ConceptCandidate],
        result: ApplyResult,
    ) -> list[Concept]:
        merged = [concept.model_copy(deep=True) for concept in concepts]
        existing_by_id = {concept.concept_id: concept for concept in merged}
        for candidate in candidates:
            if candidate.status != "approved":
                result.skipped.append(f"concept:{candidate.candidate_id}:status={candidate.status}")
                continue
            if candidate.suggested_concept_id in existing_by_id:
                result.conflicts.append(
                    f"concept:{candidate.candidate_id}:existing_id={candidate.suggested_concept_id}"
                )
                continue
            merged.append(
                Concept(
                    concept_id=candidate.suggested_concept_id,
                    type=cast(ConceptType, candidate.suggested_type),
                    canonical_name=candidate.surface,
                    aliases=self._dedupe([candidate.surface, *candidate.aliases]),
                    description="approved bootstrap candidate",
                    parent_concept_id=None,
                    status="approved",
                    source_refs=self._dedupe(
                        [
                            *candidate.source_fragment_ids,
                            *candidate.source_block_ids,
                            *candidate.evidence,
                        ]
                    ),
                )
            )
            result.applied_concepts.append(candidate.suggested_concept_id)
            if candidate.warnings:
                result.warnings.append(
                    f"concept:{candidate.candidate_id}:warning_count={len(candidate.warnings)}"
                )
        return merged

    def _apply_results(
        self,
        results: list[ResultType],
        candidates: list[ResultCandidate],
        apply_result: ApplyResult,
    ) -> list[ResultType]:
        merged = [result.model_copy(deep=True) for result in results]
        existing_by_id = {result.result_id: result for result in merged}
        for candidate in candidates:
            if candidate.status != "approved":
                apply_result.skipped.append(
                    f"result:{candidate.candidate_id}:status={candidate.status}"
                )
                continue
            if candidate.suggested_result_id in existing_by_id:
                apply_result.conflicts.append(
                    f"result:{candidate.candidate_id}:existing_id={candidate.suggested_result_id}"
                )
                continue
            merged.append(
                ResultType(
                    result_id=candidate.suggested_result_id,
                    canonical_name=candidate.surface,
                    aliases=self._dedupe([candidate.surface, *candidate.aliases]),
                    status="approved",
                )
            )
            apply_result.applied_results.append(candidate.suggested_result_id)
        return merged

    def _template_constraints(self, candidate: TemplateCandidate) -> list[TemplateConstraint]:
        return self.bootstrap_draft_compiler._template_constraints(candidate)

    def _required_bindings(self, candidate: TemplateCandidate) -> list[str]:
        return self.bootstrap_draft_compiler._compiled_required_bindings(candidate)

    def _apply_templates(
        self,
        templates: list[TemplateDefinition],
        candidates: list[TemplateCandidate],
        result: ApplyResult,
    ) -> list[TemplateDefinition]:
        merged = [template.model_copy(deep=True) for template in templates]
        existing_by_id = {template.template_id: template for template in merged}
        for candidate in candidates:
            if candidate.status != "approved":
                result.skipped.append(
                    f"template:{candidate.candidate_id}:status={candidate.status}"
                )
                continue
            if candidate.suggested_template_id in existing_by_id:
                result.conflicts.append(
                    "template:"
                    f"{candidate.candidate_id}:existing_id={candidate.suggested_template_id}"
                )
                continue
            merged.append(
                TemplateDefinition(
                    template_id=candidate.suggested_template_id,
                    name=f"Approved bootstrap template: {candidate.pattern_text}",
                    patterns=[TemplatePattern(examples=[candidate.pattern_text])],
                    output_op=candidate.suggested_output_op,
                    constraints=self._template_constraints(candidate),
                    required_bindings=self._required_bindings(candidate),
                )
            )
            result.applied_templates.append(candidate.suggested_template_id)
        return merged

    def _apply_document_profile(
        self,
        profile: BaseLayeredProfile,
        candidates: list[ProfileRuleCandidate],
        profile_draft: BaseLayeredProfile | None,
        result: ApplyResult,
    ) -> BaseLayeredProfile:
        merged = profile.model_copy(deep=True)
        if profile_draft is not None:
            if profile_draft.status != "approved":
                result.skipped.append(
                    f"profile_draft:{profile_draft.profile_id}:status={profile_draft.status}"
                )
            else:
                merged.ai_candidate_review = self.profile_merge_service.merge_profile_settings(
                    merged.ai_candidate_review,
                    profile_draft.ai_candidate_review,
                )
                if profile_draft.target_document:
                    merged.target_document = profile_draft.target_document
                result.applied_profile_term_settings.append(
                    f"{profile_draft.profile_id}:term_settings"
                )
        existing_rule_ids = {rule.rule_id for rule in merged.rules}
        existing_patterns = {(rule.pattern, rule.effect) for rule in merged.rules}
        for candidate in candidates:
            if candidate.status != "approved":
                result.skipped.append(
                    f"profile_rule:{candidate.candidate_id}:status={candidate.status}"
                )
                continue
            if candidate.candidate_id in existing_rule_ids:
                result.conflicts.append(
                    f"profile_rule:{candidate.candidate_id}:existing_id={candidate.candidate_id}"
                )
                continue
            if (candidate.pattern, candidate.effect) in existing_patterns:
                result.warnings.append(
                    "profile_rule:"
                    f"{candidate.candidate_id}:duplicate_pattern={candidate.pattern}"
                )
                continue
            merged.rules.append(
                FragmentRule(
                    rule_id=candidate.candidate_id,
                    action="add",
                    pattern=candidate.pattern,
                    effect=candidate.effect,
                    target_layer=cast(TargetLayer, candidate.target_layer),
                    priority=max(150, candidate.review_priority),
                    confidence=max(0.5, candidate.confidence),
                )
            )
            result.applied_profile_rules.append(candidate.candidate_id)
        return merged

    def apply(
        self,
        *,
        bootstrap_dir: Path,
        concepts_path: Path,
        results_path: Path,
        templates_path: Path,
        document_profile_path: Path,
        write: bool = False,
    ) -> ApplyResult:
        apply_result = ApplyResult(dry_run=not write)
        concepts = self.concept_repository.load(concepts_path)
        results = self.result_repository.load(results_path)
        templates = self.template_repository.load(templates_path)
        document_profile = self.profile_repository.load_document(document_profile_path)
        (
            concept_candidates,
            result_candidates,
            template_candidates,
            profile_rule_candidates,
        ) = self._load_candidates(bootstrap_dir)
        profile_draft = self.bootstrap_draft_compiler._load_profile_draft(bootstrap_dir)

        merged_concepts = self._apply_concepts(concepts, concept_candidates, apply_result)
        merged_results = self._apply_results(results, result_candidates, apply_result)
        merged_templates = self._apply_templates(templates, template_candidates, apply_result)
        merged_profile = self._apply_document_profile(
            document_profile,
            profile_rule_candidates,
            profile_draft,
            apply_result,
        )

        if not write:
            return apply_result

        self._write_json(
            concepts_path,
            [item.model_dump(mode="json") for item in merged_concepts],
        )
        self._write_json(
            results_path,
            [item.model_dump(mode="json") for item in merged_results],
        )
        self._write_json(
            templates_path,
            [item.model_dump(mode="json") for item in merged_templates],
        )
        self._write_json(
            document_profile_path,
            merged_profile.model_dump(mode="json"),
        )
        return apply_result
