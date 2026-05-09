import json
from pathlib import Path

import pytest

from semantic_dsl_lab.interfaces.cli.main import main
from semantic_dsl_lab.models.bootstrap import (
    AICandidateSuggestion,
    AICandidateSuggestionBatch,
    ConceptCandidate,
)
from semantic_dsl_lab.models.candidate_graph import CandidateGraph, CandidateNode, ResolvedSlot
from semantic_dsl_lab.models.concept_registry import (
    ConceptRegistry,
    RegistryConcept,
    RegistryMergeBlock,
    RegistryRelation,
)
from semantic_dsl_lab.models.registry_patch import RegistryPatch
from semantic_dsl_lab.services.concept_registry_resolver import ConceptRegistryResolver
from semantic_dsl_lab.services.concept_registry_service import ConceptRegistryService
from semantic_dsl_lab.services.registry_patch_generator_service import (
    RegistryPatchGeneratorService,
)


def _registry() -> ConceptRegistry:
    return ConceptRegistry(
        registry_id="api_security_concept_registry",
        version="2026-05-01",
        concepts=[
            RegistryConcept(
                concept_id="C_CREDENTIAL",
                canonical_name="認証資格情報",
                type="entity",
                aliases=["credential", "credentials", "API 資格情報"],
                updated_at="2026-05-01",
            ),
            RegistryConcept(
                concept_id="C_AZURE_KEY_VAULT",
                canonical_name="Azure Key Vault",
                type="entity",
                aliases=[],
                updated_at="2026-05-01",
            ),
            RegistryConcept(
                concept_id="C_HASHICORP_VAULT",
                canonical_name="HashiCorp Vault",
                type="entity",
                aliases=[],
                updated_at="2026-05-01",
            ),
        ],
        relations=[
            RegistryRelation(
                left_concept_id="C_AZURE_KEY_VAULT",
                right_concept_id="C_HASHICORP_VAULT",
                relation_type="not_alias",
                reason="different_vendor_product",
            )
        ],
    )


def _registry_without_hashicorp() -> ConceptRegistry:
    registry = _registry().model_copy(deep=True)
    registry.concepts = [
        concept
        for concept in registry.concepts
        if concept.concept_id != "C_HASHICORP_VAULT"
    ]
    registry.relations = []
    registry.merge_blocks = []
    return registry


def test_registry_patch_generator_creates_concept_when_missing() -> None:
    registry = ConceptRegistry(registry_id="new", version="2026-05-01")
    patches = RegistryPatchGeneratorService().generate(
        [
            AICandidateSuggestionBatch(
                batch_id="B-001",
                input_id="I-001",
                suggestions=[
                    AICandidateSuggestion(
                        suggestion_id="S-001",
                        suggestion_type="concept_alias",
                        representative_concept_id="C_CREDENTIAL",
                        canonical_name="認証資格情報",
                        type="entity",
                        aliases=["API 資格情報", "credential"],
                        source_candidate_ids=["CC-001"],
                        evidence=["docs/api-security.md"],
                        confidence=0.98,
                        status="approved",
                    )
                ],
            )
        ],
        registry,
    )

    assert len(patches) == 1
    assert patches[0].action == "create_concept"
    assert patches[0].concept_id == "C_CREDENTIAL"


def test_registry_patch_generator_adds_alias_when_concept_exists() -> None:
    patches = RegistryPatchGeneratorService().generate(
        [
            AICandidateSuggestionBatch(
                batch_id="B-001",
                input_id="I-001",
                suggestions=[
                    AICandidateSuggestion(
                        suggestion_id="S-001",
                        suggestion_type="concept_group",
                        representative_concept_id="C_CREDENTIAL",
                        canonical_name="認証資格情報",
                        type="entity",
                        aliases=["API認証情報"],
                        source_candidate_ids=["CC-001"],
                        evidence=["docs/api-security.md"],
                        confidence=0.98,
                        status="approved",
                    )
                ],
            )
        ],
        _registry(),
    )

    assert len(patches) == 1
    assert patches[0].action == "add_alias"
    assert patches[0].concept_id == "C_CREDENTIAL"
    assert patches[0].aliases == ["API認証情報"]


