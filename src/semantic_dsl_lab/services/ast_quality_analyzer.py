from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import cast

from semantic_dsl_lab.models.ast import AstModifier, AstNode
from semantic_dsl_lab.models.ast_quality import (
    AstCoverageMatrix,
    AstCoverageMatrixRow,
    AstCoverageSummary,
    AstQualityFinding,
    AstQualityReport,
    AstReviewSummary,
    FindingType,
    UnparsedFragmentReport,
)
from semantic_dsl_lab.models.concept_registry import ConceptRegistry
from semantic_dsl_lab.models.engine_policy import AstQualityPolicy, SpecKnowledgePolicy
from semantic_dsl_lab.models.fragment import AnalysisFragment
from semantic_dsl_lab.models.profile import EffectiveProfile
from semantic_dsl_lab.models.review import QueueItem
from semantic_dsl_lab.models.rule import Rule
from semantic_dsl_lab.models.spec_knowledge import SpecKnowledgeNode
from semantic_dsl_lab.repositories.engine_policy_repository import EnginePolicyRepository


@dataclass
class NormalizedRule:
    rule_id: str
    ast_id: str | None
    fragment_id: str | None
    actor: str | None
    action: str | None
    target: str | None
    obligation: str
    operation_kind: str
    conditions: list[str] = field(default_factory=list)
    exceptions: list[str] = field(default_factory=list)
    results: list[str] = field(default_factory=list)
    modifiers: dict[str, list[str]] = field(default_factory=dict)


