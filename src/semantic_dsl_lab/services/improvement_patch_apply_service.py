from __future__ import annotations

import json
from pathlib import Path
from typing import cast

from semantic_dsl_lab.models.ast_quality import AstQualityFinding, AstQualityReport
from semantic_dsl_lab.models.engine_policy import AstQualitySuppression
from semantic_dsl_lab.models.improvement import (
    ImprovementApplySummary,
    ImprovementHistoryEntry,
    ImprovementHistoryOutcome,
    ImprovementPatch,
)
from semantic_dsl_lab.models.profile import BaseLayeredProfile
from semantic_dsl_lab.models.registry_patch import RegistryPatch
from semantic_dsl_lab.models.spec_knowledge import SpecKnowledgeKind, SpecKnowledgeNode
from semantic_dsl_lab.models.template import TemplatePattern
from semantic_dsl_lab.repositories.concept_registry_repository import ConceptRegistryRepository
from semantic_dsl_lab.repositories.engine_policy_repository import EnginePolicyRepository
from semantic_dsl_lab.repositories.profile_repository import ProfileRepository
from semantic_dsl_lab.repositories.template_repository import TemplateRepository
from semantic_dsl_lab.services.concept_registry_service import ConceptRegistryService


class ImprovementPatchApplyService:
    """ImprovementPatch の validate / dry-run / apply / rerun summary。"""

    def __init__(self) -> None:
        self.registry_repository = ConceptRegistryRepository()
        self.registry_service = ConceptRegistryService()
        self.engine_policy_repository = EnginePolicyRepository()
        self.template_repository = TemplateRepository()
        self.profile_repository = ProfileRepository()

    def validate(
        self,
        *,
        patches: list[ImprovementPatch],
        concept_registry_path: Path | None = None,
        templates_path: Path | None = None,
        document_profile_path: Path | None = None,
        issues_path: Path | None = None,
    ) -> list[str]:
        errors: list[str] = []
        del issues_path
        registry = (
            self.registry_repository.load(concept_registry_path)
            if concept_registry_path is not None
            else None
        )
        registry_patches: list[RegistryPatch] = []
        for patch in patches:
            if patch.action == "add_alias":
                if patch.target_concept_id is None:
                    errors.append(f"{patch.patch_id}:missing_target_concept_id")
                if not patch.alias:
                    errors.append(f"{patch.patch_id}:missing_alias")
                if registry is not None and patch.target_concept_id and patch.alias:
                    registry_patches.append(
                        RegistryPatch(
                            patch_id=patch.patch_id,
                            action="add_alias",
                            concept_id=patch.target_concept_id,
                            aliases=[patch.alias],
                            reason=patch.reason,
                            source_refs=list(patch.related_fragment_ids),
                            status="approved",
                        )
                    )
            elif patch.action in {"add_glossary_node", "add_rationale_node"}:
                if patch.fragment_id is None:
                    errors.append(f"{patch.patch_id}:missing_fragment_id")
                if not patch.node_payload:
                    errors.append(f"{patch.patch_id}:missing_node_payload")
            elif patch.action == "suppress_finding":
                if patch.finding_type is None:
                    errors.append(f"{patch.patch_id}:missing_finding_type")
            elif patch.action == "add_template_pattern":
                if not patch.template_id:
                    errors.append(f"{patch.patch_id}:missing_template_id")
                if not patch.template_pattern:
                    errors.append(f"{patch.patch_id}:missing_template_pattern")
            elif patch.action == "update_profile_term":
                if patch.profile_term_type is None:
                    errors.append(f"{patch.patch_id}:missing_profile_term_type")
                if not patch.profile_term_value:
                    errors.append(f"{patch.patch_id}:missing_profile_term_value")
            elif patch.action == "convert_to_issue":
                if not patch.issue_title:
                    errors.append(f"{patch.patch_id}:missing_issue_title")
                if not patch.issue_body:
                    errors.append(f"{patch.patch_id}:missing_issue_body")
        if registry is not None and registry_patches:
            errors.extend(self.registry_service.validate_patches(registry, registry_patches))
        if templates_path is not None:
            template_ids = {
                template.template_id for template in self.template_repository.load(templates_path)
            }
            for patch in patches:
                if patch.action == "add_template_pattern" and patch.template_id not in template_ids:
                    errors.append(f"{patch.patch_id}:unknown_template_id:{patch.template_id}")
        return errors

    def apply(
        self,
        *,
        patches: list[ImprovementPatch],
        concept_registry_path: Path | None = None,
        spec_knowledge_path: Path | None = None,
        ast_quality_policy_path: Path | None = None,
        templates_path: Path | None = None,
        document_profile_path: Path | None = None,
        issues_path: Path | None = None,
        history_path: Path | None = None,
        write: bool = False,
        before_report: AstQualityReport | None = None,
        after_report: AstQualityReport | None = None,
    ) -> ImprovementApplySummary:
        summary = ImprovementApplySummary(dry_run=not write)
        summary.validation_errors = self.validate(
            patches=patches,
            concept_registry_path=concept_registry_path,
            templates_path=templates_path,
            document_profile_path=document_profile_path,
            issues_path=issues_path,
        )
        if summary.validation_errors:
            if history_path is not None:
                self._write_history(
                    history_path=history_path,
                    entries=[
                        self._history_entry(
                            index=index,
                            patch=patch,
                            outcome="validation_error",
                            reason=";".join(summary.validation_errors),
                        )
                        for index, patch in enumerate(patches, start=1)
                    ],
                    write=write,
                )
            return summary
        if concept_registry_path is not None:
            self._apply_registry_patches(
                patches=patches,
                concept_registry_path=concept_registry_path,
                summary=summary,
                write=write,
            )
        if spec_knowledge_path is not None:
            self._apply_spec_knowledge_patches(
                patches=patches,
                spec_knowledge_path=spec_knowledge_path,
                summary=summary,
                write=write,
            )
        if ast_quality_policy_path is not None:
            self._apply_quality_policy_patches(
                patches=patches,
                ast_quality_policy_path=ast_quality_policy_path,
                summary=summary,
                write=write,
            )
        if templates_path is not None:
            self._apply_template_patches(
                patches=patches,
                templates_path=templates_path,
                summary=summary,
                write=write,
            )
        if document_profile_path is not None:
            self._apply_profile_patches(
                patches=patches,
                document_profile_path=document_profile_path,
                summary=summary,
                write=write,
            )
        if issues_path is not None:
            self._apply_issue_patches(
                patches=patches,
                issues_path=issues_path,
                summary=summary,
                write=write,
            )
        if before_report is not None and after_report is not None:
            summary.rerun_summary = self.build_rerun_summary(before_report, after_report)
        if history_path is not None:
            self._write_history(
                history_path=history_path,
                entries=self._build_history_entries(patches, summary),
                write=write,
            )
        return summary

    def build_rerun_summary(
        self,
        before_report: AstQualityReport,
        after_report: AstQualityReport,
    ) -> dict[str, object]:
        before_gap_findings = len(before_report.gap_findings)
        after_gap_findings = len(after_report.gap_findings)
        before_consistency_findings = len(before_report.consistency_findings)
        after_consistency_findings = len(after_report.consistency_findings)
        before_total_findings = before_gap_findings + before_consistency_findings
        after_total_findings = after_gap_findings + after_consistency_findings
        return {
            "before_gap_findings": before_gap_findings,
            "after_gap_findings": after_gap_findings,
            "before_consistency_findings": before_consistency_findings,
            "after_consistency_findings": after_consistency_findings,
            "before_total_findings": before_total_findings,
            "after_total_findings": after_total_findings,
            "finding_reduction": before_gap_findings - after_gap_findings,
            "consistency_finding_reduction": (
                before_consistency_findings - after_consistency_findings
            ),
            "total_finding_reduction": before_total_findings - after_total_findings,
            "before_finding_counts": self._finding_counts(before_report.gap_findings),
            "after_finding_counts": self._finding_counts(after_report.gap_findings),
            "before_consistency_counts": self._finding_counts(
                before_report.consistency_findings
            ),
            "after_consistency_counts": self._finding_counts(after_report.consistency_findings),
        }

    def _apply_registry_patches(
        self,
        *,
        patches: list[ImprovementPatch],
        concept_registry_path: Path,
        summary: ImprovementApplySummary,
        write: bool,
    ) -> None:
        registry_patches = [
            RegistryPatch(
                patch_id=patch.patch_id,
                action="add_alias",
                concept_id=patch.target_concept_id,
                aliases=[patch.alias] if patch.alias else [],
                reason=patch.reason,
                source_refs=list(patch.related_fragment_ids),
                status="approved",
            )
            for patch in patches
            if patch.action == "add_alias"
        ]
        if not registry_patches:
            return
        registry = self.registry_repository.load(concept_registry_path)
        updated = self.registry_service.apply_patches(registry, registry_patches)
        summary.applied_patch_ids.extend(patch.patch_id for patch in registry_patches)
        if write:
            self.registry_repository.save(concept_registry_path, updated)

    def _apply_spec_knowledge_patches(
        self,
        *,
        patches: list[ImprovementPatch],
        spec_knowledge_path: Path,
        summary: ImprovementApplySummary,
        write: bool,
    ) -> None:
        target_patches = [
            patch
            for patch in patches
            if patch.action in {"add_glossary_node", "add_rationale_node"}
        ]
        if not target_patches:
            return
        nodes = self._load_spec_knowledge_nodes(spec_knowledge_path)
        next_index = self._next_spec_knowledge_index(nodes)
        for patch in target_patches:
            source_text = patch.reason
            payload_text = patch.node_payload.get("text")
            if isinstance(payload_text, str):
                source_text = payload_text
            nodes.append(
                SpecKnowledgeNode(
                    node_id=f"SKN-{next_index:04d}",
                    fragment_id=patch.fragment_id or "UNKNOWN-FRAGMENT",
                    source_text=source_text,
                    kind=cast(SpecKnowledgeKind, patch.node_kind or "note"),
                    status="needs_review",
                    confidence=0.6,
                    structure=dict(patch.node_payload),
                    concept_ids=[patch.target_concept_id] if patch.target_concept_id else [],
                    review_reasons=[patch.reason],
                    needs_review=True,
                )
            )
            summary.applied_patch_ids.append(patch.patch_id)
            next_index += 1
        if write:
            spec_knowledge_path.write_text(
                json.dumps(
                    [item.model_dump(mode="json") for item in nodes],
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )

    def _apply_quality_policy_patches(
        self,
        *,
        patches: list[ImprovementPatch],
        ast_quality_policy_path: Path,
        summary: ImprovementApplySummary,
        write: bool,
    ) -> None:
        suppressions = [
            AstQualitySuppression(
                finding_type=patch.finding_type or "",
                target_concept_id=patch.target_concept_id,
                reason=patch.reason,
            )
            for patch in patches
            if patch.action == "suppress_finding" and patch.finding_type
        ]
        if not suppressions:
            return
        policy = self.engine_policy_repository.load_ast_quality_policy(ast_quality_policy_path)
        existing_keys = {
            (item.finding_type, item.target_concept_id) for item in policy.suppressions
        }
        for suppression in suppressions:
            key = (suppression.finding_type, suppression.target_concept_id)
            if key in existing_keys:
                summary.warnings.append(
                    "duplicate_suppression:"
                    f"{suppression.finding_type}:{suppression.target_concept_id or ''}"
                )
                continue
            policy.suppressions.append(suppression)
            existing_keys.add(key)
        summary.applied_patch_ids.extend(
            patch.patch_id for patch in patches if patch.action == "suppress_finding"
        )
        if write:
            ast_quality_policy_path.write_text(
                json.dumps(policy.model_dump(mode="json"), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

    def _apply_template_patches(
        self,
        *,
        patches: list[ImprovementPatch],
        templates_path: Path,
        summary: ImprovementApplySummary,
        write: bool,
    ) -> None:
        target_patches = [patch for patch in patches if patch.action == "add_template_pattern"]
        if not target_patches:
            return
        templates = self.template_repository.load(templates_path)
        template_by_id = {template.template_id: template for template in templates}
        for patch in target_patches:
            template = template_by_id.get(patch.template_id or "")
            if template is None or not patch.template_pattern:
                summary.skipped_patch_ids.append(patch.patch_id)
                continue
            if any(patch.template_pattern in pattern.examples for pattern in template.patterns):
                summary.warnings.append(f"duplicate_template_pattern:{patch.patch_id}")
                continue
            if template.patterns:
                template.patterns[0].examples.append(patch.template_pattern)
            else:
                template.patterns.append(TemplatePattern(examples=[patch.template_pattern]))
            summary.applied_patch_ids.append(patch.patch_id)
        if write:
            templates_path.write_text(
                json.dumps(
                    [item.model_dump(mode="json") for item in templates],
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )

    def _apply_profile_patches(
        self,
        *,
        patches: list[ImprovementPatch],
        document_profile_path: Path,
        summary: ImprovementApplySummary,
        write: bool,
    ) -> None:
        target_patches = [patch for patch in patches if patch.action == "update_profile_term"]
        if not target_patches:
            return
        profile = self.profile_repository.load_document(document_profile_path)
        updated_profile = profile.model_copy(deep=True)
        self._apply_profile_term_patches(updated_profile, target_patches, summary)
        if write:
            document_profile_path.write_text(
                json.dumps(updated_profile.model_dump(mode="json"), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

    def _apply_profile_term_patches(
        self,
        profile: BaseLayeredProfile,
        patches: list[ImprovementPatch],
        summary: ImprovementApplySummary,
    ) -> None:
        for patch in patches:
            if patch.profile_term_type is None or not patch.profile_term_value:
                summary.skipped_patch_ids.append(patch.patch_id)
                continue
            term_changes = getattr(profile.ai_candidate_review, patch.profile_term_type)
            if patch.profile_term_value in term_changes.add:
                summary.warnings.append(f"duplicate_profile_term:{patch.patch_id}")
                continue
            term_changes.add.append(patch.profile_term_value)
            if patch.profile_term_value in term_changes.remove:
                term_changes.remove = [
                    item for item in term_changes.remove if item != patch.profile_term_value
                ]
            summary.applied_patch_ids.append(patch.patch_id)

    def _apply_issue_patches(
        self,
        *,
        patches: list[ImprovementPatch],
        issues_path: Path,
        summary: ImprovementApplySummary,
        write: bool,
    ) -> None:
        target_patches = [patch for patch in patches if patch.action == "convert_to_issue"]
        if not target_patches:
            return
        issues = self._load_issue_items(issues_path)
        next_index = self._next_issue_index(issues)
        for patch in target_patches:
            if not patch.issue_title or not patch.issue_body:
                summary.skipped_patch_ids.append(patch.patch_id)
                continue
            issue_id = f"IMP-ISSUE-{next_index:04d}"
            issues.append(
                {
                    "issue_id": issue_id,
                    "title": patch.issue_title,
                    "body": patch.issue_body,
                    "source_patch_id": patch.patch_id,
                    "finding_type": patch.finding_type,
                    "related_ast_ids": list(patch.related_ast_ids),
                    "related_fragment_ids": list(patch.related_fragment_ids),
                }
            )
            summary.applied_patch_ids.append(patch.patch_id)
            summary.created_issue_ids.append(issue_id)
            next_index += 1
        if write:
            issues_path.write_text(
                json.dumps(issues, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

    def _finding_counts(self, findings: list[AstQualityFinding]) -> dict[str, int]:
        counts: dict[str, int] = {}
        for finding in findings:
            counts[finding.finding_type] = counts.get(finding.finding_type, 0) + 1
        return dict(sorted(counts.items()))

    def _load_spec_knowledge_nodes(self, path: Path) -> list[SpecKnowledgeNode]:
        data = json.loads(path.read_text(encoding="utf-8"))
        return [SpecKnowledgeNode.model_validate(item) for item in data]

    def _next_spec_knowledge_index(self, nodes: list[SpecKnowledgeNode]) -> int:
        indexes = [
            int(node.node_id.removeprefix("SKN-"))
            for node in nodes
            if node.node_id.startswith("SKN-") and node.node_id.removeprefix("SKN-").isdigit()
        ]
        return max(indexes, default=0) + 1

    def _load_issue_items(self, path: Path) -> list[dict[str, object]]:
        if not path.exists():
            return []
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, list):
            return []
        return [item for item in data if isinstance(item, dict)]

    def _next_issue_index(self, issues: list[dict[str, object]]) -> int:
        indexes: list[int] = []
        for issue in issues:
            issue_id = issue.get("issue_id")
            if not isinstance(issue_id, str):
                continue
            suffix = issue_id.removeprefix("IMP-ISSUE-")
            if suffix.isdigit():
                indexes.append(int(suffix))
        return max(indexes, default=0) + 1

    def _build_history_entries(
        self,
        patches: list[ImprovementPatch],
        summary: ImprovementApplySummary,
    ) -> list[ImprovementHistoryEntry]:
        created_issue_by_patch_id: dict[str, str] = {}
        for patch, issue_id in zip(
            [item for item in patches if item.action == "convert_to_issue"],
            summary.created_issue_ids,
            strict=False,
        ):
            created_issue_by_patch_id[patch.patch_id] = issue_id
        entries: list[ImprovementHistoryEntry] = []
        for index, patch in enumerate(patches, start=1):
            outcome = "warning"
            reason = patch.reason
            if patch.patch_id in summary.applied_patch_ids:
                outcome = "applied"
            elif patch.patch_id in summary.skipped_patch_ids:
                outcome = "skipped"
            warning = next(
                (
                    item
                    for item in summary.warnings
                    if patch.patch_id in item or patch.action in item
                ),
                None,
            )
            if warning is not None:
                outcome = "warning"
                reason = warning
            entries.append(
                self._history_entry(
                    index=index,
                    patch=patch,
                    outcome=outcome,
                    reason=reason,
                    created_issue_id=created_issue_by_patch_id.get(patch.patch_id),
                )
            )
        return entries

    def _history_entry(
        self,
        *,
        index: int,
        patch: ImprovementPatch,
        outcome: str,
        reason: str,
        created_issue_id: str | None = None,
    ) -> ImprovementHistoryEntry:
        return ImprovementHistoryEntry(
            entry_id=f"IH-{index:04d}",
            patch_id=patch.patch_id,
            review_id=patch.review_id,
            action=patch.action,
            target_type=patch.target_type,
            outcome=cast(ImprovementHistoryOutcome, outcome),
            reason=reason,
            finding_type=patch.finding_type,
            target_concept_id=patch.target_concept_id,
            created_issue_id=created_issue_id,
        )

    def _write_history(
        self,
        *,
        history_path: Path,
        entries: list[ImprovementHistoryEntry],
        write: bool,
    ) -> None:
        if not write:
            return
        existing = self._load_history_entries(history_path)
        next_index = len(existing) + 1
        renumbered_entries = [
            entry.model_copy(update={"entry_id": f"IH-{next_index + offset:04d}"})
            for offset, entry in enumerate(entries)
        ]
        history_path.write_text(
            json.dumps(
                [
                    item.model_dump(mode="json")
                    for item in [*existing, *renumbered_entries]
                ],
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

    def _load_history_entries(self, path: Path) -> list[ImprovementHistoryEntry]:
        if not path.exists():
            return []
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, list):
            return []
        return [ImprovementHistoryEntry.model_validate(item) for item in data]