def test_registry_service_applies_patch_and_validates_registry() -> None:
    service = ConceptRegistryService()
    registry = service.apply_patches(
        _registry(),
        [
            RegistryPatch(
                patch_id="CRP-0001",
                action="add_alias",
                concept_id="C_CREDENTIAL",
                aliases=["API 資格情報"],
            )
        ],
        applied_on="2026-05-02",
    )

    credential = next(
        concept for concept in registry.concepts if concept.concept_id == "C_CREDENTIAL"
    )
    assert "API 資格情報" in credential.aliases
    assert service.validate_registry(registry) == []


def test_registry_patch_generator_creates_separate_concept_and_relation_for_split() -> None:
    patches = RegistryPatchGeneratorService().generate(
        [
            AICandidateSuggestionBatch(
                batch_id="B-001",
                input_id="I-001",
                suggestions=[
                    AICandidateSuggestion(
                        suggestion_id="S-001",
                        suggestion_type="concept_split",
                        representative_concept_id="C_CREDENTIAL",
                        canonical_name="認証資格情報",
                        type="entity",
                        aliases=["credential"],
                        source_candidate_ids=["CC-001"],
                        merge_candidate_ids=[],
                        merge_candidates=[],
                        separate_candidate_ids=["CC-002"],
                        separate_candidates=["personal access token"],
                        review_notes=["下位概念なので分離する。"],
                        evidence=["candidate_relation=child"],
                        confidence=0.95,
                        status="approved",
                    )
                ],
            )
        ],
        _registry(),
        concept_candidates=[
            ConceptCandidate(
                candidate_id="CC-002",
                surface="personal access token",
                suggested_concept_id="C_PAT",
                suggested_type="entity",
                parent_candidate_id="CC-001",
                evidence=["AF-002:personal access token"],
            )
        ],
    )

    assert [patch.action for patch in patches] == ["create_concept", "add_relation"]
    assert patches[0].concept_id == "C_PAT"
    assert patches[1].relation_type == "parent_child"
    assert patches[1].right_concept_id == "C_PAT"


def test_registry_patch_generator_creates_not_alias_and_merge_block_for_product_conflict() -> None:
    patches = RegistryPatchGeneratorService().generate(
        [
            AICandidateSuggestionBatch(
                batch_id="B-001",
                input_id="I-001",
                suggestions=[
                    AICandidateSuggestion(
                        suggestion_id="S-001",
                        suggestion_type="needs_human_review",
                        representative_concept_id="C_AZURE_KEY_VAULT",
                        canonical_name="Azure Key Vault",
                        type="entity",
                        aliases=[],
                        source_candidate_ids=["CC-001"],
                        merge_candidate_ids=[],
                        merge_candidates=[],
                        separate_candidate_ids=["CC-002"],
                        separate_candidates=["HashiCorp Vault"],
                        review_notes=["vendor / product conflict のため同一概念にしない。"],
                        evidence=["vendor_product_conflict"],
                        confidence=0.9,
                        status="approved",
                    )
                ],
            )
        ],
        _registry(),
        concept_candidates=[
            ConceptCandidate(
                candidate_id="CC-002",
                surface="HashiCorp Vault",
                suggested_concept_id="C_HASHICORP_VAULT",
                suggested_type="entity",
                evidence=["AF-002:HashiCorp Vault"],
            )
        ],
    )

    assert [patch.action for patch in patches] == ["add_relation", "add_merge_block"]
    assert patches[0].relation_type == "not_alias"
    assert patches[0].left_concept_id == "C_AZURE_KEY_VAULT"
    assert patches[0].right_concept_id == "C_HASHICORP_VAULT"
    assert patches[1].action == "add_merge_block"