class AstQualityAnalyzer:
    """AST / fragment / registry から品質診断用 report を作る。"""

    CRUD_OPERATION_KEYWORDS = {
        "create": ("CREATE", "ADD", "REGISTER", "ISSUE"),
        "update": ("UPDATE", "SET", "CLEAR", "MODIFY"),
        "delete": ("DELETE", "REMOVE", "REVOKE"),
        "rotate": ("ROTATE", "REFRESH", "EXPIRE"),
    }
    SENSITIVE_KEYWORDS = ("CREDENTIAL", "TOKEN", "SECRET", "PASSWORD", "KEY")
    SECURITY_CHECKS: tuple[tuple[FindingType, tuple[str, ...]], ...] = (
        ("missing_permission_rule", ("PERMISSION", "ACCESS", "AUTHORIZE", "ROLE")),
        ("missing_audit_rule", ("AUDIT", "LOG", "TRACE")),
    )
    MODIFIER_SENSITIVE_ACTIONS = ("USE", "STORE", "SEND", "SHARE", "ACCESS")

    def __init__(
        self,
        *,
        spec_knowledge_policy: SpecKnowledgePolicy | None = None,
        ast_quality_policy: AstQualityPolicy | None = None,
        engine_policy_repository: EnginePolicyRepository | None = None,
    ) -> None:
        repository = engine_policy_repository or EnginePolicyRepository()
        self.spec_knowledge_policy = (
            spec_knowledge_policy
            if spec_knowledge_policy is not None
            else repository.load_spec_knowledge_policy()
        )
        self.ast_quality_policy = (
            ast_quality_policy
            if ast_quality_policy is not None
            else repository.load_ast_quality_policy()
        )

    def analyze(
        self,
        *,
        rules: list[Rule],
        analysis_fragments: list[AnalysisFragment],
        spec_knowledge_nodes: list[SpecKnowledgeNode] | None = None,
        fallback_queue: list[QueueItem] | None = None,
        review_queue: list[QueueItem] | None = None,
        concept_registry: ConceptRegistry | None = None,
        effective_profile: EffectiveProfile | None = None,
    ) -> AstQualityReport:
        fallback_queue = fallback_queue or []
        review_queue = review_queue or []
        spec_knowledge_nodes = spec_knowledge_nodes or []
        normalized_rules = [self._normalize_rule(rule) for rule in rules]
        registry_ids = (
            {concept.concept_id for concept in concept_registry.concepts}
            if concept_registry is not None
            else set()
        )
        coverage_summary = self._build_coverage_summary(
            rules=rules,
            analysis_fragments=analysis_fragments,
            fallback_queue=fallback_queue,
            review_queue=review_queue,
            registry_ids=registry_ids,
            spec_knowledge_nodes=spec_knowledge_nodes,
        )
        coverage_matrix = self._build_coverage_matrix(normalized_rules)
        gap_findings = self._build_gap_findings(normalized_rules)
        spec_knowledge_findings = self._build_spec_knowledge_findings(
            normalized_rules=normalized_rules,
            analysis_fragments=analysis_fragments,
            spec_knowledge_nodes=spec_knowledge_nodes,
            registry_ids=registry_ids,
        )
        consistency_findings = self._build_consistency_findings(normalized_rules)
        unresolved_findings = self._build_unresolved_concept_findings(
            normalized_rules,
            registry_ids,
        )
        term_findings = self._build_profile_term_findings(
            normalized_rules,
            effective_profile,
            concept_registry,
        )
        unparsed_fragments = self._build_unparsed_fragments(
            analysis_fragments=analysis_fragments,
            rules=rules,
            spec_knowledge_nodes=spec_knowledge_nodes,
            fallback_queue=fallback_queue,
            review_queue=review_queue,
        )
        findings = [
            *gap_findings,
            *spec_knowledge_findings,
            *consistency_findings,
            *unresolved_findings,
            *term_findings,
        ]
        findings = self._apply_quality_policy_suppressions(findings)
        gap_findings = self._apply_quality_policy_suppressions(
            [
                *gap_findings,
                *spec_knowledge_findings,
                *unresolved_findings,
                *term_findings,
            ]
        )
        consistency_findings = self._apply_quality_policy_suppressions(consistency_findings)
        review_summary = self._build_review_summary(
            findings=findings,
            unparsed_fragments=unparsed_fragments,
            manual_items=len(fallback_queue) + len(review_queue),
        )
        return AstQualityReport(
            coverage_summary=coverage_summary,
            coverage_matrix=coverage_matrix,
            gap_findings=gap_findings,
            consistency_findings=consistency_findings,
            unparsed_fragments=unparsed_fragments,
            review_summary=review_summary,
        )

    def _apply_quality_policy_suppressions(
        self,
        findings: list[AstQualityFinding],
    ) -> list[AstQualityFinding]:
        if not self.ast_quality_policy.suppressions:
            return findings
        filtered: list[AstQualityFinding] = []
        for finding in findings:
            suppressed = any(
                suppression.finding_type == finding.finding_type
                and (
                    suppression.target_concept_id is None
                    or suppression.target_concept_id == finding.target_concept_id
                )
                for suppression in self.ast_quality_policy.suppressions
            )
            if not suppressed:
                filtered.append(finding)
        return filtered

    def _build_coverage_summary(
        self,
        *,
        rules: list[Rule],
        analysis_fragments: list[AnalysisFragment],
        fallback_queue: list[QueueItem],
        review_queue: list[QueueItem],
        registry_ids: set[str],
        spec_knowledge_nodes: list[SpecKnowledgeNode],
    ) -> AstCoverageSummary:
        fragment_ids_with_ast = {
            fragment_id
            for fragment_id in (
                rule.fragment_id or rule.ast.provenance.source_fragment_id for rule in rules
            )
            if fragment_id
        }
        unresolved_concepts = 0
        if registry_ids:
            unresolved_concepts = len(
                {
                    concept_id
                    for rule in rules
                    for concept_id in self._collect_concept_ids(rule.ast)
                    if concept_id not in registry_ids
                }
            )
        template_match_failure_reasons = Counter(
            reason
            for item in fallback_queue
            for reason in item.reasons
            if "template" in reason or "ast_build_failed" in reason
        )
        fragments_total = len(analysis_fragments)
        fragments_with_ast = len(fragment_ids_with_ast)
        fragments_without_ast = max(fragments_total - fragments_with_ast, 0)
        return AstCoverageSummary(
            fragments_total=fragments_total,
            fragments_with_ast=fragments_with_ast,
            fragments_without_ast=fragments_without_ast,
            ast_coverage_rate=(
                round(fragments_with_ast / fragments_total, 4) if fragments_total else 0.0
            ),
            unresolved_concepts=unresolved_concepts,
            manual_items=len(fallback_queue) + len(review_queue),
            template_match_failure_reasons=dict(sorted(template_match_failure_reasons.items())),
            spec_knowledge_nodes_total=len(spec_knowledge_nodes),
            spec_knowledge_rule_nodes=sum(
                1 for node in spec_knowledge_nodes if node.kind == "rule"
            ),
            spec_knowledge_glossary_nodes=sum(
                1 for node in spec_knowledge_nodes if node.kind == "glossary"
            ),
            spec_knowledge_rationale_nodes=sum(
                1 for node in spec_knowledge_nodes if node.kind == "rationale"
            ),
            spec_knowledge_unresolved_nodes=sum(
                1 for node in spec_knowledge_nodes if node.kind == "unresolved"
            ),
        )

    def _build_coverage_matrix(
        self,
        normalized_rules: list[NormalizedRule],
    ) -> AstCoverageMatrix:
        rows = [
            AstCoverageMatrixRow(
                rule_id=rule.rule_id,
                ast_id=rule.ast_id,
                fragment_id=rule.fragment_id,
                target_concept_id=rule.target,
                actor_concept_id=rule.actor,
                action_concept_id=rule.action,
                operation_kind=rule.operation_kind,
                obligation_type=rule.obligation,
                condition_values=rule.conditions,
                exception_values=rule.exceptions,
                result_values=rule.results,
                modifier_values=rule.modifiers,
            )
            for rule in normalized_rules
        ]
        return AstCoverageMatrix(
            rows=rows,
            counts_by_target=self._count_values(rule.target for rule in normalized_rules),
            counts_by_action=self._count_values(rule.action for rule in normalized_rules),
            counts_by_obligation=self._count_values(
                rule.obligation for rule in normalized_rules
            ),
        )

    def _build_gap_findings(
        self,
        normalized_rules: list[NormalizedRule],
    ) -> list[AstQualityFinding]:
        findings: list[AstQualityFinding] = []
        findings.extend(self._crud_gap_findings(normalized_rules))
        findings.extend(self._missing_case_findings(normalized_rules))
        findings.extend(self._security_gap_findings(normalized_rules))
        findings.extend(self._modifier_gap_findings(normalized_rules))
        return self._assign_ids(findings, prefix="AQF")

    def _crud_gap_findings(
        self,
        normalized_rules: list[NormalizedRule],
    ) -> list[AstQualityFinding]:
        operations_by_target: dict[str, set[str]] = defaultdict(set)
        rule_ids_by_target: dict[str, list[str]] = defaultdict(list)
        fragment_ids_by_target: dict[str, list[str]] = defaultdict(list)
        for rule in normalized_rules:
            if not rule.target:
                continue
            category = self._crud_category(rule.action, rule.operation_kind)
            if category is None:
                continue
            operations_by_target[rule.target].add(category)
            rule_ids_by_target[rule.target].append(rule.ast_id or rule.rule_id)
            if rule.fragment_id:
                fragment_ids_by_target[rule.target].append(rule.fragment_id)
        findings: list[AstQualityFinding] = []
        for target, operations in operations_by_target.items():
            if len(operations) < 2:
                continue
            missing = [
                category
                for category in ("create", "update", "delete", "rotate")
                if category not in operations
            ]
            if not missing:
                continue
            findings.append(
                AstQualityFinding(
                    finding_id="",
                    finding_type="coverage_gap",
                    severity="warning",
                    target_concept_id=target,
                    message=(
                        f"{target} に対する操作 coverage に偏りがあります。"
                        f" missing: {', '.join(missing)}"
                    ),
                    related_ast_ids=sorted(set(rule_ids_by_target[target])),
                    related_fragment_ids=sorted(set(fragment_ids_by_target[target])),
                    recommended_action="仕様として不要か、記載漏れかを確認してください。",
                )
            )
        return findings

    def _missing_case_findings(
        self,
        normalized_rules: list[NormalizedRule],
    ) -> list[AstQualityFinding]:
        grouped: dict[tuple[str | None, str | None], list[NormalizedRule]] = defaultdict(list)
        for rule in normalized_rules:
            grouped[(rule.target, rule.action)].append(rule)
        findings: list[AstQualityFinding] = []
        for (target, action), group in grouped.items():
            if target is None or action is None:
                continue
            if any(rule.conditions or rule.exceptions for rule in group):
                continue
            if any(rule.obligation == "MUST_NOT" for rule in group):
                continue
            related_ast_ids = [rule.ast_id or rule.rule_id for rule in group]
            related_fragment_ids = [rule.fragment_id for rule in group if rule.fragment_id]
            findings.append(
                AstQualityFinding(
                    finding_id="",
                    finding_type="missing_error_case",
                    severity="warning",
                    target_concept_id=target,
                    action=action,
                    message=(
                        f"{target} / {action} に正常系はありますが、"
                        "条件・例外・禁止系が見つかりません。"
                    ),
                    related_ast_ids=sorted(set(related_ast_ids)),
                    related_fragment_ids=sorted(set(related_fragment_ids)),
                    recommended_action="異常系、権限不足、例外条件が必要か確認してください。",
                )
            )
        return findings

    def _security_gap_findings(
        self,
        normalized_rules: list[NormalizedRule],
    ) -> list[AstQualityFinding]:
        grouped: dict[str, list[NormalizedRule]] = defaultdict(list)
        for rule in normalized_rules:
            if rule.target and any(keyword in rule.target for keyword in self.SENSITIVE_KEYWORDS):
                grouped[rule.target].append(rule)
        findings: list[AstQualityFinding] = []
        for target, group in grouped.items():
            haystack = " ".join(
                value
                for rule in group
                for value in [
                    rule.actor or "",
                    rule.action or "",
                    rule.target or "",
                    *rule.conditions,
                    *rule.exceptions,
                    *rule.results,
                    *[item for values in rule.modifiers.values() for item in values],
                ]
            ).upper()
            related_ast_ids = [rule.ast_id or rule.rule_id for rule in group]
            related_fragment_ids = [rule.fragment_id for rule in group if rule.fragment_id]
            for finding_type, keywords in self.SECURITY_CHECKS:
                if any(keyword in haystack for keyword in keywords):
                    continue
                findings.append(
                    AstQualityFinding(
                        finding_id="",
                        finding_type=finding_type,
                        severity="warning",
                        target_concept_id=target,
                        message=(
                            f"{target} に対する "
                            f"{finding_type.replace('_', ' ')} が見つかりません。"
                        ),
                        related_ast_ids=sorted(set(related_ast_ids)),
                        related_fragment_ids=sorted(set(related_fragment_ids)),
                        recommended_action="セキュリティ要件として必要か確認してください。",
                    )
                )
        return findings

    def _modifier_gap_findings(
        self,
        normalized_rules: list[NormalizedRule],
    ) -> list[AstQualityFinding]:
        findings: list[AstQualityFinding] = []
        for rule in normalized_rules:
            action = (rule.action or "").upper()
            if not any(keyword in action for keyword in self.MODIFIER_SENSITIVE_ACTIONS):
                continue
            if rule.conditions or rule.exceptions:
                continue
            if any(kind in rule.modifiers for kind in ("medium", "via", "scope", "condition")):
                continue
            findings.append(
                AstQualityFinding(
                    finding_id="",
                    finding_type="modifier_gap",
                    severity="info",
                    target_concept_id=rule.target,
                    action=rule.action,
                    message=(
                        f"{rule.action} / {rule.target} に "
                        "medium・scope・condition 系 modifier が不足している可能性があります。"
                    ),
                    related_ast_ids=[rule.ast_id or rule.rule_id],
                    related_fragment_ids=[rule.fragment_id] if rule.fragment_id else [],
                    recommended_action="誰が、どこで、どの条件で行う操作かを補足してください。",
                )
            )
        return findings

    def _build_consistency_findings(
        self,
        normalized_rules: list[NormalizedRule],
    ) -> list[AstQualityFinding]:
        findings: list[AstQualityFinding] = []
        findings.extend(self._direct_contradiction_findings(normalized_rules))
        findings.extend(self._exception_inconsistency_findings(normalized_rules))
        return self._assign_ids(findings, prefix="AQC")

    def _build_spec_knowledge_findings(
        self,
        *,
        normalized_rules: list[NormalizedRule],
        analysis_fragments: list[AnalysisFragment],
        spec_knowledge_nodes: list[SpecKnowledgeNode],
        registry_ids: set[str],
    ) -> list[AstQualityFinding]:
        if not spec_knowledge_nodes:
            return []
        findings: list[AstQualityFinding] = []
        glossary_concept_ids = self._confirmed_glossary_concept_ids(spec_knowledge_nodes)
        definition_concept_ids = glossary_concept_ids | registry_ids
        rationale_targets = {
            target_id
            for node in spec_knowledge_nodes
            if node.kind == "rationale"
            for target_id in self._spec_knowledge_link_targets(node, "explains")
        }
        rule_nodes_by_fragment_id = {
            node.fragment_id: node
            for node in spec_knowledge_nodes
            if node.kind == "rule"
        }
        rationale_findings = self._missing_rationale_findings(
            normalized_rules=normalized_rules,
            analysis_fragments=analysis_fragments,
            rule_nodes_by_fragment_id=rule_nodes_by_fragment_id,
            rationale_targets=rationale_targets,
        )
        for rule in normalized_rules:
            comparable_concepts = {
                concept_id
                for concept_id in [
                    rule.actor,
                    rule.action,
                    rule.target,
                    *rule.conditions,
                    *rule.exceptions,
                    *rule.results,
                    *[item for values in rule.modifiers.values() for item in values],
                ]
                if concept_id and concept_id.startswith("C_")
            }
            missing_glossary = sorted(
                concept_id
                for concept_id in comparable_concepts
                if concept_id not in definition_concept_ids
            )
            if missing_glossary:
                findings.append(
                    AstQualityFinding(
                        finding_id="",
                        finding_type="missing_glossary",
                        severity="warning",
                        target_concept_id=rule.target,
                        action=rule.action,
                        message=(
                            "用語定義がないまま使われている concept があります: "
                            + ", ".join(missing_glossary)
                        ),
                        related_ast_ids=[rule.ast_id or rule.rule_id],
                        related_fragment_ids=[rule.fragment_id] if rule.fragment_id else [],
                        recommended_action=(
                            "glossary node を追加するか、"
                            "既存定義への紐付けを確認してください。"
                        ),
                    )
                )
        for node in spec_knowledge_nodes:
            if node.kind == "unresolved":
                findings.append(
                    AstQualityFinding(
                        finding_id="",
                        finding_type="unresolved_spec_knowledge",
                        severity="warning",
                        message="未確定の仕様知識ノードが残っています。",
                        related_ast_ids=[],
                        related_fragment_ids=[node.fragment_id],
                        recommended_action=(
                            "人手確認で unresolved を解消するか、"
                            "明示的に保留理由を残してください。"
                        ),
                    )
                )
            if node.kind in {"rationale", "assumption", "constraint", "example", "note"}:
                linked_targets = self._spec_knowledge_link_targets(node, "explains")
                if not linked_targets:
                    findings.append(
                        AstQualityFinding(
                            finding_id="",
                            finding_type="background_without_rule",
                            severity="info",
                            message=(
                                f"{node.kind} node が rule に結び付いていません。"
                            ),
                            related_ast_ids=[],
                            related_fragment_ids=[node.fragment_id],
                            recommended_action=(
                                "説明対象の rule があるか、"
                                "背景情報として残すだけでよいか確認してください。"
                            ),
                        )
                    )
        findings.extend(rationale_findings)
        return self._assign_ids(findings, prefix="AQS")

    def _missing_rationale_findings(
        self,
        *,
        normalized_rules: list[NormalizedRule],
        analysis_fragments: list[AnalysisFragment],
        rule_nodes_by_fragment_id: Mapping[str, SpecKnowledgeNode],
        rationale_targets: set[str],
    ) -> list[AstQualityFinding]:
        if not self.spec_knowledge_policy.rationale_diagnostics_enabled:
            return []
        eligible_rules = [
            rule
            for rule in normalized_rules
            if rule.fragment_id
            and rule.fragment_id in rule_nodes_by_fragment_id
            and self._rule_requires_rationale(rule)
        ]
        if not eligible_rules:
            return []
        findings: list[AstQualityFinding] = []
        if self.spec_knowledge_policy.rationale_diagnostics_scope == "rule":
            for rule in eligible_rules:
                rule_node = rule_nodes_by_fragment_id[cast(str, rule.fragment_id)]
                if rule_node.node_id in rationale_targets:
                    continue
                findings.append(
                    AstQualityFinding(
                        finding_id="",
                        finding_type="missing_rationale",
                        severity="info",
                        target_concept_id=rule.target,
                        action=rule.action,
                        message="rule node に対応する rationale が見つかりません。",
                        related_ast_ids=[rule.ast_id or rule.rule_id],
                        related_fragment_ids=[cast(str, rule.fragment_id)],
                        recommended_action=(
                            "理由説明が必要な仕様か確認し、"
                            "必要なら rationale node を追加してください。"
                        ),
                    )
                )
            return findings

        fragment_by_id = {
            fragment.fragment_id: fragment
            for fragment in analysis_fragments
            if fragment.fragment_id
        }
        grouped_rules: dict[str, list[NormalizedRule]] = defaultdict(list)
        for rule in eligible_rules:
            key = self._rationale_group_key(rule, fragment_by_id)
            grouped_rules[key].append(rule)
        for key, group in grouped_rules.items():
            covered = any(
                rule_nodes_by_fragment_id[cast(str, rule.fragment_id)].node_id in rationale_targets
                for rule in group
            )
            if covered:
                continue
            findings.append(
                self._build_group_missing_rationale_finding(
                    group_key=key,
                    rules=group,
                    fragment_by_id=fragment_by_id,
                )
            )
        return findings

    def _rule_requires_rationale(self, rule: NormalizedRule) -> bool:
        policy = self.spec_knowledge_policy
        filters_enabled = any(
            [
                bool(policy.rationale_required_for_obligations),
                bool(policy.rationale_required_for_concepts),
                policy.rationale_required_for_security_sensitive_targets,
            ]
        )
        if not filters_enabled:
            return True
        if rule.obligation in policy.rationale_required_for_obligations:
            return True
        concept_ids = {
            concept_id
            for concept_id in [
                rule.actor,
                rule.action,
                rule.target,
                *rule.conditions,
                *rule.exceptions,
                *rule.results,
                *[item for values in rule.modifiers.values() for item in values],
            ]
            if concept_id is not None
        }
        if concept_ids.intersection(policy.rationale_required_for_concepts):
            return True
        if (
            policy.rationale_required_for_security_sensitive_targets
            and self._is_security_sensitive_target(rule.target)
        ):
            return True
        return False

    def _is_security_sensitive_target(self, target: str | None) -> bool:
        if target is None:
            return False
        return any(keyword in target.upper() for keyword in self.SENSITIVE_KEYWORDS)

    def _rationale_group_key(
        self,
        rule: NormalizedRule,
        fragment_by_id: Mapping[str, AnalysisFragment],
    ) -> str:
        if self.spec_knowledge_policy.rationale_diagnostics_scope == "target_group":
            return rule.target or "UNSPECIFIED_TARGET"
        if rule.fragment_id is None:
            return "UNKNOWN_SECTION"
        fragment = fragment_by_id.get(rule.fragment_id)
        if fragment is None:
            return rule.fragment_id or "UNKNOWN_SECTION"
        if fragment.heading_path:
            return " > ".join(fragment.heading_path)
        return fragment.source_ref

    def _build_group_missing_rationale_finding(
        self,
        *,
        group_key: str,
        rules: list[NormalizedRule],
        fragment_by_id: Mapping[str, AnalysisFragment],
    ) -> AstQualityFinding:
        related_ast_ids = [rule.ast_id or rule.rule_id for rule in rules]
        related_fragment_ids = [
            rule.fragment_id for rule in rules if rule.fragment_id is not None
        ]
        target_concept_id = (
            rules[0].target
            if self.spec_knowledge_policy.rationale_diagnostics_scope == "target_group"
            else None
        )
        if self.spec_knowledge_policy.rationale_diagnostics_scope == "target_group":
            message = f"{group_key} に関する rule 群に rationale が見つかりません。"
        else:
            section_label = group_key or self._section_label_from_rules(rules, fragment_by_id)
            message = f"{section_label} の rule 群に rationale が見つかりません。"
        return AstQualityFinding(
            finding_id="",
            finding_type="missing_rationale",
            severity="info",
            target_concept_id=target_concept_id,
            action=None,
            message=message,
            related_ast_ids=related_ast_ids,
            related_fragment_ids=related_fragment_ids,
            recommended_action=(
                "理由説明が必要な仕様か確認し、"
                "必要なら group 単位で rationale node を追加してください。"
            ),
        )

    def _section_label_from_rules(
        self,
        rules: list[NormalizedRule],
        fragment_by_id: Mapping[str, AnalysisFragment],
    ) -> str:
        for rule in rules:
            if rule.fragment_id is None:
                continue
            fragment = fragment_by_id.get(rule.fragment_id)
            if fragment is None:
                continue
            if fragment.heading_path:
                return " > ".join(fragment.heading_path)
            return fragment.source_ref
        return "UNKNOWN_SECTION"

    def _direct_contradiction_findings(
        self,
        normalized_rules: list[NormalizedRule],
    ) -> list[AstQualityFinding]:
        grouped: dict[
            tuple[str | None, str | None, str | None, tuple[str, ...]],
            list[NormalizedRule],
        ] = defaultdict(list)
        for rule in normalized_rules:
            grouped[
                (
                    rule.actor,
                    rule.action,
                    rule.target,
                    tuple(sorted(rule.conditions)),
                )
            ].append(rule)
        findings: list[AstQualityFinding] = []
        for (actor, action, target, _), group in grouped.items():
            obligations = {rule.obligation for rule in group}
            for positive, negative in [
                ("MAY", "MUST_NOT"),
                ("SHALL", "MUST_NOT"),
                ("SHOULD", "MUST_NOT"),
            ]:
                if positive not in obligations or negative not in obligations:
                    continue
                findings.append(
                    AstQualityFinding(
                        finding_id="",
                        finding_type="contradiction",
                        severity="error",
                        target_concept_id=target,
                        action=action,
                        message=(
                            f"{actor} / {action} / {target} に "
                            f"{positive} と {negative} が同時にあります。"
                        ),
                        related_ast_ids=sorted(
                            {
                                rule.ast_id or rule.rule_id
                                for rule in group
                                if rule.obligation in {positive, negative}
                            }
                        ),
                        related_fragment_ids=sorted(
                            {rule.fragment_id for rule in group if rule.fragment_id}
                        ),
                        recommended_action="条件差や例外関係で両立するか、人手で確認してください。",
                    )
                )
        return findings

    def _exception_inconsistency_findings(
        self,
        normalized_rules: list[NormalizedRule],
    ) -> list[AstQualityFinding]:
        grouped: dict[tuple[str | None, str | None], list[NormalizedRule]] = defaultdict(list)
        for rule in normalized_rules:
            grouped[(rule.action, rule.target)].append(rule)
        findings: list[AstQualityFinding] = []
        for (action, target), group in grouped.items():
            actors = {rule.actor for rule in group if rule.actor}
            obligations = {rule.obligation for rule in group}
            if len(actors) < 2 or "MUST_NOT" not in obligations:
                continue
            if not ({"MAY", "SHALL"} & obligations):
                continue
            if any(rule.exceptions for rule in group):
                continue
            findings.append(
                AstQualityFinding(
                    finding_id="",
                    finding_type="missing_exception",
                    severity="warning",
                    target_concept_id=target,
                    action=action,
                    message=(
                        f"{action} / {target} で actor ごとの許可・禁止差がありますが、"
                        "例外関係が明示されていません。"
                    ),
                    related_ast_ids=sorted({rule.ast_id or rule.rule_id for rule in group}),
                    related_fragment_ids=sorted(
                        {rule.fragment_id for rule in group if rule.fragment_id}
                    ),
                    recommended_action="role 階層か例外条件を明示してください。",
                )
            )
        return findings

    def _build_unresolved_concept_findings(
        self,
        normalized_rules: list[NormalizedRule],
        registry_ids: set[str],
    ) -> list[AstQualityFinding]:
        if not registry_ids:
            return []
        findings: list[AstQualityFinding] = []
        grouped: dict[str, list[NormalizedRule]] = defaultdict(list)
        for rule in normalized_rules:
            for concept_id in filter(None, [rule.actor, rule.action, rule.target]):
                if concept_id not in registry_ids:
                    grouped[concept_id].append(rule)
            for concept_id in [
                *rule.conditions,
                *rule.exceptions,
                *rule.results,
                *[item for values in rule.modifiers.values() for item in values],
            ]:
                if concept_id.startswith("C_") and concept_id not in registry_ids:
                    grouped[concept_id].append(rule)
        for concept_id, group in grouped.items():
            findings.append(
                AstQualityFinding(
                    finding_id="",
                    finding_type="unresolved_concept",
                    severity="warning",
                    target_concept_id=concept_id,
                    message=f"{concept_id} が concept registry に未登録です。",
                    related_ast_ids=sorted({rule.ast_id or rule.rule_id for rule in group}),
                    related_fragment_ids=sorted(
                        {rule.fragment_id for rule in group if rule.fragment_id}
                    ),
                    recommended_action=(
                        "registry 追加候補か、既存 concept への寄せ先を確認してください。"
                    ),
                )
            )
        return self._assign_ids(findings, prefix="AQU")

    def _build_profile_term_findings(
        self,
        normalized_rules: list[NormalizedRule],
        effective_profile: EffectiveProfile | None,
        concept_registry: ConceptRegistry | None,
    ) -> list[AstQualityFinding]:
        if effective_profile is None:
            return []
        blocked_terms = {
            self._normalize_surface(term)
            for term in [
                *effective_profile.ai_candidate_review.context_terms,
                *effective_profile.ai_candidate_review.suppressed_terms,
            ]
            if term
        }
        registry_concepts = (
            {concept.concept_id: concept for concept in concept_registry.concepts}
            if concept_registry is not None
            else {}
        )
        findings: list[AstQualityFinding] = []
        for rule in normalized_rules:
            for value in filter(None, [rule.actor, rule.action, rule.target]):
                comparable_terms = self._concept_comparable_terms(value, registry_concepts)
                if not blocked_terms.intersection(comparable_terms):
                    continue
                findings.append(
                    AstQualityFinding(
                        finding_id="",
                        finding_type="term_inconsistency",
                        severity="warning",
                        target_concept_id=value,
                        message=(
                            f"{value} が profile の "
                            "context/suppressed term と衝突しています。"
                        ),
                        related_ast_ids=[rule.ast_id or rule.rule_id],
                        related_fragment_ids=[rule.fragment_id] if rule.fragment_id else [],
                        recommended_action=(
                            "profile 設定か AST 上の concept 化の"
                            "どちらが正しいか確認してください。"
                        ),
                    )
                )
        return self._assign_ids(findings, prefix="AQT")

    def _build_unparsed_fragments(
        self,
        *,
        analysis_fragments: list[AnalysisFragment],
        rules: list[Rule],
        spec_knowledge_nodes: list[SpecKnowledgeNode],
        fallback_queue: list[QueueItem],
        review_queue: list[QueueItem],
    ) -> list[UnparsedFragmentReport]:
        fragment_ids_with_ast = {
            fragment_id
            for fragment_id in (
                rule.fragment_id or rule.ast.provenance.source_fragment_id for rule in rules
            )
            if fragment_id
        }
        fragment_ids_with_spec_knowledge = {
            node.fragment_id
            for node in spec_knowledge_nodes
            if node.kind != "unknown"
        }
        fallback_by_fragment_id = {item.analysis_fragment_id: item for item in fallback_queue}
        review_by_fragment_id = {item.analysis_fragment_id: item for item in review_queue}
        reports: list[UnparsedFragmentReport] = []
        for fragment in analysis_fragments:
            if fragment.fragment_id in fragment_ids_with_ast:
                continue
            if fragment.fragment_id in fragment_ids_with_spec_knowledge:
                continue
            queue_item = fallback_by_fragment_id.get(
                fragment.fragment_id
            ) or review_by_fragment_id.get(
                fragment.fragment_id
            )
            reasons = queue_item.reasons if queue_item is not None else ["ast_build_failed"]
            reason = reasons[0] if reasons else "ast_build_failed"
            reports.append(
                UnparsedFragmentReport(
                    fragment_id=fragment.fragment_id,
                    text=fragment.text,
                    reason=reason,
                    candidate_concepts=sorted(set(self._extract_candidate_concepts(fragment.text))),
                    suggested_next_action=self._suggest_next_action(reasons),
                )
            )
        return reports

    def _build_review_summary(
        self,
        *,
        findings: list[AstQualityFinding],
        unparsed_fragments: list[UnparsedFragmentReport],
        manual_items: int,
    ) -> AstReviewSummary:
        return AstReviewSummary(
            high_severity_findings=[
                finding for finding in findings if finding.severity == "error"
            ],
            contradiction_candidates=[
                finding for finding in findings if finding.finding_type == "contradiction"
            ],
            unresolved_important_fragments=[
                item
                for item in unparsed_fragments
                if item.reason in {"ast_build_failed", "no_template_match", "unknown_concept"}
            ],
            manual_items=manual_items,
            registry_patch_candidates=[
                finding
                for finding in findings
                if finding.finding_type in {"unresolved_concept", "missing_glossary"}
            ],
        )

    def _spec_knowledge_link_targets(
        self,
        node: SpecKnowledgeNode,
        role: str,
    ) -> set[str]:
        return {
            link.to_node_id
            for link in node.links
            if link.role == role
        }

    def _confirmed_glossary_concept_ids(
        self,
        spec_knowledge_nodes: list[SpecKnowledgeNode],
    ) -> set[str]:
        concept_ids: set[str] = set()
        for node in spec_knowledge_nodes:
            if node.kind != "glossary" or node.structure is None:
                continue
            subject = node.structure.get("subject")
            if isinstance(subject, str) and subject.startswith("C_"):
                concept_ids.add(subject)
        return concept_ids

    def _normalize_rule(self, rule: Rule) -> NormalizedRule:
        payload = self._flatten_payload(rule.ast.model_dump(mode="json"))
        return NormalizedRule(
            rule_id=rule.rule_id,
            ast_id=rule.ast_id,
            fragment_id=rule.fragment_id or rule.ast.provenance.source_fragment_id,
            actor=self._optional_str(payload.get("actor")),
            action=self._optional_str(payload.get("action")),
            target=self._optional_str(payload.get("target")),
            obligation=self._string_or_default(payload.get("obligation"), rule.ast.op),
            operation_kind=self._string_or_default(payload.get("operation_kind"), rule.ast.op),
            conditions=self._string_list(payload.get("conditions")),
            exceptions=self._string_list(payload.get("exceptions")),
            results=self._string_list(payload.get("results")),
            modifiers=self._modifier_dict(payload.get("modifiers")),
        )

    def _flatten_payload(self, payload: dict[str, object]) -> dict[str, object]:
        op = self._string_or_default(payload.get("op"), "UNKNOWN")
        if op in {"SHALL", "MAY", "MUST_NOT", "SHOULD"}:
            return {
                "actor": payload.get("actor"),
                "action": payload.get("action"),
                "target": payload.get("object"),
                "obligation": op,
                "operation_kind": payload.get("action"),
                "conditions": [],
                "exceptions": [],
                "results": [],
                "modifiers": self._modifier_map(self._modifier_list(payload.get("modifiers"))),
            }
        if op in {"UPDATE", "SET", "CLEAR"}:
            return {
                "actor": payload.get("actor"),
                "action": op,
                "target": payload.get("target") or payload.get("attribute"),
                "obligation": op,
                "operation_kind": op,
                "conditions": [],
                "exceptions": [],
                "results": [payload["attribute"]] if "attribute" in payload else [],
                "modifiers": self._modifier_map(self._modifier_list(payload.get("modifiers"))),
            }
        if op == "WHEN":
            flattened = self._flatten_payload(self._dict_or_empty(payload.get("rule")))
            flattened["conditions"] = self._string_list(
                flattened.get("conditions")
            ) + self._collect_concept_ids_from_payload(
                self._dict_or_empty(payload.get("condition"))
            )
            return flattened
        if op == "EXCEPT":
            target_payload = self._dict_or_empty(payload.get("target"))
            flattened = self._flatten_payload(target_payload)
            flattened["exceptions"] = self._string_list(
                flattened.get("exceptions")
            ) + self._collect_concept_ids_from_payload(target_payload)
            return flattened
        if op == "EVENT":
            results = []
            result_value = payload.get("result")
            if isinstance(result_value, str):
                results = [result_value]
            return {
                "actor": None,
                "action": payload.get("action"),
                "target": None,
                "obligation": op,
                "operation_kind": payload.get("action"),
                "conditions": [],
                "exceptions": [],
                "results": results,
                "modifiers": {},
            }
        return {
            "actor": None,
            "action": op,
            "target": None,
            "obligation": op,
            "operation_kind": op,
            "conditions": [],
            "exceptions": [],
            "results": [],
            "modifiers": {},
        }

    def _modifier_map(self, modifiers: list[AstModifier]) -> dict[str, list[str]]:
        values: dict[str, list[str]] = defaultdict(list)
        for modifier in modifiers:
            values[modifier.kind].append(modifier.value)
        return dict(sorted((kind, list(dict.fromkeys(items))) for kind, items in values.items()))

    def _collect_concept_ids(self, ast: AstNode) -> list[str]:
        return self._collect_concept_ids_from_payload(ast.model_dump(mode="json"))

    def _collect_concept_ids_from_payload(self, payload: dict[str, object]) -> list[str]:
        values: list[str] = []

        def walk(node: object) -> None:
            if isinstance(node, str):
                if node.startswith("C_"):
                    values.append(node)
                return
            if isinstance(node, list):
                for item in node:
                    walk(item)
                return
            if isinstance(node, dict):
                for item in node.values():
                    walk(item)

        walk(payload)
        return list(dict.fromkeys(values))

    def _extract_candidate_concepts(self, text: str) -> list[str]:
        return [
            token.strip("。、()[]{}")
            for token in text.replace("・", " ").replace("、", " ").split()
            if token and any(character.isupper() for character in token)
        ]

    def _concept_comparable_terms(
        self,
        concept_id: str,
        registry_concepts: Mapping[str, object],
    ) -> set[str]:
        comparable_terms = {
            self._normalize_surface(concept_id),
            self._normalize_surface(concept_id.removeprefix("C_").replace("_", " ")),
            self._normalize_surface(concept_id.removeprefix("C_").replace("_", "")),
        }
        concept = registry_concepts.get(concept_id)
        if concept is None:
            return {term for term in comparable_terms if term}
        canonical_name = getattr(concept, "canonical_name", "")
        aliases = getattr(concept, "aliases", [])
        comparable_terms.add(self._normalize_surface(canonical_name))
        comparable_terms.update(self._normalize_surface(alias) for alias in aliases)
        return {term for term in comparable_terms if term}

    def _normalize_surface(self, value: str) -> str:
        return "".join(character.lower() for character in value if character.isalnum())

    def _suggest_next_action(self, reasons: list[str]) -> str:
        if any("template" in reason for reason in reasons):
            return "add_template_or_modifier_rule"
        if any("concept" in reason for reason in reasons):
            return "review_concept_registry_mapping"
        if any("context" in reason for reason in reasons):
            return "review_fragment_context"
        return "manual_review"

    def _crud_category(self, action: str | None, operation_kind: str) -> str | None:
        haystack = f"{action or ''} {operation_kind}".upper()
        for category, keywords in self.CRUD_OPERATION_KEYWORDS.items():
            if any(keyword in haystack for keyword in keywords):
                return category
        return None

    def _count_values(self, values: Iterable[str | None]) -> dict[str, int]:
        counter = Counter(value for value in values if value)
        return dict(sorted(counter.items()))

    def _assign_ids(
        self,
        findings: list[AstQualityFinding],
        *,
        prefix: str,
    ) -> list[AstQualityFinding]:
        return [
            finding.model_copy(update={"finding_id": f"{prefix}-{index:04d}"})
            for index, finding in enumerate(findings, start=1)
        ]

    def _optional_str(self, value: object) -> str | None:
        return value if isinstance(value, str) else None

    def _string_or_default(self, value: object, default: str) -> str:
        return value if isinstance(value, str) else default

    def _string_list(self, value: object) -> list[str]:
        if isinstance(value, list):
            return [item for item in value if isinstance(item, str)]
        return []

    def _modifier_dict(self, value: object) -> dict[str, list[str]]:
        if not isinstance(value, dict):
            return {}
        return {
            key: [item for item in items if isinstance(item, str)]
            for key, items in value.items()
            if isinstance(key, str) and isinstance(items, list)
        }

    def _dict_or_empty(self, value: object) -> dict[str, object]:
        if isinstance(value, dict):
            return cast(dict[str, object], value)
        return {}

    def _modifier_list(self, value: object) -> list[AstModifier]:
        if not isinstance(value, list):
            return []
        return [AstModifier.model_validate(item) for item in value if isinstance(item, dict)]
