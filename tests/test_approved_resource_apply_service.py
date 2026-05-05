import hashlib
import json
from pathlib import Path

import pytest

from semantic_dsl_lab.interfaces.cli.main import main
from semantic_dsl_lab.services.approved_resource_apply_service import (
    ApprovedResourceApplyService,
)


def _write_resource_files(base_dir: Path) -> tuple[Path, Path, Path, Path]:
    concepts_path = base_dir / "concepts.json"
    results_path = base_dir / "results.json"
    templates_path = base_dir / "templates.json"
    profile_path = base_dir / "document_profile.json"
    concepts_path.write_text(
        json.dumps(
            [
                {
                    "concept_id": "C_EXISTING",
                    "type": "entity",
                    "canonical_name": "existing",
                    "aliases": ["existing"],
                }
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    results_path.write_text("[]", encoding="utf-8")
    templates_path.write_text("[]", encoding="utf-8")
    profile_path.write_text(
        json.dumps(
            {
                "profile_id": "DOC-001",
                "profile_type": "document",
                "extends": "BASE-001",
                "rules": [],
                "status": "approved",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return concepts_path, results_path, templates_path, profile_path


def _write_bootstrap_dir(bootstrap_dir: Path) -> None:
    bootstrap_dir.mkdir(parents=True, exist_ok=True)
    (bootstrap_dir / "concept_candidates.json").write_text(
        json.dumps(
            [
                {
                    "candidate_id": "CC-001",
                    "surface": "vault",
                    "suggested_concept_id": "C_VAULT",
                    "suggested_type": "entity",
                    "aliases": ["Vault"],
                    "source_fragment_ids": ["AF-001"],
                    "source_block_ids": ["B-001"],
                    "evidence": ["AF-001:vault を保管してください。"],
                    "review_priority": 72,
                    "status": "approved",
                },
                {
                    "candidate_id": "CC-002",
                    "surface": "token",
                    "suggested_concept_id": "C_TOKEN",
                    "suggested_type": "entity",
                    "aliases": ["Token"],
                    "source_fragment_ids": ["AF-002"],
                    "source_block_ids": ["B-002"],
                    "evidence": ["AF-002:token を共有しないでください。"],
                    "review_priority": 55,
                    "status": "candidate",
                },
                {
                    "candidate_id": "CC-003",
                    "surface": "existing duplicate",
                    "suggested_concept_id": "C_EXISTING",
                    "suggested_type": "entity",
                    "aliases": [],
                    "source_fragment_ids": ["AF-003"],
                    "source_block_ids": ["B-003"],
                    "evidence": ["AF-003:existing"],
                    "review_priority": 60,
                    "status": "approved",
                },
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (bootstrap_dir / "result_candidates.json").write_text(
        json.dumps(
            [
                {
                    "candidate_id": "RC-001",
                    "surface": "revoked",
                    "suggested_result_id": "RESULT_REVOKED",
                    "aliases": ["取り消された"],
                    "source_fragment_ids": ["AF-004"],
                    "source_block_ids": ["B-004"],
                    "evidence": ["AF-004:取り消された"],
                    "review_priority": 50,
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
                    "suggested_template_id": "T_DRAFT_001",
                    "suggested_output_op": "SHALL",
                    "required_slots": ["action", "object"],
                    "source_fragment_ids": ["AF-005"],
                    "evidence": ["AF-005:vault を保管してください。"],
                    "review_priority": 48,
                    "status": "approved",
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
                    "pattern": ".+してください",
                    "effect": "mark_as_instruction",
                    "target_layer": "analysis_fragment",
                    "source_fragment_ids": ["AF-006"],
                    "evidence": ["AF-006:vault を保管してください。"],
                    "review_priority": 44,
                    "status": "approved",
                }
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


def _write_profile_draft(bootstrap_dir: Path, *, status: str = "approved") -> None:
    (bootstrap_dir / "document_profile.draft.json").write_text(
        json.dumps(
            {
                "profile_id": "DOC-001",
                "profile_type": "generated",
                "extends": "BASE-001",
                "target_document": "docs/example.md",
                "rules": [],
                "ai_candidate_review": {
                    "protected_phrases": {
                        "add": ["HashiCorp Vault"],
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
                "status": status,
                "version": "v1"
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


def test_apply_approved_only_applies_approved_candidates(tmp_path: Path) -> None:
    bootstrap_dir = tmp_path / "bootstrap"
    _write_bootstrap_dir(bootstrap_dir)
    concepts_path, results_path, templates_path, profile_path = _write_resource_files(tmp_path)

    result = ApprovedResourceApplyService().apply(
        bootstrap_dir=bootstrap_dir,
        concepts_path=concepts_path,
        results_path=results_path,
        templates_path=templates_path,
        document_profile_path=profile_path,
    )

    assert result.dry_run
    assert result.applied_concepts == ["C_VAULT"]
    assert "concept:CC-002:status=candidate" in result.skipped
    assert "concept:CC-003:existing_id=C_EXISTING" in result.conflicts
    assert result.applied_results == ["RESULT_REVOKED"]
    assert result.applied_templates == ["T_DRAFT_001"]
    assert result.applied_profile_rules == ["PC-001"]


def test_apply_approved_dry_run_does_not_modify_files(tmp_path: Path) -> None:
    bootstrap_dir = tmp_path / "bootstrap"
    _write_bootstrap_dir(bootstrap_dir)
    concepts_path, results_path, templates_path, profile_path = _write_resource_files(tmp_path)
    before_hashes = {
        path: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in (concepts_path, results_path, templates_path, profile_path)
    }

    ApprovedResourceApplyService().apply(
        bootstrap_dir=bootstrap_dir,
        concepts_path=concepts_path,
        results_path=results_path,
        templates_path=templates_path,
        document_profile_path=profile_path,
    )

    after_hashes = {
        path: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in (concepts_path, results_path, templates_path, profile_path)
    }
    assert before_hashes == after_hashes


def test_apply_approved_write_updates_resource_files(tmp_path: Path) -> None:
    bootstrap_dir = tmp_path / "bootstrap"
    _write_bootstrap_dir(bootstrap_dir)
    concepts_path, results_path, templates_path, profile_path = _write_resource_files(tmp_path)

    result = ApprovedResourceApplyService().apply(
        bootstrap_dir=bootstrap_dir,
        concepts_path=concepts_path,
        results_path=results_path,
        templates_path=templates_path,
        document_profile_path=profile_path,
        write=True,
    )

    concepts = json.loads(concepts_path.read_text(encoding="utf-8"))
    results = json.loads(results_path.read_text(encoding="utf-8"))
    templates = json.loads(templates_path.read_text(encoding="utf-8"))
    profile = json.loads(profile_path.read_text(encoding="utf-8"))

    assert not result.dry_run
    assert any(item["concept_id"] == "C_VAULT" for item in concepts)
    assert all(item["concept_id"] != "C_TOKEN" for item in concepts)
    assert any(item["result_id"] == "RESULT_REVOKED" for item in results)
    assert any(item["template_id"] == "T_DRAFT_001" for item in templates)
    assert any(rule["rule_id"] == "PC-001" for rule in profile["rules"])


def test_apply_approved_write_updates_profile_term_settings_from_profile_draft(
    tmp_path: Path,
) -> None:
    bootstrap_dir = tmp_path / "bootstrap"
    _write_bootstrap_dir(bootstrap_dir)
    _write_profile_draft(bootstrap_dir, status="approved")
    concepts_path, results_path, templates_path, profile_path = _write_resource_files(tmp_path)

    result = ApprovedResourceApplyService().apply(
        bootstrap_dir=bootstrap_dir,
        concepts_path=concepts_path,
        results_path=results_path,
        templates_path=templates_path,
        document_profile_path=profile_path,
        write=True,
    )

    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    assert result.applied_profile_term_settings == ["DOC-001:term_settings"]
    assert "HashiCorp Vault" in profile["ai_candidate_review"]["protected_phrases"]["add"]
    assert "コード" in profile["ai_candidate_review"]["context_terms"]["add"]
    assert "IAM" in profile["ai_candidate_review"]["manual_terms"]["add"]


def test_cli_apply_approved_defaults_to_dry_run(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    bootstrap_dir = tmp_path / "bootstrap"
    _write_bootstrap_dir(bootstrap_dir)
    concepts_path, results_path, templates_path, profile_path = _write_resource_files(tmp_path)

    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "apply-approved",
            "--bootstrap-dir",
            str(bootstrap_dir),
            "--concepts",
            str(concepts_path),
            "--results",
            str(results_path),
            "--templates",
            str(templates_path),
            "--document-profile",
            str(profile_path),
        ],
    )

    main()

    captured = capsys.readouterr()
    assert "Apply approved result:" in captured.out
    assert "- dry_run: True" in captured.out