def test_registry_patch_generator_creates_missing_concept_before_product_conflict_patches() -> None:
    patches = RegistryPatchGeneratorService().generate(
        [
            AICandidateSuggestionBatch(
                batch_id="B-001",
                input_id="I-001",
                suggestions=[
                    AICandidateSuggestion(
                        suggestion_id="S-001",
                        suggestion_type="needs_human_review",
                        representative_concept_id="C_AZURE_KEY_VAULT",
                        canonical_name="Azure Key Vault",
                        type="entity",
                        aliases=[],
                        source_candidate_ids=["CC-001"],
                        merge_candidate_ids=[],
                        merge_candidates=[],
                        separate_candidate_ids=["CC-002"],
                        separate_candidates=["HashiCorp Vault"],
                        review_notes=["vendor / product conflict のため同一概念にしない。"],
                        evidence=["vendor_product_conflict"],
                        confidence=0.9,
                        status="approved",
                    )
                ],
            )
        ],
        _registry_without_hashicorp(),
        concept_candidates=[
            ConceptCandidate(
                candidate_id="CC-002",
                surface="HashiCorp Vault",
                suggested_concept_id="C_HASHICORP_VAULT",
                suggested_type="entity",
                evidence=["AF-002:HashiCorp Vault"],
            )
        ],
    )

    assert [patch.action for patch in patches] == [
        "create_concept",
        "add_relation",
        "add_merge_block",
    ]
    assert patches[0].concept_id == "C_HASHICORP_VAULT"
    assert patches[1].right_concept_id == "C_HASHICORP_VAULT"
    assert patches[2].right_concept_id == "C_HASHICORP_VAULT"


def test_validate_registry_reports_unknown_relation_endpoint() -> None:
    registry = _registry_without_hashicorp()
    registry.relations = [
        RegistryRelation(
            left_concept_id="C_AZURE_KEY_VAULT",
            right_concept_id="C_HASHICORP_VAULT",
            relation_type="not_alias",
            reason="different_vendor_product",
        )
    ]

    errors = ConceptRegistryService().validate_registry(registry)

    assert "unknown_relation_endpoint:C_AZURE_KEY_VAULT:C_HASHICORP_VAULT" in errors


def test_validate_registry_reports_unknown_merge_block_endpoint() -> None:
    registry = _registry_without_hashicorp()
    registry.merge_blocks = [
        RegistryMergeBlock(
            left_concept_id="C_AZURE_KEY_VAULT",
            right_concept_id="C_HASHICORP_VAULT",
            reason="different_vendor_product",
        )
    ]

    errors = ConceptRegistryService().validate_registry(registry)

    assert "unknown_merge_block_endpoint:C_AZURE_KEY_VAULT:C_HASHICORP_VAULT" in errors


def test_validate_registry_reports_self_relation() -> None:
    registry = _registry()
    registry.relations = [
        RegistryRelation(
            left_concept_id="C_CREDENTIAL",
            right_concept_id="C_CREDENTIAL",
            relation_type="related",
            reason="invalid",
        )
    ]

    errors = ConceptRegistryService().validate_registry(registry)

    assert "self_relation:C_CREDENTIAL" in errors


def test_validate_registry_reports_self_merge_block() -> None:
    registry = _registry()
    registry.merge_blocks = [
        RegistryMergeBlock(
            left_concept_id="C_CREDENTIAL",
            right_concept_id="C_CREDENTIAL",
            reason="invalid",
        )
    ]

    errors = ConceptRegistryService().validate_registry(registry)

    assert "self_merge_block:C_CREDENTIAL" in errors


