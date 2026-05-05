import json
from pathlib import Path

import pytest

from semantic_dsl_lab.interfaces.cli.main import main


def _write_domain_profile(path: Path, *, profile_id: str = "domain_profile") -> None:
    path.write_text(
        json.dumps(
            {
                "profile_id": profile_id,
                "profile_type": "domain",
                "extends": "base_profile",
                "rules": [],
                "ai_candidate_review": {
                    "protected_phrases": {
                        "add": ["API 資格情報", "personal access token"],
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


def test_bootstrap_profile_cli_outputs_draft_and_summary(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    output_dir = tmp_path / "profile-bootstrap"
    source_path = tmp_path / "source.md"
    domain_profile_path = tmp_path / "domain_profile.json"
    _write_domain_profile(domain_profile_path)
    source_path.write_text(
        (
            "Azure Key Vault と HashiCorp Vault を使用します。\n"
            "GitHub Actions ワークフローでは `GITHUB_TOKEN` を使います。\n"
            "IAM (ID とアクセス管理) を確認します。"
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "bootstrap-profile",
            str(source_path),
            "--domain-profile",
            str(domain_profile_path),
            "--output-dir",
            str(output_dir),
        ],
    )

    main()

    draft_path = output_dir / "document_profile.draft.json"
    suggestions_path = output_dir / "profile_term_suggestions.json"
    summary_path = output_dir / "profile_bootstrap_summary.json"
    assert draft_path.exists()
    assert suggestions_path.exists()
    assert summary_path.exists()

    draft = json.loads(draft_path.read_text(encoding="utf-8"))
    suggestions = json.loads(suggestions_path.read_text(encoding="utf-8"))
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    assert draft["profile_type"] == "generated"
    assert "Azure Key Vault" in suggestions["protected_phrases"]
    assert "IAM" in suggestions["manual_terms"]
    assert summary["profile_type"] == "generated"
    assert summary["source_profile_ids"] == ["domain_profile", summary["profile_id"]]


def test_validate_profiles_cli_reports_warning(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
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

    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "validate-profiles",
            "--profiles-root",
            str(profiles_root),
        ],
    )

    main()

    captured = capsys.readouterr()
    assert "Profile validation result:" in captured.out
    assert "deprecated contextual_merge_blocklist" in captured.out


def test_promote_profile_terms_cli_dry_run_does_not_modify_target(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    source_profile_path = tmp_path / "source_profile.json"
    target_profile_path = tmp_path / "target_domain_profile.json"
    source_profile_path.write_text(
        json.dumps(
            {
                "profile_id": "source_document_profile",
                "profile_type": "document",
                "extends": "domain_profile",
                "target_document": "docs/example.md",
                "rules": [],
                "ai_candidate_review": {
                    "protected_phrases": {
                        "add": ["HashiCorp Vault", "GITHUB_TOKEN"],
                        "remove": []
                    }
                },
                "status": "draft",
                "version": "v1",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    target_profile_path.write_text(
        json.dumps(
            {
                "profile_id": "domain_profile",
                "profile_type": "domain",
                "extends": "base_profile",
                "rules": [],
                "ai_candidate_review": {
                    "protected_phrases": {
                        "add": ["personal access token"],
                        "remove": []
                    }
                },
                "status": "approved",
                "version": "v1",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    before = target_profile_path.read_text(encoding="utf-8")

    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "promote-profile-terms",
            "--source-profile",
            str(source_profile_path),
            "--target-domain-profile",
            str(target_profile_path),
            "--term-type",
            "protected_phrases",
            "--terms",
            "HashiCorp Vault,GITHUB_TOKEN,missing",
        ],
    )

    main()

    captured = capsys.readouterr()
    summary = json.loads(
        (target_profile_path.parent / "profile_term_promotion_summary.json").read_text(
            encoding="utf-8"
        )
    )
    assert "Profile term promotion result:" in captured.out
    assert "- dry_run: True" in captured.out
    assert "HashiCorp Vault" in captured.out
    assert "missing" in captured.out
    assert target_profile_path.read_text(encoding="utf-8") == before
    assert summary["dry_run"] is True
    assert summary["promoted_terms"] == ["HashiCorp Vault", "GITHUB_TOKEN"]
    assert summary["missing_terms"] == ["missing"]


def test_promote_profile_terms_cli_write_updates_target_profile(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    source_profile_path = tmp_path / "source_profile.json"
    target_profile_path = tmp_path / "target_domain_profile.json"
    source_profile_path.write_text(
        json.dumps(
            {
                "profile_id": "source_document_profile",
                "profile_type": "document",
                "extends": "domain_profile",
                "target_document": "docs/example.md",
                "rules": [],
                "ai_candidate_review": {
                    "manual_terms": {
                        "add": ["IAM", "ID"],
                        "remove": []
                    }
                },
                "status": "approved",
                "version": "v1",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    target_profile_path.write_text(
        json.dumps(
            {
                "profile_id": "domain_profile",
                "profile_type": "domain",
                "extends": "base_profile",
                "rules": [],
                "ai_candidate_review": {
                    "manual_terms": {
                        "add": ["TOKEN"],
                        "remove": []
                    }
                },
                "status": "approved",
                "version": "v1",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "promote-profile-terms",
            "--source-profile",
            str(source_profile_path),
            "--target-domain-profile",
            str(target_profile_path),
            "--term-type",
            "manual_terms",
            "--terms",
            "IAM,ID",
            "--write",
        ],
    )

    main()

    target_profile = json.loads(target_profile_path.read_text(encoding="utf-8"))
    assert target_profile["ai_candidate_review"]["manual_terms"]["add"] == [
        "TOKEN",
        "IAM",
        "ID",
    ]


def test_promote_profile_terms_cli_warns_for_non_document_source(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    source_profile_path = tmp_path / "source_domain_profile.json"
    target_profile_path = tmp_path / "target_domain_profile.json"
    output_dir = tmp_path / "promotion"
    source_profile_path.write_text(
        json.dumps(
            {
                "profile_id": "source_domain",
                "profile_type": "domain",
                "extends": "base_profile",
                "rules": [],
                "ai_candidate_review": {
                    "context_terms": {
                        "add": ["コード"],
                        "remove": []
                    }
                },
                "status": "approved",
                "version": "v1",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    target_profile_path.write_text(
        json.dumps(
            {
                "profile_id": "target_domain",
                "profile_type": "domain",
                "extends": "base_profile",
                "rules": [],
                "status": "approved",
                "version": "v1",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "promote-profile-terms",
            "--source-profile",
            str(source_profile_path),
            "--target-domain-profile",
            str(target_profile_path),
            "--term-type",
            "context_terms",
            "--terms",
            "コード",
            "--output-dir",
            str(output_dir),
        ],
    )

    main()

    summary = json.loads(
        (output_dir / "profile_term_promotion_summary.json").read_text(encoding="utf-8")
    )
    assert summary["warnings"] == [
        "source profile should usually be document/generated for term promotion"
    ]


def test_promote_profile_terms_cli_errors_for_non_domain_target(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    source_profile_path = tmp_path / "source_document_profile.json"
    target_profile_path = tmp_path / "target_document_profile.json"
    source_profile_path.write_text(
        json.dumps(
            {
                "profile_id": "source_document",
                "profile_type": "document",
                "extends": "base_profile",
                "target_document": "docs/source.md",
                "rules": [],
                "ai_candidate_review": {
                    "protected_phrases": {
                        "add": ["HashiCorp Vault"],
                        "remove": [],
                    }
                },
                "status": "approved",
                "version": "v1",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    target_profile_path.write_text(
        json.dumps(
            {
                "profile_id": "target_document",
                "profile_type": "document",
                "extends": "base_profile",
                "target_document": "docs/target.md",
                "rules": [],
                "status": "approved",
                "version": "v1",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "promote-profile-terms",
            "--source-profile",
            str(source_profile_path),
            "--target-domain-profile",
            str(target_profile_path),
            "--term-type",
            "protected_phrases",
            "--terms",
            "HashiCorp Vault",
        ],
    )

    with pytest.raises(SystemExit, match="--target-domain-profile must point to a domain profile"):
        main()
