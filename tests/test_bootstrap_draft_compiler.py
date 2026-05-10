import hashlib
import json
from pathlib import Path

from semantic_dsl_lab.pipeline.extraction_pipeline import ExtractionPipeline
from semantic_dsl_lab.pipeline.resource_bootstrap_pipeline import ResourceBootstrapPipeline
from semantic_dsl_lab.services.bootstrap_draft_compiler import BootstrapDraftCompiler
from semantic_dsl_lab.services.draft_evaluation_service import DraftEvaluationService
from tests.resource_paths import TEST_RESOURCES_DIR


def _write_document_profile(path: Path) -> None:
    path.write_text(
        json.dumps(
            {
                "profile_id": "document_profile",
                "profile_type": "document",
                "extends": "domain_profile",
                "target_document": "docs/example.md",
                "rules": [],
                "ai_candidate_review": {
                    "protected_phrases": {
                        "add": ["HashiCorp Vault"],
                        "remove": [],
                    },
                    "context_terms": {
                        "add": ["ワークフロー"],
                        "remove": [],
                    },
                },
                "status": "approved",
                "version": "v1",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


def _write_bootstrap_dir(
    bootstrap_dir: Path,
    *,
    concept_status: str = "candidate",
    template_status: str = "candidate",
    profile_status: str = "candidate",
    include_profile_draft: bool = False,
) -> None:
    bootstrap_dir.mkdir(parents=True, exist_ok=True)
    (bootstrap_dir / "concept_candidates.json").write_text(
        json.dumps(
            [
                {
                    "candidate_id": "CC-001",
                    "surface": "token",
                    "suggested_concept_id": "C_TOKEN",
                    "suggested_type": "entity",
                    "aliases": ["tokens", "トークン"],
                    "source_fragment_ids": ["AF-001"],
                    "source_block_ids": ["B-001"],
                    "evidence": ["AF-001:token を共有しないでください。"],
                    "confidence": 0.75,
                    "status": concept_status,
                }
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (bootstrap_dir / "result_candidates.json").write_text("[]", encoding="utf-8")
    (bootstrap_dir / "template_candidates.json").write_text(
        json.dumps(
            [
                {
                    "candidate_id": "TC-001",
                    "pattern_text": "〜しないでください",
                    "suggested_template_id": "T_DRAFT_MUST_NOT_001",
                    "suggested_output_op": "MUST_NOT",
                    "required_slots": ["actor", "action", "object"],
                    "source_fragment_ids": ["AF-001"],
                    "evidence": ["AF-001:token を共有しないでください。"],
                    "confidence": 0.65,
                    "status": template_status,
                }
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (bootstrap_dir / "profile_rule_candidates.json").write_text(
        json.dumps(
            [
                {
                    "candidate_id": "PC-001",
                    "pattern": ".+しないでください",
                    "effect": "mark_as_prohibition",
                    "target_layer": "analysis_fragment",
                    "source_fragment_ids": ["AF-001"],
                    "evidence": ["AF-001:token を共有しないでください。"],
                    "confidence": 0.65,
                    "status": profile_status,
                }
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    if include_profile_draft:
        (bootstrap_dir / "document_profile.draft.json").write_text(
            json.dumps(
                {
                    "profile_id": "generated_profile",
                    "profile_type": "generated",
                    "extends": "domain_profile",
                    "target_document": "docs/example.md",
                    "rules": [],
                    "ai_candidate_review": {
                        "protected_phrases": {
                            "add": ["Azure Key Vault"],
                            "remove": []
                        },
                        "context_terms": {
                            "add": ["コード"],
                            "remove": []
                        },
                        "manual_terms": {
                            "add": ["IAM"],
                            "remove": []
                        }
                    },
                    "status": "draft",
                    "version": "v1"
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )


def test_compile_concept_candidates_generates_merged_concepts_json(tmp_path: Path) -> None:
    bootstrap_dir = tmp_path / "bootstrap"
    _write_bootstrap_dir(bootstrap_dir, concept_status="approved")

    compiled = BootstrapDraftCompiler().compile(
        bootstrap_dir=bootstrap_dir,
        output_dir=tmp_path / "tmp",
    )

    concepts = json.loads(Path(compiled.concepts_path).read_text(encoding="utf-8"))
    token = next(item for item in concepts if item["concept_id"] == "C_TOKEN")
    assert token["canonical_name"] == "token"
    assert token["status"] == "draft"
    assert token["aliases"] == ["token", "tokens", "トークン"]


def test_compile_skips_candidate_status_by_default(tmp_path: Path) -> None:
    bootstrap_dir = tmp_path / "bootstrap"
    _write_bootstrap_dir(bootstrap_dir, concept_status="candidate")

    compiled = BootstrapDraftCompiler().compile(
        bootstrap_dir=bootstrap_dir,
        output_dir=tmp_path / "tmp",
    )

    concepts = json.loads(Path(compiled.concepts_path).read_text(encoding="utf-8"))
    assert all(item["concept_id"] != "C_TOKEN" for item in concepts)


def test_compile_can_include_candidate_status(tmp_path: Path) -> None:
    bootstrap_dir = tmp_path / "bootstrap"
    _write_bootstrap_dir(bootstrap_dir, concept_status="candidate")

    compiled = BootstrapDraftCompiler().compile(
        bootstrap_dir=bootstrap_dir,
        output_dir=tmp_path / "tmp",
        include_candidate_statuses=["approved", "candidate"],
    )

    concepts = json.loads(Path(compiled.concepts_path).read_text(encoding="utf-8"))
    assert any(item["concept_id"] == "C_TOKEN" for item in concepts)


def test_compile_does_not_overwrite_existing_concept_or_template_ids(tmp_path: Path) -> None:
    bootstrap_dir = tmp_path / "bootstrap"
    _write_bootstrap_dir(bootstrap_dir)
    (bootstrap_dir / "concept_candidates.json").write_text(
        json.dumps(
            [
                {
                    "candidate_id": "CC-001",
                    "surface": "改変ログイン",
                    "suggested_concept_id": "C_LOGIN",
                    "suggested_type": "action",
                    "aliases": ["改変"],
                    "source_fragment_ids": ["AF-001"],
                    "source_block_ids": ["B-001"],
                    "evidence": ["AF-001:改変ログイン"],
                    "confidence": 0.9,
                    "status": "approved",
                }
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (bootstrap_dir / "template_candidates.json").write_text(
        json.dumps(
            [
                {
                    "candidate_id": "TC-001",
                    "pattern_text": "〜してください",
                    "suggested_template_id": "T001",
                    "suggested_output_op": "SHALL",
                    "required_slots": ["actor", "action", "object"],
                    "source_fragment_ids": ["AF-001"],
                    "evidence": ["AF-001:〜してください"],
                    "confidence": 0.9,
                    "status": "approved",
                }
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    compiled = BootstrapDraftCompiler().compile(
        bootstrap_dir=bootstrap_dir,
        output_dir=tmp_path / "tmp",
        include_candidate_statuses=["approved"],
        concepts_path=TEST_RESOURCES_DIR / "concepts" / "login_concepts.json",
        templates_path=TEST_RESOURCES_DIR / "templates" / "default_templates.json",
    )

    concepts = json.loads(Path(compiled.concepts_path).read_text(encoding="utf-8"))
    templates = json.loads(Path(compiled.templates_path).read_text(encoding="utf-8"))
    login = next(item for item in concepts if item["concept_id"] == "C_LOGIN")
    template = next(item for item in templates if item["template_id"] == "T001")
    assert login["canonical_name"] == "ログイン"
    assert template["name"] == "N回連続 + 条件 + 義務"


def test_compile_adds_profile_rule_candidate_to_document_profile(tmp_path: Path) -> None:
    bootstrap_dir = tmp_path / "bootstrap"
    _write_bootstrap_dir(bootstrap_dir, profile_status="approved")

    compiled = BootstrapDraftCompiler().compile(
        bootstrap_dir=bootstrap_dir,
        output_dir=tmp_path / "tmp",
    )

    document_profile = json.loads(Path(compiled.document_profile_path).read_text(encoding="utf-8"))
    assert any(rule["rule_id"] == "PC-001" for rule in document_profile["rules"])


def test_compile_merges_document_profile_draft_terms(tmp_path: Path) -> None:
    bootstrap_dir = tmp_path / "bootstrap"
    document_profile_path = tmp_path / "document_profile.json"
    _write_bootstrap_dir(bootstrap_dir, include_profile_draft=True)
    _write_document_profile(document_profile_path)

    compiled = BootstrapDraftCompiler().compile(
        bootstrap_dir=bootstrap_dir,
        output_dir=tmp_path / "tmp",
        document_profile_path=document_profile_path,
    )

    document_profile = json.loads(Path(compiled.document_profile_path).read_text(encoding="utf-8"))
    assert "Azure Key Vault" in document_profile["ai_candidate_review"]["protected_phrases"]["add"]
    assert "コード" in document_profile["ai_candidate_review"]["context_terms"]["add"]
    assert "IAM" in document_profile["ai_candidate_review"]["manual_terms"]["add"]


def test_compile_does_not_modify_approved_resources(tmp_path: Path) -> None:
    bootstrap_dir = tmp_path / "bootstrap"
    _write_bootstrap_dir(bootstrap_dir, concept_status="approved")
    approved_concepts = TEST_RESOURCES_DIR / "concepts" / "login_concepts.json"
    before_hash = hashlib.sha256(approved_concepts.read_bytes()).hexdigest()

    BootstrapDraftCompiler().compile(
        bootstrap_dir=bootstrap_dir,
        output_dir=tmp_path / "tmp",
    )

    after_hash = hashlib.sha256(approved_concepts.read_bytes()).hexdigest()
    assert before_hash == after_hash


def test_evaluate_draft_returns_before_after_counts(tmp_path: Path) -> None:
    bootstrap_dir = tmp_path / "bootstrap"
    source_text = (
        "token を共有しないでください。\n"
        "secret を保護してください。\n"
        "漏えいした場合は token を取り消してください。"
    )
    ResourceBootstrapPipeline().bootstrap(
        source_ref="S1",
        source_text=source_text,
        output_dir=bootstrap_dir,
    )

    result = DraftEvaluationService().evaluate(
        source_ref="S1",
        source_text=source_text,
        bootstrap_dir=bootstrap_dir,
        tmp_resource_dir=tmp_path / "tmp",
        include_candidate_statuses=["approved", "candidate"],
    )

    assert result.before_rules == 0
    assert result.after_rules >= 1
    assert result.after_fallback_queue <= result.before_fallback_queue


def test_extraction_pipeline_runs_with_compiled_temporary_resources(tmp_path: Path) -> None:
    bootstrap_dir = tmp_path / "bootstrap"
    source_text = "token を共有しないでください。"
    ResourceBootstrapPipeline().bootstrap(
        source_ref="S1",
        source_text=source_text,
        output_dir=bootstrap_dir,
    )
    compiled = BootstrapDraftCompiler().compile(
        bootstrap_dir=bootstrap_dir,
        output_dir=tmp_path / "tmp",
        include_candidate_statuses=["approved", "candidate"],
    )

    result = ExtractionPipeline().extract(
        source_ref="S1",
        source_text=source_text,
        concepts_path=Path(compiled.concepts_path),
        results_path=Path(compiled.results_path),
        templates_path=Path(compiled.templates_path),
        document_profile_path=Path(compiled.document_profile_path),
    )

    assert len(result.rules) >= 1