def test_validate_registry_accepts_valid_relation_and_merge_block() -> None:
    registry = _registry()
    registry.merge_blocks = [
        RegistryMergeBlock(
            left_concept_id="C_AZURE_KEY_VAULT",
            right_concept_id="C_HASHICORP_VAULT",
            reason="different_vendor_product",
        )
    ]

    errors = ConceptRegistryService().validate_registry(registry)

    assert "unknown_relation_endpoint:C_AZURE_KEY_VAULT:C_HASHICORP_VAULT" not in errors
    assert "unknown_merge_block_endpoint:C_AZURE_KEY_VAULT:C_HASHICORP_VAULT" not in errors
    assert "self_relation:C_AZURE_KEY_VAULT" not in errors
    assert "self_merge_block:C_AZURE_KEY_VAULT" not in errors


def test_registry_resolver_matches_alias_and_document_local_fallback() -> None:
    resolver = ConceptRegistryResolver()
    registry = _registry()
    resolved = resolver.resolve_candidates(
        [
            ConceptCandidate(
                candidate_id="CC-001",
                surface="credentials",
                suggested_concept_id="C_AUTO_CREDENTIALS",
                suggested_type="entity",
            ),
            ConceptCandidate(
                candidate_id="CC-002",
                surface="Granted Scope",
                local_concept_id="DOC_CONCEPT:GRANTED_SCOPE:ABCD1234",
                suggested_concept_id="C_AUTO_GRANTED_SCOPE",
                suggested_type="entity",
            ),
        ],
        registry,
    )

    assert resolved[0].resolved_concept_id == "C_CREDENTIAL"
    assert resolved[0].resolution_reason == "alias_match"
    assert resolved[0].local_concept_id == ""
    assert resolved[1].resolved_concept_id == "DOC_LOCAL:GRANTED_SCOPE:ABCD1234"
    assert resolved[1].local_concept_id == "DOC_CONCEPT:GRANTED_SCOPE:ABCD1234"


def test_registry_resolver_rejects_blocked_merge_candidate() -> None:
    resolver = ConceptRegistryResolver()
    registry = _registry()

    resolved = resolver.resolve_candidate(
        ConceptCandidate(
            candidate_id="CC-003",
            surface="HashiCorp Vault",
            suggested_concept_id="C_AZURE_KEY_VAULT",
            suggested_type="entity",
        ),
        registry,
    )

    assert resolved.blocked_by_merge_guard is True
    assert resolved.resolution_reason == "blocked_by_merge_guard"
    assert resolved.resolved_concept_id.startswith("DOC_LOCAL:")


def test_registry_resolver_rewrites_candidate_graph_slots() -> None:
    registry = _registry()
    graph = CandidateGraph(
        graph_id="CG-001",
        fragment_id="AF-001",
        text="API 資格情報を保護する。",
        nodes=[
            CandidateNode(
                node_id="N-001",
                role="concept",
                surface="API 資格情報",
                concept_id="C_AUTO_API_CREDENTIAL",
            )
        ],
        resolved_slots=[
            ResolvedSlot(name="object", value="C_AUTO_API_CREDENTIAL", source="dictionary"),
        ],
    )

    resolved_graph = ConceptRegistryResolver().resolve_candidate_graph(graph, registry)

    assert resolved_graph.resolved_slots[0].value == "C_CREDENTIAL"
    assert any(
        "concept_registry:alias_match:API 資格情報->C_CREDENTIAL" in ref
        for ref in resolved_graph.resolved_slots[0].evidence_refs
    )


