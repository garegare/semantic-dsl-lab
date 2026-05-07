from semantic_dsl_lab.models.ast import (
    AstModifier,
    AstNode,
    ClearNode,
    ConsecutiveNode,
    CountNode,
    EventNode,
    ExceptNode,
    MayNode,
    MustNotNode,
    SetNode,
    ShallNode,
    ShouldNode,
    StateNode,
    TargetNode,
    UpdateNode,
    WhenNode,
)
from semantic_dsl_lab.models.candidate_graph import CandidateGraph
from semantic_dsl_lab.models.fragment import AnalysisFragment, RawFragment
from semantic_dsl_lab.models.link import Link, LinkSource, LinkStatus, LinkToType
from semantic_dsl_lab.models.rule import Rule


class LinkService:
    """Rule 単体から確定できる link を生成する service。"""

    @staticmethod
    def _modifier_link_type(modifier: AstModifier) -> LinkToType:
        return "concept" if modifier.value.startswith("C_") else "result"

    @staticmethod
    def _append_link(
        links: list[Link],
        rule_id: str,
        to_type: LinkToType,
        to_id: str,
        role: str,
        *,
        confidence: float,
        status: LinkStatus,
        source: LinkSource,
        evidence: list[str],
    ) -> None:
        if any(
            link.from_id == rule_id
            and link.to_type == to_type
            and link.to_id == to_id
            and link.role == role
            for link in links
        ):
            return
        links.append(
            Link(
                link_id=f"L-{rule_id}-{len(links) + 1:02d}",
                from_type="rule",
                from_id=rule_id,
                to_type=to_type,
                to_id=to_id,
                role=role,
                confidence=confidence,
                status=status,
                source=source,
                evidence=evidence,
            )
        )

    @staticmethod
    def summarize(link: Link) -> str:
        if link.status == "confirmed":
            if link.role == "derived_from":
                return f"{link.from_id} derived_from {link.to_id}"
            if link.role == "source_fragment":
                return f"{link.from_id} source_fragment {link.to_id}"
            if link.role == "source_block":
                return f"{link.from_id} source_block {link.to_id}"
            return f"{link.from_id} uses {link.to_id} as {link.role}"
        return (
            f"{link.from_id} {link.status} {link.role} {link.to_id} "
            f"confidence={link.confidence:.2f}"
        )

    def build(
        self,
        rule: Rule,
        fragment: AnalysisFragment,
        raw_fragments: list[RawFragment],
        candidate_graph: CandidateGraph,
    ) -> list[Link]:
        """Rule AST と fragment 文脈から stage1 link を作る。"""
        links: list[Link] = []

        self._append_link(
            links,
            rule.rule_id,
            "analysis_fragment",
            fragment.fragment_id,
            "derived_from",
            confidence=1.0,
            status="confirmed",
            source="fragment",
            evidence=[fragment.fragment_id],
        )
        for raw_fragment in raw_fragments:
            self._append_link(
                links,
                rule.rule_id,
                "raw_fragment",
                raw_fragment.fragment_id,
                "source_fragment",
                confidence=1.0,
                status="confirmed",
                source="fragment",
                evidence=[raw_fragment.fragment_id],
            )
            if raw_fragment.source_block_id is not None:
                self._append_link(
                    links,
                    rule.rule_id,
                    "document_block",
                    raw_fragment.source_block_id,
                    "source_block",
                    confidence=1.0,
                    status="confirmed",
                    source="fragment",
                    evidence=[raw_fragment.fragment_id, raw_fragment.source_block_id],
                )

        def visit(node: AstNode, role: str) -> None:
            evidence = list(node.provenance.evidence_refs)
            if node.provenance.source_fragment_id is not None:
                evidence.append(f"fragment:{node.provenance.source_fragment_id}")
            if node.provenance.source_block_id is not None:
                evidence.append(f"block:{node.provenance.source_block_id}")
            if node.provenance.span is not None:
                evidence.append(
                    f"span:{node.provenance.span.start}-{node.provenance.span.end}"
                )
            evidence = list(dict.fromkeys(evidence))
            if isinstance(node, EventNode):
                self._append_link(
                    links,
                    rule.rule_id,
                    "concept",
                    node.action,
                    f"{role}.action",
                    confidence=1.0,
                    status="confirmed",
                    source="ast",
                    evidence=evidence,
                )
                if node.result:
                    self._append_link(
                        links,
                        rule.rule_id,
                        "result",
                        node.result,
                        f"{role}.result",
                        confidence=1.0,
                        status="confirmed",
                        source="ast",
                        evidence=evidence,
                    )
            elif isinstance(node, StateNode):
                self._append_link(
                    links,
                    rule.rule_id,
                    "concept",
                    node.entity,
                    f"{role}.entity",
                    confidence=1.0,
                    status="confirmed",
                    source="ast",
                    evidence=evidence,
                )
            elif isinstance(node, TargetNode):
                self._append_link(
                    links,
                    rule.rule_id,
                    "concept",
                    node.concept,
                    role,
                    confidence=1.0,
                    status="confirmed",
                    source="ast",
                    evidence=evidence,
                )
            elif isinstance(node, (ConsecutiveNode, CountNode)):
                visit(node.target, role)
            elif isinstance(node, (ShallNode, MayNode, MustNotNode, ShouldNode)):
                for field_name in ("actor", "action", "object"):
                    self._append_link(
                        links,
                        rule.rule_id,
                        "concept",
                        getattr(node, field_name),
                        field_name,
                        confidence=1.0,
                        status="confirmed",
                        source="ast",
                        evidence=evidence,
                    )
                for modifier in node.modifiers:
                    self._append_link(
                        links,
                        rule.rule_id,
                        self._modifier_link_type(modifier),
                        modifier.value,
                        f"modifier.{modifier.kind}",
                        confidence=1.0,
                        status="confirmed",
                        source="ast",
                        evidence=evidence,
                    )
            elif isinstance(node, (UpdateNode, SetNode, ClearNode)):
                self._append_link(
                    links,
                    rule.rule_id,
                    "concept",
                    node.actor,
                    "actor",
                    confidence=1.0,
                    status="confirmed",
                    source="ast",
                    evidence=evidence,
                )
                self._append_link(
                    links,
                    rule.rule_id,
                    "concept",
                    node.attribute,
                    "attribute",
                    confidence=1.0,
                    status="confirmed",
                    source="ast",
                    evidence=evidence,
                )
                if node.target:
                    self._append_link(
                        links,
                        rule.rule_id,
                        "concept",
                        node.target,
                        "target",
                        confidence=1.0,
                        status="confirmed",
                        source="ast",
                        evidence=evidence,
                    )
                for modifier in node.modifiers:
                    self._append_link(
                        links,
                        rule.rule_id,
                        self._modifier_link_type(modifier),
                        modifier.value,
                        f"modifier.{modifier.kind}",
                        confidence=1.0,
                        status="confirmed",
                        source="ast",
                        evidence=evidence,
                    )
            elif isinstance(node, WhenNode):
                condition_role = (
                    "condition.event"
                    if isinstance(node.condition, (EventNode, CountNode, ConsecutiveNode))
                    else "condition.state"
                )
                visit(node.condition, condition_role)
                visit(node.rule, "rule")
            elif isinstance(node, ExceptNode):
                visit(node.target, "target")

        visit(rule.ast, "root")

        heading_context_linked = False
        for node in candidate_graph.nodes:
            for evidence_item in node.evidences:
                if evidence_item.evidence_type != "heading_context":
                    continue
                heading_context_linked = True
                if node.concept_id is not None:
                    self._append_link(
                        links,
                        rule.rule_id,
                        "concept",
                        node.concept_id,
                        "heading_context",
                        confidence=evidence_item.score,
                        status="confirmed",
                        source="heuristic",
                        evidence=[evidence_item.detail],
                    )
                else:
                    self._append_link(
                        links,
                        rule.rule_id,
                        "context",
                        evidence_item.detail,
                        "heading_context",
                        confidence=evidence_item.score,
                        status="confirmed",
                        source="heuristic",
                        evidence=[evidence_item.detail],
                    )

        if fragment.heading_path and not heading_context_linked:
            self._append_link(
                links,
                rule.rule_id,
                "context",
                " > ".join(fragment.heading_path),
                "heading_context",
                confidence=0.5,
                status="confirmed",
                source="fragment",
                evidence=fragment.heading_path,
            )

        for slot in candidate_graph.resolved_slots:
            if slot.name == "table_header":
                self._append_link(
                    links,
                    rule.rule_id,
                    "table_header",
                    slot.value,
                    "table_header",
                    confidence=slot.score,
                    status="confirmed",
                    source="heuristic",
                    evidence=slot.evidence_refs or [slot.value],
                )

        return links
