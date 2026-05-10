import json
from pathlib import Path
from typing import cast

from semantic_dsl_lab.config import RESOURCES_DIR
from semantic_dsl_lab.models.bootstrap import (
    CompiledDraftResources,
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
from semantic_dsl_lab.services.profile_merge_service import ProfileMergeService


class BootstrapDraftCompiler:
    """bootstrap draft candidate を temporary resource へ変換する。"""

    DEFAULT_INCLUDE_STATUSES = ("approved",)
    CANDIDATE_FILES = {
        "concepts": "concept_candidates.json",
        "results": "result_candidates.json",
        "templates": "template_candidates.json",
        "profile_rules": "profile_rule_candidates.json",
    }
    PROFILE_DRAFT_FILE = "document_profile.draft.json"

    def __init__(self) -> None:
        self.concept_repository = ConceptRepository()
        self.result_repository = ResultRepository()
        self.template_repository = TemplateRepository()
        self.profile_repository = ProfileRepository()
        self.profile_merge_service = ProfileMergeService()

    @staticmethod
    def _should_include(status: str, include_statuses: set[str]) -> bool:
        return status in include_statuses

    @staticmethod
    def _dedupe_preserve(values: list[str]) -> list[str]:
        return list(dict.fromkeys(value for value in values if value))

    def _load_candidates(
        self,
        bootstrap_dir: Path,
    ) -> tuple[
        list[ConceptCandidate],
        list[ResultCandidate],
        list[TemplateCandidate],
        list[ProfileRuleCandidate],
    ]:
        concept_candidates = [
            ConceptCandidate.model_validate(item)
            for item in json.loads(
                (bootstrap_dir / self.CANDIDATE_FILES["concepts"]).read_text(encoding="utf-8")
            )
        ]
        result_candidates = [
            ResultCandidate.model_validate(item)
            for item in json.loads(
                (bootstrap_dir / self.CANDIDATE_FILES["results"]).read_text(encoding="utf-8")
            )
        ]
        template_candidates = [
            TemplateCandidate.model_validate(item)
            for item in json.loads(
                (bootstrap_dir / self.CANDIDATE_FILES["templates"]).read_text(encoding="utf-8")
            )
        ]
        profile_rule_candidates = [
            ProfileRuleCandidate.model_validate(item)
            for item in json.loads(
                (bootstrap_dir / self.CANDIDATE_FILES["profile_rules"]).read_text(encoding="utf-8")
            )
        ]
        return (
            concept_candidates,
            result_candidates,
            template_candidates,
            profile_rule_candidates,
        )

    def _compile_concepts(
        self,
        approved_concepts: list[Concept],
        concept_candidates: list[ConceptCandidate],
        include_statuses: set[str],
    ) -> tuple[list[Concept], list[str]]:
        merged = [concept.model_copy(deep=True) for concept in approved_concepts]
        existing_by_id = {concept.concept_id: concept for concept in merged}
        notes: list[str] = []

        for candidate in concept_candidates:
            if not self._should_include(candidate.status, include_statuses):
                continue
            if candidate.suggested_concept_id in existing_by_id:
                notes.append(f"skip concept overwrite: {candidate.suggested_concept_id}")
                continue
            concept = Concept(
                concept_id=candidate.suggested_concept_id,
                type=cast(ConceptType, candidate.suggested_type),
                canonical_name=candidate.surface,
                aliases=self._dedupe_preserve([candidate.surface, *candidate.aliases]),
                description="",
                parent_concept_id=None,
                status="draft",
                source_refs=self._dedupe_preserve(
                    [
                        *candidate.source_fragment_ids,
                        *candidate.source_block_ids,
                        *candidate.evidence,
                    ]
                ),
            )
            merged.append(concept)
            existing_by_id[concept.concept_id] = concept
        return merged, notes

    def _compile_results(
        self,
        approved_results: list[ResultType],
        result_candidates: list[ResultCandidate],
        include_statuses: set[str],
    ) -> tuple[list[ResultType], list[str]]:
        merged = [result.model_copy(deep=True) for result in approved_results]
        existing_by_id = {result.result_id: result for result in merged}
        notes: list[str] = []

        for candidate in result_candidates:
            if not self._should_include(candidate.status, include_statuses):
                continue
            if candidate.suggested_result_id in existing_by_id:
                notes.append(f"skip result overwrite: {candidate.suggested_result_id}")
                continue
            result = ResultType(
                result_id=candidate.suggested_result_id,
                canonical_name=candidate.surface,
                aliases=self._dedupe_preserve([candidate.surface, *candidate.aliases]),
                status="draft",
            )
            merged.append(result)
            existing_by_id[result.result_id] = result
        return merged, notes

    def _template_constraints(self, candidate: TemplateCandidate) -> list[TemplateConstraint]:
        pattern_map = {
            "〜しないでください": r".+しないでください",
            "^Do not .+": r"(?i)^do not .+",
            "〜してください": r".+してください",
            "^You must .+": r"(?i)^(you )?must .+",
            "〜する必要があります": r".+する必要があります",
            "〜した場合は〜してください": r".+(場合|とき|時|際).+してください",
            "〜した場合は〜しないでください": r".+(場合|とき|時|際).+しないでください",
            "if ..., then ...": r"(?is)^if .+",
            "^You should .+": r"(?i)^(you )?should .+",
            "〜することをおすすめします": r".+(おすすめします|推奨します)",
        }
        regex = pattern_map.get(candidate.pattern_text, candidate.pattern_text)
        constraints = [TemplateConstraint(key="text_regex", value=regex)]
        if "しないでください" in candidate.pattern_text:
            constraints.append(TemplateConstraint(key="slot_equals", value="rule_op=MUST_NOT"))
        return constraints

    def _compile_templates(
        self,
        approved_templates: list[TemplateDefinition],
        template_candidates: list[TemplateCandidate],
        include_statuses: set[str],
    ) -> tuple[list[TemplateDefinition], list[str]]:
        merged = [template.model_copy(deep=True) for template in approved_templates]
        existing_by_id = {template.template_id: template for template in merged}
        notes: list[str] = []

        for candidate in template_candidates:
            if not self._should_include(candidate.status, include_statuses):
                continue
            if candidate.suggested_template_id in existing_by_id:
                notes.append(f"skip template overwrite: {candidate.suggested_template_id}")
                continue
            template = TemplateDefinition(
                template_id=candidate.suggested_template_id,
                name=f"Draft template: {candidate.pattern_text}",
                patterns=[TemplatePattern(examples=[candidate.pattern_text])],
                output_op=candidate.suggested_output_op,
                constraints=self._template_constraints(candidate),
                required_bindings=self._compiled_required_bindings(candidate),
            )
            merged.append(template)
            existing_by_id[template.template_id] = template
        return merged, notes

    def _compiled_required_bindings(self, candidate: TemplateCandidate) -> list[str]:
        bindings = list(candidate.required_slots)
        if "しないでください" in candidate.pattern_text and "rule_op" not in bindings:
            bindings.append("rule_op")
        return bindings

    def _compile_document_profile(
        self,
        approved_document_profile: BaseLayeredProfile,
        profile_rule_candidates: list[ProfileRuleCandidate],
        profile_draft: BaseLayeredProfile | None,
        include_statuses: set[str],
    ) -> tuple[BaseLayeredProfile, list[str]]:
        merged_profile = approved_document_profile.model_copy(deep=True)
        existing_rule_ids = {rule.rule_id for rule in merged_profile.rules}
        existing_patterns = {(rule.pattern, rule.effect) for rule in merged_profile.rules}
        notes: list[str] = []

        if profile_draft is not None:
            merged_profile.ai_candidate_review = self.profile_merge_service.merge_profile_settings(
                merged_profile.ai_candidate_review,
                profile_draft.ai_candidate_review,
            )
            if profile_draft.target_document:
                merged_profile.target_document = profile_draft.target_document
            notes.append(f"merged profile term draft: {profile_draft.profile_id}")

        for candidate in profile_rule_candidates:
            if not self._should_include(candidate.status, include_statuses):
                continue
            if candidate.candidate_id in existing_rule_ids:
                notes.append(f"skip profile rule overwrite: {candidate.candidate_id}")
                continue
            if (candidate.pattern, candidate.effect) in existing_patterns:
                notes.append(
                    "skip profile rule duplicate: "
                    f"{candidate.pattern} -> {candidate.effect}"
                )
                continue
            merged_profile.rules.append(
                FragmentRule(
                    rule_id=candidate.candidate_id,
                    action="add",
                    pattern=candidate.pattern,
                    effect=candidate.effect,
                    target_layer=cast(TargetLayer, candidate.target_layer),
                    priority=200,
                    confidence=min(candidate.confidence, 0.5),
                )
            )
            existing_rule_ids.add(candidate.candidate_id)
            existing_patterns.add((candidate.pattern, candidate.effect))

        merged_profile.status = "draft"
        return merged_profile, notes

    def _load_profile_draft(self, bootstrap_dir: Path) -> BaseLayeredProfile | None:
        draft_path = bootstrap_dir / self.PROFILE_DRAFT_FILE
        if not draft_path.exists():
            return None
        return self.profile_repository.load_resolvable(draft_path)

    def compile(
        self,
        bootstrap_dir: Path,
        output_dir: Path,
        *,
        concepts_path: Path | None = None,
        results_path: Path | None = None,
        templates_path: Path | None = None,
        document_profile_path: Path | None = None,
        include_candidate_statuses: list[str] | None = None,
    ) -> CompiledDraftResources:
        """bootstrap 候補 JSON と approved resource を merge して temporary resource を作る。"""
        include_statuses = set(include_candidate_statuses or self.DEFAULT_INCLUDE_STATUSES)
        approved_concepts = self.concept_repository.load(
            concepts_path or RESOURCES_DIR / "concepts" / "default_concepts.json"
        )
        approved_results = self.result_repository.load(
            results_path or RESOURCES_DIR / "results" / "default_results.json"
        )
        approved_templates = self.template_repository.load(
            templates_path or RESOURCES_DIR / "templates" / "default_templates.json"
        )
        approved_document_profile = self.profile_repository.load_document(
            document_profile_path
            or RESOURCES_DIR / "profiles" / "domains" / "default_domain_profile.json"
        )
        (
            concept_candidates,
            result_candidates,
            template_candidates,
            profile_rule_candidates,
        ) = self._load_candidates(bootstrap_dir)
        profile_draft = self._load_profile_draft(bootstrap_dir)

        merged_concepts, concept_notes = self._compile_concepts(
            approved_concepts,
            concept_candidates,
            include_statuses,
        )
        merged_results, result_notes = self._compile_results(
            approved_results,
            result_candidates,
            include_statuses,
        )
        merged_templates, template_notes = self._compile_templates(
            approved_templates,
            template_candidates,
            include_statuses,
        )
        merged_document_profile, profile_notes = self._compile_document_profile(
            approved_document_profile,
            profile_rule_candidates,
            profile_draft,
            include_statuses,
        )

        output_dir.mkdir(parents=True, exist_ok=True)
        concepts_output = output_dir / "concepts.merged.json"
        results_output = output_dir / "results.merged.json"
        templates_output = output_dir / "templates.merged.json"
        document_profile_output = output_dir / "document_profile.merged.json"
        concepts_output.write_text(
            json.dumps(
                [item.model_dump(mode="json") for item in merged_concepts],
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        results_output.write_text(
            json.dumps(
                [item.model_dump(mode="json") for item in merged_results],
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        templates_output.write_text(
            json.dumps(
                [item.model_dump(mode="json") for item in merged_templates],
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        document_profile_output.write_text(
            json.dumps(
                merged_document_profile.model_dump(mode="json"),
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        return CompiledDraftResources(
            concepts_path=str(concepts_output),
            results_path=str(results_output),
            templates_path=str(templates_output),
            document_profile_path=str(document_profile_output),
            notes=[*concept_notes, *result_notes, *template_notes, *profile_notes],
        )