def _write_registry(path: Path) -> None:
    path.write_text(
        json.dumps(_registry().model_dump(mode="json"), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def test_registry_cli_commands_round_trip(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    registry_path = tmp_path / "registry.json"
    suggestions_path = tmp_path / "suggestions.json"
    patch_dir = tmp_path / "patches"
    resolved_path = tmp_path / "resolved.json"
    candidates_path = tmp_path / "candidates.json"
    output_registry_path = tmp_path / "registry.updated.json"
    _write_registry(registry_path)
    suggestions_path.write_text(
        json.dumps(
            [
                {
                    "batch_id": "B-001",
                    "input_id": "I-001",
                    "suggestions": [
                        {
                            "suggestion_id": "S-001",
                            "suggestion_type": "concept_group",
                            "representative_concept_id": "C_CREDENTIAL",
                            "canonical_name": "認証資格情報",
                            "type": "entity",
                            "aliases": ["API認証情報"],
                            "source_candidate_ids": ["CC-001"],
                            "merge_candidate_ids": [],
                            "merge_candidates": [],
                            "separate_candidate_ids": [],
                            "separate_candidates": [],
                            "raw_review_notes": [],
                            "review_notes": [],
                            "evidence": ["docs/api-security.md"],
                            "confidence": 0.98,
                            "status": "approved",
                        }
                    ],
                    "invalid_items": [],
                    "status": "valid",
                }
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    candidates_path.write_text(
        json.dumps(
            [
                {
                    "candidate_id": "CC-001",
                    "surface": "API 資格情報",
                    "suggested_concept_id": "C_AUTO_API_CREDENTIAL",
                    "suggested_type": "entity",
                }
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "generate-registry-patches",
            "--suggestions",
            str(suggestions_path),
            "--registry",
            str(registry_path),
            "--output-dir",
            str(patch_dir),
        ],
    )
    main()
    assert any(path.name.endswith(".json") for path in patch_dir.iterdir())

    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "validate-registry-patches",
            "--registry",
            str(registry_path),
            "--patch-dir",
            str(patch_dir),
        ],
    )
    main()

    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "apply-registry-patches",
            "--registry",
            str(registry_path),
            "--patch-dir",
            str(patch_dir),
            "--output",
            str(output_registry_path),
        ],
    )
    main()
    assert output_registry_path.exists()

    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "resolve-concepts",
            "--candidates",
            str(candidates_path),
            "--registry",
            str(output_registry_path),
            "--output",
            str(resolved_path),
        ],
    )
    main()

    resolved = json.loads(resolved_path.read_text(encoding="utf-8"))
    assert resolved[0]["resolved_concept_id"] == "C_CREDENTIAL"


def test_resolve_concepts_cli_prints_local_concept_id(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    registry_path = tmp_path / "registry.json"
    candidates_path = tmp_path / "candidates.json"
    resolved_path = tmp_path / "resolved.json"
    _write_registry(registry_path)
    candidates_path.write_text(
        json.dumps(
            [
                {
                    "candidate_id": "CC-001",
                    "surface": "Granted Scope",
                    "local_concept_id": "DOC_CONCEPT:GRANTED_SCOPE:ABCD1234",
                    "suggested_concept_id": "C_AUTO_GRANTED_SCOPE",
                    "suggested_type": "entity",
                }
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "resolve-concepts",
            "--candidates",
            str(candidates_path),
            "--registry",
            str(registry_path),
            "--output",
            str(resolved_path),
        ],
    )
    main()

    captured = capsys.readouterr()
    assert "local=DOC_CONCEPT:GRANTED_SCOPE:ABCD1234" in captured.out


def test_registry_cli_generates_product_conflict_patches_with_candidates(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    registry_path = tmp_path / "registry.json"
    suggestions_path = tmp_path / "suggestions.json"
    candidates_path = tmp_path / "candidates.json"
    patch_dir = tmp_path / "patches"
    _write_registry(registry_path)
    suggestions_path.write_text(
        json.dumps(
            [
                {
                    "batch_id": "B-001",
                    "input_id": "I-001",
                    "suggestions": [
                        {
                            "suggestion_id": "S-001",
                            "suggestion_type": "needs_human_review",
                            "representative_concept_id": "C_AZURE_KEY_VAULT",
                            "canonical_name": "Azure Key Vault",
                            "type": "entity",
                            "aliases": [],
                            "source_candidate_ids": ["CC-001"],
                            "merge_candidate_ids": [],
                            "merge_candidates": [],
                            "separate_candidate_ids": ["CC-002"],
                            "separate_candidates": ["HashiCorp Vault"],
                            "raw_review_notes": [],
                            "review_notes": ["vendor / product conflict のため同一概念にしない。"],
                            "evidence": ["vendor_product_conflict"],
                            "confidence": 0.98,
                            "status": "approved",
                        }
                    ],
                    "invalid_items": [],
                    "status": "valid",
                }
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    candidates_path.write_text(
        json.dumps(
            [
                {
                    "candidate_id": "CC-002",
                    "surface": "HashiCorp Vault",
                    "suggested_concept_id": "C_HASHICORP_VAULT",
                    "suggested_type": "entity",
                }
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "generate-registry-patches",
            "--suggestions",
            str(suggestions_path),
            "--registry",
            str(registry_path),
            "--candidates",
            str(candidates_path),
            "--output-dir",
            str(patch_dir),
        ],
    )
    main()

    patch_payloads = [
        json.loads(path.read_text(encoding="utf-8")) for path in sorted(patch_dir.glob("*.json"))
    ]
    assert [item["action"] for item in patch_payloads] == ["add_relation", "add_merge_block"]


def test_registry_cli_generates_valid_product_conflict_patches_for_missing_concept(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    registry_path = tmp_path / "registry.json"
    suggestions_path = tmp_path / "suggestions.json"
    candidates_path = tmp_path / "candidates.json"
    patch_dir = tmp_path / "patches"
    output_registry_path = tmp_path / "registry.updated.json"
    registry_path.write_text(
        json.dumps(
            _registry_without_hashicorp().model_dump(mode="json"),
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    suggestions_path.write_text(
        json.dumps(
            [
                {
                    "batch_id": "B-001",
                    "input_id": "I-001",
                    "suggestions": [
                        {
                            "suggestion_id": "S-001",
                            "suggestion_type": "needs_human_review",
                            "representative_concept_id": "C_AZURE_KEY_VAULT",
                            "canonical_name": "Azure Key Vault",
                            "type": "entity",
                            "aliases": [],
                            "source_candidate_ids": ["CC-001"],
                            "merge_candidate_ids": [],
                            "merge_candidates": [],
                            "separate_candidate_ids": ["CC-002"],
                            "separate_candidates": ["HashiCorp Vault"],
                            "raw_review_notes": [],
                            "review_notes": ["vendor / product conflict のため同一概念にしない。"],
                            "evidence": ["vendor_product_conflict"],
                            "confidence": 0.98,
                            "status": "approved",
                        }
                    ],
                    "invalid_items": [],
                    "status": "valid",
                }
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    candidates_path.write_text(
        json.dumps(
            [
                {
                    "candidate_id": "CC-002",
                    "surface": "HashiCorp Vault",
                    "suggested_concept_id": "C_HASHICORP_VAULT",
                    "suggested_type": "entity"
                }
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "generate-registry-patches",
            "--suggestions",
            str(suggestions_path),
            "--registry",
            str(registry_path),
            "--candidates",
            str(candidates_path),
            "--output-dir",
            str(patch_dir),
        ],
    )
    main()

    patch_payloads = [
        json.loads(path.read_text(encoding="utf-8")) for path in sorted(patch_dir.glob("*.json"))
    ]
    assert [item["action"] for item in patch_payloads] == [
        "create_concept",
        "add_relation",
        "add_merge_block",
    ]

    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "validate-registry-patches",
            "--registry",
            str(registry_path),
            "--patch-dir",
            str(patch_dir),
        ],
    )
    main()

    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "apply-registry-patches",
            "--registry",
            str(registry_path),
            "--patch-dir",
            str(patch_dir),
            "--output",
            str(output_registry_path),
        ],
    )
    main()
    assert output_registry_path.exists()
