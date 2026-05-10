import json
from pathlib import Path

from semantic_dsl_lab.repositories.profile_repository import ProfileRepository
from semantic_dsl_lab.services.document_profile_draft_service import (
    DocumentProfileDraftService,
)
from semantic_dsl_lab.services.effective_profile_service import EffectiveProfileService
from semantic_dsl_lab.services.profile_validation_service import ProfileValidationService
from tests.resource_paths import TEST_RESOURCES_DIR


def _write_test_profiles(root: Path) -> tuple[Path, Path]:
    (root / "domains").mkdir(parents=True, exist_ok=True)
    (root / "documents").mkdir(parents=True, exist_ok=True)
    domain_profile_path = root / "domains" / "domain_profile.json"
    document_profile_path = root / "documents" / "document_profile.json"
    domain_profile_path.write_text(
        json.dumps(
            {
                "profile_id": "api_security_domain",
                "profile_type": "domain",
                "extends": "base_profile",
                "rules": [],
                "ai_candidate_review": {
                    "protected_phrases": {
                        "add": ["API 資格情報", "認証資格情報", "personal access token"],
                        "remove": [],
                    },
                    "manual_terms": {
                        "add": ["IAM", "ID"],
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
    document_profile_path.write_text(
        json.dumps(
            {
                "profile_id": "api_security_document",
                "profile_type": "document",
                "extends": "api_security_domain",
                "target_document": "docs/example.md",
                "rules": [],
                "ai_candidate_review": {
                    "protected_phrases": {
                        "add": ["Azure Key Vault", "HashiCorp Vault"],
                        "remove": [],
                    },
                    "context_terms": {
                        "add": ["コード"],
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
    return domain_profile_path, document_profile_path


def test_effective_profile_merges_domain_and_document_terms(tmp_path: Path) -> None:
    profiles_root = tmp_path / "profiles"
    profiles_root.mkdir()
    (profiles_root / "base_profile.json").write_text(
        (TEST_RESOURCES_DIR / "profiles" / "base_profile.json").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    _, document_profile_path = _write_test_profiles(profiles_root)
    repository = ProfileRepository()
    base_profile = repository.load_base(profiles_root / "base_profile.json")

    effective_profile = EffectiveProfileService(repository).resolve(
        base_profile=base_profile,
        profile_path=document_profile_path,
    )

    assert "personal access token" in effective_profile.ai_candidate_review.protected_phrases
    assert "Azure Key Vault" in effective_profile.ai_candidate_review.protected_phrases
    assert "IAM" in effective_profile.ai_candidate_review.manual_terms
    assert "コード" in effective_profile.ai_candidate_review.context_terms
    assert "コード" in effective_profile.ai_candidate_review.contextual_merge_blocklist
    assert effective_profile.source_profile_ids == [
        "base_profile",
        "api_security_domain",
        "api_security_document",
    ]


def test_profile_validation_warns_for_deprecated_blocklist(tmp_path: Path) -> None:
    profiles_root = tmp_path / "profiles"
    profiles_root.mkdir()
    (profiles_root / "base_profile.json").write_text(
        json.dumps(
            {
                "profile_id": "base_profile",
                "profile_type": "base",
                "rules": [],
                "status": "approved",
                "version": "v1",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (profiles_root / "legacy_document_profile.json").write_text(
        json.dumps(
            {
                "profile_id": "legacy_document_profile",
                "profile_type": "document",
                "extends": "base_profile",
                "target_document": "docs/example.md",
                "rules": [],
                "ai_candidate_review": {
                    "contextual_merge_blocklist": ["認証"],
                },
                "status": "draft",
                "version": "v1",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    result = ProfileValidationService().validate_directory(profiles_root)

    assert any("deprecated contextual_merge_blocklist" in item.message for item in result.warnings)


def test_document_profile_draft_service_extracts_minimum_terms(tmp_path: Path) -> None:
    output_path = tmp_path / "document_profile.draft.json"
    source_text = (
        "Azure Key Vault や HashiCorp Vault に資格情報を格納します。"
        "GitHub Actions ワークフローでは `GITHUB_TOKEN` を使用します。"
        "IAM (ID とアクセス管理) でアクセスを管理します。"
    )
    profiles_root = tmp_path / "profiles"
    domain_profile_path, _ = _write_test_profiles(profiles_root)
    (profiles_root / "base_profile.json").write_text(
        (TEST_RESOURCES_DIR / "profiles" / "base_profile.json").read_text(encoding="utf-8"),
        encoding="utf-8",
    )

    generated_profile, suggestions = DocumentProfileDraftService().bootstrap_profile(
        source_ref="docs/example.md",
        source_text=source_text,
        domain_profile_path=domain_profile_path,
        output_path=output_path,
    )

    assert generated_profile.profile_type == "generated"
    assert "Azure Key Vault" in suggestions.protected_phrases
    assert "HashiCorp Vault" in suggestions.protected_phrases
    assert "GITHUB_TOKEN" in suggestions.protected_phrases
    assert "使用" in suggestions.context_terms
    assert "IAM" in suggestions.manual_terms
    assert output_path.exists()


def test_profile_validation_errors_and_warnings_for_role_and_extends_issues(
    tmp_path: Path,
) -> None:
    profiles_root = tmp_path / "profiles"
    (profiles_root / "documents").mkdir(parents=True)
    (profiles_root / "generated").mkdir(parents=True)
    (profiles_root / "domains").mkdir(parents=True)
    (profiles_root / "base_profile.json").write_text(
        json.dumps(
            {
                "profile_id": "base_profile",
                "profile_type": "base",
                "rules": [],
                "status": "approved",
                "version": "v1",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (profiles_root / "documents" / "dup.json").write_text(
        json.dumps(
            {
                "profile_id": "shared_profile",
                "profile_type": "document",
                "extends": "missing_parent",
                "rules": [],
                "status": "draft",
                "version": "v1",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (profiles_root / "generated" / "dup.draft.json").write_text(
        json.dumps(
            {
                "profile_id": "shared_profile",
                "profile_type": "generated",
                "extends": "base_profile",
                "target_document": "docs/example.md",
                "rules": [],
                "status": "approved",
                "version": "v1",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (profiles_root / "domains" / "bad_domain.json").write_text(
        json.dumps(
            {
                "profile_id": "bad_domain",
                "profile_type": "domain",
                "extends": "base_profile",
                "target_document": "docs/should-not-exist.md",
                "rules": [],
                "status": "approved",
                "version": "v1",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    result = ProfileValidationService().validate_directory(profiles_root)
    error_messages = [item.message for item in result.errors]
    warning_messages = [item.message for item in result.warnings]

    assert any("duplicate profile_id found" in message for message in error_messages)
    assert any("extends target does not exist" in message for message in error_messages)
    assert any(
        "document/generated profile must declare target_document" in message
        for message in error_messages
    )
    assert any(
        "domain profile must not have target_document" in message
        for message in error_messages
    )
    assert any(
        "generated and document profiles share the same profile_id" in message
        for message in error_messages
    )
    assert any("generated profile should stay draft" in message for message in warning_messages)
    assert any("document profile is still draft" in message for message in warning_messages)


def test_profile_validation_errors_for_cyclic_extends(tmp_path: Path) -> None:
    profiles_root = tmp_path / "profiles"
    profiles_root.mkdir()
    (profiles_root / "base_profile.json").write_text(
        json.dumps(
            {
                "profile_id": "base_profile",
                "profile_type": "base",
                "rules": [],
                "status": "approved",
                "version": "v1",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (profiles_root / "domain_a.json").write_text(
        json.dumps(
            {
                "profile_id": "domain_a",
                "profile_type": "domain",
                "extends": "domain_b",
                "rules": [],
                "status": "approved",
                "version": "v1",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (profiles_root / "domain_b.json").write_text(
        json.dumps(
            {
                "profile_id": "domain_b",
                "profile_type": "domain",
                "extends": "domain_a",
                "rules": [],
                "status": "approved",
                "version": "v1",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    result = ProfileValidationService().validate_directory(profiles_root)

    assert any("cyclic extends detected" in item.message for item in result.errors)
