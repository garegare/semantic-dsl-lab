from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Protocol, TypedDict, cast

from semantic_dsl_lab.models.engine_policy import SpecKnowledgePolicy
from semantic_dsl_lab.models.fragment import AnalysisFragment, FragmentValidationReport, RawFragment
from semantic_dsl_lab.models.link import Link, LinkSource, LinkStatus
from semantic_dsl_lab.models.review import QueueItem
from semantic_dsl_lab.models.rule import Rule
from semantic_dsl_lab.models.spec_knowledge import (
    SpecKnowledgeKind,
    SpecKnowledgeLink,
    SpecKnowledgeNode,
    SpecKnowledgeSummary,
)
from semantic_dsl_lab.repositories.engine_policy_repository import EnginePolicyRepository


class _ConceptLike(Protocol):
    concept_id: str
    canonical_name: str
    aliases: list[str]


class _ConceptSurfaceEntry(TypedDict):
    concept_id: str
    surface_type: str


class _SubjectCandidate(TypedDict):
    concept_id: str
    reason: str
    confidence: float


class SpecKnowledgeIndexService:
    """fragment / rule / link から仕様知識インデックスを組み立てる。"""

    STRUCTURE_TYPE_AST = "ast"
    STRUCTURE_TYPE_DEFINITION = "definition"
    STRUCTURE_TYPE_RATIONALE = "rationale"
    STRUCTURE_TYPE_QUESTION = "question"
    REVIEW_REASON_UNRESOLVED = "unresolved_fragment"
    REVIEW_REASON_RATIONALE_LINK = "spec_knowledge_link_requires_review"
    REVIEW_REASON_GLOSSARY_AMBIGUOUS = "glossary_subject_ambiguous"
    REVIEW_REASON_GLOSSARY_CANDIDATE = "glossary_subject_candidate_review"
    REVIEW_REASON_GLOSSARY_UNRESOLVED = "glossary_subject_unresolved"
    STATUS_CANDIDATE: LinkStatus = "candidate"
    SOURCE_HEURISTIC: LinkSource = "heuristic"

    def __init__(
        self,
        *,
        spec_knowledge_policy: SpecKnowledgePolicy | None = None,
        engine_policy_repository: EnginePolicyRepository | None = None,
        spec_knowledge_policy_path: Path | None = None,
    ) -> None:
        repository = engine_policy_repository or EnginePolicyRepository()
        self.policy = (
            spec_knowledge_policy
            if spec_knowledge_policy is not None
            else repository.load_spec_knowledge_policy(spec_knowledge_policy_path)
        )
        self.glossary_patterns = [
            re.compile(pattern) for pattern in self.policy.glossary_patterns
        ]

    def build(
        self,
        *,
        analysis_fragments: list[AnalysisFragment],
        raw_fragments: list[RawFragment],
        fragment_validation_reports: list[FragmentValidationReport],
        rules: list[Rule],
        links: list[Link],
        fallback_queue: list[QueueItem],
        review_queue: list[QueueItem],
        concepts: Sequence[_ConceptLike],
    ) -> tuple[list[SpecKnowledgeNode], SpecKnowledgeSummary, list[Link]]:
        report_by_fragment_id = {
            report.analysis_fragment_id: report for report in fragment_validation_reports
        }
        raw_by_id = {fragment.fragment_id: fragment for fragment in raw_fragments}
        rule_by_fragment_id = {
            rule.fragment_id: rule for rule in rules if rule.fragment_id is not None
        }
        links_by_rule_id: dict[str, list[Link]] = {}
        for link in links:
            links_by_rule_id.setdefault(link.from_id, []).append(link)
        queue_reasons_by_fragment_id: dict[str, list[str]] = {}
        for item in [*fallback_queue, *review_queue]:
            queue_reasons_by_fragment_id.setdefault(
                item.analysis_fragment_id, []
            ).extend(item.reasons)
        concept_surface_map = self._build_concept_surface_map(concepts)

        nodes: list[SpecKnowledgeNode] = []
        rule_node_id_by_rule_id: dict[str, str] = {}

        for index, fragment in enumerate(analysis_fragments, start=1):
            rule = rule_by_fragment_id.get(fragment.fragment_id)
            fragment_links = links_by_rule_id.get(rule.rule_id, []) if rule is not None else []
            node = self._build_node(
                index=index,
                fragment=fragment,
                rule=rule,
                raw_by_id=raw_by_id,
                links=fragment_links,
                validation_report=report_by_fragment_id.get(fragment.fragment_id),
                queue_reasons=queue_reasons_by_fragment_id.get(fragment.fragment_id, []),
                concept_surface_map=concept_surface_map,
            )
            nodes.append(node)
            if rule is not None:
                rule_node_id_by_rule_id[rule.rule_id] = node.node_id

        self._attach_rule_relation_links(
            nodes=nodes,
            rule_by_fragment_id=rule_by_fragment_id,
            rule_node_id_by_rule_id=rule_node_id_by_rule_id,
            links=links,
        )
        derived_links = self._attach_rationale_links(nodes)
        summary = self._build_summary(nodes)
        return nodes, summary, derived_links

    def _build_node(
        self,
        *,
        index: int,
        fragment: AnalysisFragment,
        rule: Rule | None,
        raw_by_id: dict[str, RawFragment],
        links: list[Link],
        validation_report: FragmentValidationReport | None,
        queue_reasons: list[str],
        concept_surface_map: dict[str, list[_ConceptSurfaceEntry]],
    ) -> SpecKnowledgeNode:
        concept_ids = sorted(
            {
                link.to_id
                for link in links
                if link.to_type == "concept" and not link.role.startswith("modifier.")
            }
        )
        result_ids = sorted({link.to_id for link in links if link.to_type == "result"})
        modifier_ids = sorted(
            {
                link.to_id
                for link in links
                if link.role.startswith("modifier.") and link.to_type == "concept"
            }
        )
        review_reasons = self._collect_review_reasons(validation_report, queue_reasons, rule)
        kind, structure, extra_concept_ids, extra_review_reasons = self._infer_kind_and_structure(
            text=fragment.text,
            rule=rule,
            concept_surface_map=concept_surface_map,
        )
        review_reasons = list(dict.fromkeys([*review_reasons, *extra_review_reasons]))
        needs_review = bool(review_reasons)
        concept_ids = sorted({*concept_ids, *extra_concept_ids})
        source_refs = [fragment.fragment_id, *fragment.raw_fragment_ids, *fragment.source_block_ids]
        for raw_fragment_id in fragment.raw_fragment_ids:
            raw_fragment = raw_by_id.get(raw_fragment_id)
            if raw_fragment is None or raw_fragment.source_block_id is None:
                continue
            source_refs.append(raw_fragment.source_block_id)

        unresolved = list(rule.unresolved) if rule is not None else []
        node_status = (
            rule.status
            if rule is not None
            else ("needs_review" if needs_review or kind == "unresolved" else "draft")
        )
        return SpecKnowledgeNode(
            node_id=f"SKN-{index:04d}",
            fragment_id=fragment.fragment_id,
            source_text=fragment.text,
            kind=kind,
            status=node_status,
            confidence=(
                rule.confidence
                if rule is not None
                else (
                    self.policy.default_classified_confidence
                    if kind != "unknown"
                    else self.policy.default_unknown_confidence
                )
            ),
            structure=structure,
            concept_ids=concept_ids,
            result_ids=result_ids,
            modifier_ids=modifier_ids,
            source_refs=list(dict.fromkeys(source_refs)),
            unresolved=unresolved,
            review_reasons=review_reasons,
            needs_review=needs_review,
        )

    def _infer_kind_and_structure(
        self,
        *,
        text: str,
        rule: Rule | None,
        concept_surface_map: dict[str, list[_ConceptSurfaceEntry]],
    ) -> tuple[SpecKnowledgeKind, dict[str, object] | None, list[str], list[str]]:
        if rule is not None:
            return (
                "rule",
                {
                    "type": self.STRUCTURE_TYPE_AST,
                    "rule_id": rule.rule_id,
                    "ast_id": rule.ast_id or rule.ast.ast_id,
                    "ast_key": rule.ast_key or rule.ast.ast_key,
                },
                [],
                [],
            )

        glossary_match = self._match_glossary(text)
        if glossary_match:
            term = glossary_match.group("term").strip()
            description = glossary_match.group("description").strip().rstrip("。")
            (
                concept_ids,
                subject,
                subject_candidates,
                review_reasons,
            ) = self._resolve_glossary_subject(
                term=term,
                concept_surface_map=concept_surface_map,
            )
            return (
                "glossary",
                {
                    "type": self.STRUCTURE_TYPE_DEFINITION,
                    "term": term,
                    "subject": subject,
                    "subject_candidates": self._subject_candidates_payload(
                        subject_candidates
                    ),
                    "description": description,
                },
                concept_ids,
                review_reasons,
            )

        if any(keyword in text for keyword in self.policy.unresolved_keywords):
            return (
                "unresolved",
                {
                    "type": self.STRUCTURE_TYPE_QUESTION,
                    "question": text,
                },
                [],
                [self.REVIEW_REASON_UNRESOLVED],
            )

        if any(keyword in text for keyword in self.policy.rationale_keywords):
            return (
                "rationale",
                {
                    "type": self.STRUCTURE_TYPE_RATIONALE,
                    "explains": [],
                },
                [],
                [],
            )

        if any(keyword in text for keyword in self.policy.assumption_keywords):
            return (
                "assumption",
                {
                    "type": "assumption",
                    "assumption": text,
                },
                [],
                [],
            )

        if any(keyword in text for keyword in self.policy.constraint_keywords):
            return (
                "constraint",
                {
                    "type": "constraint",
                    "constraint": text,
                },
                [],
                [],
            )

        if any(keyword in text for keyword in self.policy.example_keywords):
            return (
                "example",
                {
                    "type": "example",
                    "example": text,
                },
                [],
                [],
            )

        if any(keyword in text for keyword in self.policy.note_keywords):
            return (
                "note",
                {
                    "type": "note",
                    "note": text,
                },
                [],
                [],
            )

        return ("unknown", None, [], [])

    def _collect_review_reasons(
        self,
        validation_report: FragmentValidationReport | None,
        queue_reasons: list[str],
        rule: Rule | None,
    ) -> list[str]:
        reasons = list(queue_reasons)
        if validation_report is not None:
            reasons.extend(issue.error_label for issue in validation_report.needs_context)
            reasons.extend(issue.error_label for issue in validation_report.blocking_issues)
            reasons.extend(issue.error_label for issue in validation_report.warning_issues)
        if rule is not None:
            reasons.extend(rule.unresolved)
            if rule.status == "needs_review":
                reasons.append("rule_status_needs_review")
        return list(dict.fromkeys(reasons))

    def _build_concept_surface_map(
        self,
        concepts: Sequence[_ConceptLike],
    ) -> dict[str, list[_ConceptSurfaceEntry]]:
        surface_map: dict[str, list[_ConceptSurfaceEntry]] = {}
        for concept in concepts:
            surface_entries = [
                (concept.canonical_name, "canonical"),
                *[(alias, "alias") for alias in concept.aliases],
            ]
            for surface, surface_type in surface_entries:
                entries = surface_map.setdefault(surface, [])
                if any(item["concept_id"] == concept.concept_id for item in entries):
                    continue
                entries.append(
                    {
                        "concept_id": concept.concept_id,
                        "surface_type": surface_type,
                    }
                )
        return surface_map

    def _resolve_glossary_subject(
        self,
        *,
        term: str,
        concept_surface_map: dict[str, list[_ConceptSurfaceEntry]],
    ) -> tuple[list[str], str | None, list[_SubjectCandidate], list[str]]:
        exact_candidates = self._exact_subject_candidates(term, concept_surface_map)
        if exact_candidates:
            concept_ids = sorted(item["concept_id"] for item in exact_candidates)
            if len(concept_ids) > 1:
                return (
                    concept_ids,
                    None,
                    exact_candidates,
                    [f"{self.REVIEW_REASON_GLOSSARY_AMBIGUOUS}:{term}"],
                )
            return concept_ids, concept_ids[0], [], []

        normalized_candidates = self._normalized_subject_candidates(term, concept_surface_map)
        if normalized_candidates:
            concept_ids = sorted(item["concept_id"] for item in normalized_candidates)
            if len(concept_ids) > 1:
                return (
                    concept_ids,
                    None,
                    normalized_candidates,
                    [f"{self.REVIEW_REASON_GLOSSARY_AMBIGUOUS}:{term}"],
                )
            return concept_ids, concept_ids[0], [], []

        if self.policy.glossary_subject_candidate_enabled:
            subject_candidates = self._partial_subject_candidates(term, concept_surface_map)
            if subject_candidates:
                return (
                    sorted(item["concept_id"] for item in subject_candidates),
                    None,
                    subject_candidates,
                    [f"{self.REVIEW_REASON_GLOSSARY_CANDIDATE}:{term}"],
                )

        return [], None, [], [f"{self.REVIEW_REASON_GLOSSARY_UNRESOLVED}:{term}"]

    def _exact_subject_candidates(
        self,
        term: str,
        concept_surface_map: dict[str, list[_ConceptSurfaceEntry]],
    ) -> list[_SubjectCandidate]:
        candidates: list[_SubjectCandidate] = []
        for entry in concept_surface_map.get(term, []):
            candidates.append(
                {
                    "concept_id": entry["concept_id"],
                    "reason": (
                        "exact_match"
                        if entry["surface_type"] == "canonical"
                        else "alias_match"
                    ),
                    "confidence": 1.0,
                }
            )
        return self._dedupe_subject_candidates(candidates)

    def _normalized_subject_candidates(
        self,
        term: str,
        concept_surface_map: dict[str, list[_ConceptSurfaceEntry]],
    ) -> list[_SubjectCandidate]:
        normalized_term = self._normalize_surface(term)
        if not normalized_term:
            return []
        candidates: list[_SubjectCandidate] = []
        for surface, entries in concept_surface_map.items():
            if self._normalize_surface(surface) != normalized_term or surface == term:
                continue
            confidence = 0.95
            for entry in entries:
                candidates.append(
                    {
                        "concept_id": entry["concept_id"],
                        "reason": (
                            "normalized_match"
                            if entry["surface_type"] == "canonical"
                            else "alias_match"
                        ),
                        "confidence": confidence,
                    }
                )
        return self._dedupe_subject_candidates(candidates)

    def _partial_subject_candidates(
        self,
        term: str,
        concept_surface_map: dict[str, list[_ConceptSurfaceEntry]],
    ) -> list[_SubjectCandidate]:
        normalized_term = self._normalize_surface(term)
        if not normalized_term:
            return []
        candidates: list[_SubjectCandidate] = []
        for surface, entries in concept_surface_map.items():
            normalized_surface = self._normalize_surface(surface)
            if not normalized_surface or normalized_surface == normalized_term:
                continue
            reason, confidence = self._partial_match_reason_and_confidence(
                normalized_term=normalized_term,
                normalized_surface=normalized_surface,
            )
            if (
                reason is None
                or confidence < self.policy.glossary_subject_partial_match_min_confidence
            ):
                continue
            for entry in entries:
                candidates.append(
                    {
                        "concept_id": entry["concept_id"],
                        "reason": reason,
                        "confidence": confidence,
                    }
                )
        candidates.extend(self._registry_resolver_subject_candidates(term))
        return self._dedupe_subject_candidates(candidates)

    def _partial_match_reason_and_confidence(
        self,
        *,
        normalized_term: str,
        normalized_surface: str,
    ) -> tuple[str | None, float]:
        if normalized_term in normalized_surface:
            return "contains_alias_match", 0.78
        if normalized_surface in normalized_term:
            return "partial_alias_match", 0.82
        return None, 0.0

    def _registry_resolver_subject_candidates(self, term: str) -> list[_SubjectCandidate]:
        del term
        return []

    def _dedupe_subject_candidates(
        self,
        candidates: list[_SubjectCandidate],
    ) -> list[_SubjectCandidate]:
        best_by_concept_id: dict[str, _SubjectCandidate] = {}
        for candidate in candidates:
            concept_id = candidate["concept_id"]
            existing = best_by_concept_id.get(concept_id)
            if existing is None or candidate["confidence"] > existing["confidence"]:
                best_by_concept_id[concept_id] = candidate
        return sorted(
            best_by_concept_id.values(),
            key=lambda item: (-item["confidence"], item["concept_id"]),
        )

    def _subject_candidates_payload(
        self,
        candidates: list[_SubjectCandidate],
    ) -> list[dict[str, object]]:
        if not candidates:
            return []
        return [
            {
                "concept_id": candidate["concept_id"],
                "reason": candidate["reason"],
                "confidence": candidate["confidence"],
            }
            for candidate in candidates
        ]

    @staticmethod
    def _normalize_surface(value: str) -> str:
        return "".join(character.lower() for character in value if character.isalnum())

    def _match_glossary(self, text: str) -> re.Match[str] | None:
        normalized = text.strip()
        for pattern in self.glossary_patterns:
            matched = pattern.match(normalized)
            if matched is not None:
                return matched
        return None

    def _attach_rule_relation_links(
        self,
        *,
        nodes: list[SpecKnowledgeNode],
        rule_by_fragment_id: dict[str, Rule],
        rule_node_id_by_rule_id: dict[str, str],
        links: list[Link],
    ) -> None:
        node_by_fragment_id = {node.fragment_id: node for node in nodes}
        rule_fragment_ids = {
            rule.rule_id: fragment_id for fragment_id, rule in rule_by_fragment_id.items()
        }
        for link in links:
            if link.to_type != "rule":
                continue
            from_node_id = rule_node_id_by_rule_id.get(link.from_id)
            to_node_id = rule_node_id_by_rule_id.get(link.to_id)
            if from_node_id is None or to_node_id is None:
                continue
            from_fragment_id = rule_fragment_ids.get(link.from_id)
            if from_fragment_id is None or from_fragment_id not in node_by_fragment_id:
                continue
            node_by_fragment_id[from_fragment_id].links.append(
                SpecKnowledgeLink(
                    link_id=f"SKL-{link.link_id}",
                    from_node_id=from_node_id,
                    to_node_id=to_node_id,
                    role=link.role,
                    confidence=link.confidence,
                    status=link.status,
                    source=link.source,
                    evidence=list(link.evidence),
                )
            )

    def _attach_rationale_links(self, nodes: list[SpecKnowledgeNode]) -> list[Link]:
        derived_links: list[Link] = []
        for index, node in enumerate(nodes):
            if node.kind != "rationale" or index == 0:
                continue
            previous_node: SpecKnowledgeNode | None = nodes[index - 1]
            if previous_node is None:
                continue
            if previous_node.kind != "rule":
                if self.policy.rationale_link_requires_adjacent_rule:
                    continue
                previous_node = self._find_previous_rule_node(nodes[:index])
            if previous_node is None:
                continue
            if node.structure is not None:
                node.structure["explains"] = [previous_node.node_id]
            node.links.append(
                SpecKnowledgeLink(
                    link_id=f"SKL-{node.node_id}-EXPLAINS-01",
                    from_node_id=node.node_id,
                    to_node_id=previous_node.node_id,
                    role="explains",
                    confidence=self.policy.rationale_link_confidence,
                    status=self.STATUS_CANDIDATE,
                    source=self.SOURCE_HEURISTIC,
                    evidence=[node.fragment_id],
                )
            )
            self._mark_node_for_review(node, self.REVIEW_REASON_RATIONALE_LINK)
            derived_links.append(
                Link(
                    link_id=f"L-{node.node_id}-EXPLAINS-01",
                    from_type="spec_knowledge",
                    from_id=node.node_id,
                    to_type="spec_knowledge",
                    to_id=previous_node.node_id,
                    role="explains",
                    confidence=self.policy.rationale_link_confidence,
                    status=self.STATUS_CANDIDATE,
                    source=self.SOURCE_HEURISTIC,
                    evidence=[node.fragment_id],
                )
            )
        return derived_links

    @staticmethod
    def _find_previous_rule_node(nodes: Sequence[SpecKnowledgeNode]) -> SpecKnowledgeNode | None:
        for node in reversed(nodes):
            if node.kind == "rule":
                return node
        return None

    @staticmethod
    def _mark_node_for_review(node: SpecKnowledgeNode, reason: str) -> None:
        if reason not in node.review_reasons:
            node.review_reasons.append(reason)
        node.needs_review = True
        if node.status == "draft":
            node.status = "needs_review"

    def _build_summary(self, nodes: list[SpecKnowledgeNode]) -> SpecKnowledgeSummary:
        kind_counts = Counter(cast(str, node.kind) for node in nodes)
        nodes_with_ast = sum(
            1
            for node in nodes
            if node.structure is not None
            and node.structure.get("type") == self.STRUCTURE_TYPE_AST
        )
        return SpecKnowledgeSummary(
            nodes_total=len(nodes),
            rule_nodes=kind_counts.get("rule", 0),
            glossary_nodes=kind_counts.get("glossary", 0),
            rationale_nodes=kind_counts.get("rationale", 0),
            unresolved_nodes=kind_counts.get("unresolved", 0),
            nodes_with_ast=nodes_with_ast,
            nodes_without_ast=max(len(nodes) - nodes_with_ast, 0),
            needs_review_nodes=sum(1 for node in nodes if node.needs_review),
            counts_by_kind=dict(sorted(kind_counts.items())),
        )
