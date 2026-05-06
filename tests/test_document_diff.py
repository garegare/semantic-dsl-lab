import json
import sys
from pathlib import Path
from typing import cast

import pytest

from semantic_dsl_lab.interfaces.cli.main import main
from semantic_dsl_lab.models.ast import AstModifier, AstNode, MustNotNode
from semantic_dsl_lab.models.diff import FragmentDiff
from semantic_dsl_lab.models.fragment import AnalysisFragment
from semantic_dsl_lab.models.rule import Rule
from semantic_dsl_lab.services.ast_diff_service import AstDiffService
from semantic_dsl_lab.services.ast_metadata_service import AstMetadataService
from semantic_dsl_lab.services.fragment_diff_service import FragmentDiffService
from semantic_dsl_lab.services.fragment_identity_service import FragmentIdentityService
from semantic_dsl_lab.services.rule_service import RuleService


def _make_fragment(
    fragment_id: str,
    text: str,
    heading_path: list[str] | None = None,
    sequence: int = 1,
) -> AnalysisFragment:
    identity = FragmentIdentityService()
    heading_path = heading_path or []
    fragment = AnalysisFragment(
        fragment_id=fragment_id,
        source_ref="S1",
        text=text,
        sequence=sequence,
        raw_fragment_ids=[],
        source_block_ids=[],
        heading_path=heading_path,
        content_key=identity.build_content_key(text),
        location_key=identity.build_location_key(heading_path, sequence),
        source_fingerprint=identity.build_source_fingerprint(text),
    )
    fragment.fragment_key = identity.build_fragment_key(
        fragment.fragment_kind,
        fragment.content_key,
    )
    return fragment


def _make_rule(
    rule_id: str,
    fragment: AnalysisFragment,
    *,
    actor: str = "C_USER",
    action: str = "C_SHARE",
    object_id: str = "C_CREDENTIAL",
) -> tuple[AstNode, Rule]:
    ast: AstNode = MustNotNode(op="MUST_NOT", actor=actor, action=action, object=object_id)
    ast = AstMetadataService.assign_metadata(ast, fragment)
    rule = RuleService().create(
        rule_id=rule_id,
        source_ref=fragment.source_ref,
        source_text=fragment.text,
        fragment_id=fragment.fragment_id,
        ast=ast,
        confidence=0.95,
        unresolved=[],
    )
    return ast, rule


def test_fragment_metadata_source_fingerprint_is_stable_for_same_text() -> None:
    identity = FragmentIdentityService()

    text = "認証資格情報を共有しないでください。"

    assert identity.build_source_fingerprint(text) == identity.build_source_fingerprint(text)


def test_fragment_metadata_heading_path_does_not_change_source_fingerprint() -> None:
    old_fragment = _make_fragment(
        "AF-001",
        "認証資格情報を共有しないでください。",
        ["第1章", "認証"],
    )
    new_fragment = _make_fragment(
        "AF-002",
        "認証資格情報を共有しないでください。",
        ["第3章", "セキュリティ"],
    )

    assert old_fragment.source_fingerprint == new_fragment.source_fingerprint
    assert old_fragment.location_key != new_fragment.location_key


def test_fragment_metadata_fragment_key_is_regeneratable() -> None:
    identity = FragmentIdentityService()
    fragment = _make_fragment("AF-001", "認証資格情報を共有しないでください。")

    assert fragment.content_key == identity.build_content_key(fragment.text)
    assert fragment.fragment_key == identity.build_fragment_key(
        fragment.fragment_kind,
        fragment.content_key,
    )


def test_ast_metadata_same_structure_has_same_ast_key() -> None:
    left_fragment = _make_fragment("AF-001", "資格情報を共有しないでください。")
    right_fragment = _make_fragment("AF-002", "認証資格情報を共有しないでください。")

    left_ast, _ = _make_rule("R-001", left_fragment)
    right_ast, _ = _make_rule("R-002", right_fragment)

    assert left_ast.ast_key == right_ast.ast_key


def test_ast_metadata_object_change_updates_ast_key() -> None:
    old_fragment = _make_fragment("AF-001", "認証資格情報を共有しないでください。")
    new_fragment = _make_fragment("AF-002", "トークンを共有しないでください。")

    old_ast, _ = _make_rule("R-001", old_fragment, object_id="C_CREDENTIAL")
    new_ast, _ = _make_rule("R-002", new_fragment, object_id="C_TOKEN")

    assert old_ast.ast_key != new_ast.ast_key


def test_ast_metadata_modifier_source_text_variation_keeps_ast_key() -> None:
    left_fragment = _make_fragment("AF-001", "コードで資格情報を使用すること。")
    right_fragment = _make_fragment("AF-002", "コードを使って資格情報を使用すること。")

    left_ast, _ = _make_rule("R-001", left_fragment, action="C_USE")
    right_ast, _ = _make_rule("R-002", right_fragment, action="C_USE")
    left_ast = cast(MustNotNode, left_ast)
    right_ast = cast(MustNotNode, right_ast)
    left_ast.modifiers = [AstModifier(kind="medium", value="C_CODE", source_text="コードで")]
    right_ast.modifiers = [AstModifier(kind="medium", value="C_CODE", source_text="コードを使って")]
    left_ast = AstMetadataService.assign_metadata(left_ast, left_fragment)
    right_ast = AstMetadataService.assign_metadata(right_ast, right_fragment)

    assert left_ast.ast_key == right_ast.ast_key


def test_ast_metadata_modifier_value_change_updates_ast_key() -> None:
    old_fragment = _make_fragment("AF-001", "コードで資格情報を使用すること。")
    new_fragment = _make_fragment("AF-002", "API経由で資格情報を使用すること。")

    old_ast, _ = _make_rule("R-001", old_fragment, action="C_USE")
    new_ast, _ = _make_rule("R-002", new_fragment, action="C_USE")
    old_ast = cast(MustNotNode, old_ast)
    new_ast = cast(MustNotNode, new_ast)
    old_ast.modifiers = [AstModifier(kind="medium", value="C_CODE", source_text="コードで")]
    new_ast.modifiers = [AstModifier(kind="via", value="C_API", source_text="API経由で")]
    old_ast = AstMetadataService.assign_metadata(old_ast, old_fragment)
    new_ast = AstMetadataService.assign_metadata(new_ast, new_fragment)

    assert old_ast.ast_key != new_ast.ast_key


def test_ast_metadata_keeps_source_fragment_id() -> None:
    fragment = _make_fragment("AF-001", "認証資格情報を共有しないでください。")
    ast, rule = _make_rule("R-001", fragment)

    assert ast.provenance.source_fragment_id == "AF-001"
    assert ast.provenance.source_fragment_key == fragment.fragment_key
    assert rule.fragment_key == fragment.fragment_key


def test_fragment_diff_service_detects_unchanged_and_moved() -> None:
    unchanged_old = _make_fragment(
        "AF-001",
        "ログイン失敗が5回連続した場合、",
        ["認証"],
        sequence=1,
    )
    unchanged_new = _make_fragment(
        "AF-002",
        "ログイン失敗が5回連続した場合、",
        ["認証"],
        sequence=1,
    )
    moved_old = _make_fragment(
        "AF-003",
        "認証資格情報を共有しないでください。",
        ["第1章", "認証"],
        sequence=2,
    )
    moved_new = _make_fragment(
        "AF-004",
        "認証資格情報を共有しないでください。",
        ["第3章", "セキュリティ"],
        sequence=2,
    )

    diffs = FragmentDiffService().compare(
        [unchanged_old, moved_old],
        [unchanged_new, moved_new],
    )
    diff_types = {diff.old_fragment_id or diff.new_fragment_id: diff.diff_type for diff in diffs}

    assert diff_types["AF-001"] == "unchanged"
    assert diff_types["AF-003"] == "heading_changed"


def test_fragment_diff_service_detects_text_change_added_and_removed() -> None:
    old_fragment = _make_fragment("AF-001", "資格情報を共有しないでください。")
    new_fragment = _make_fragment("AF-002", "認証資格情報を共有しないでください。")
    removed_fragment = _make_fragment("AF-003", "削除される仕様です。")
    added_fragment = _make_fragment("AF-004", "新しい仕様です。")

    diffs = FragmentDiffService().compare(
        [old_fragment, removed_fragment],
        [new_fragment, added_fragment],
    )

    assert any(diff.diff_type == "text_changed" for diff in diffs)
    assert any(diff.diff_type == "removed" for diff in diffs)
    assert any(diff.diff_type == "added" for diff in diffs)


def test_ast_diff_service_treats_heading_move_as_unchanged() -> None:
    old_fragment = _make_fragment(
        "AF-001",
        "認証資格情報を共有しないでください。",
        ["第1章", "認証"],
    )
    new_fragment = _make_fragment(
        "AF-002",
        "認証資格情報を共有しないでください。",
        ["第3章", "セキュリティ"],
    )
    _, old_rule = _make_rule("R-001", old_fragment)
    _, new_rule = _make_rule("R-002", new_fragment)
    fragment_diff = FragmentDiff(
        diff_id="FD-001",
        old_fragment_id=old_fragment.fragment_id,
        new_fragment_id=new_fragment.fragment_id,
        old_fragment_key=old_fragment.fragment_key,
        new_fragment_key=new_fragment.fragment_key,
        diff_type="heading_changed",
        content_changed=False,
        location_changed=True,
        old_heading_path=old_fragment.heading_path,
        new_heading_path=new_fragment.heading_path,
    )

    diffs = AstDiffService().compare([old_rule], [new_rule], [fragment_diff])

    assert diffs[0].diff_type == "unchanged"
    assert diffs[0].impact_level == "none"


def test_document_diff_pipeline_keeps_fragment_id_for_heading_change() -> None:
    from semantic_dsl_lab.pipeline.document_diff_pipeline import DocumentDiffPipeline

    old_text = (
        "## 第1章\n### 認証\n"
        "ログイン失敗が5回連続した場合、システムはアカウントをロックする。\n"
    )
    new_text = (
        "## 第3章\n### セキュリティ\n"
        "ログイン失敗が5回連続した場合、システムはアカウントをロックする。\n"
    )
    result = DocumentDiffPipeline().diff(
        old_source_ref="old",
        old_source_text=old_text,
        new_source_ref="new",
        new_source_text=new_text,
    )

    assert result.fragment_diffs[0].old_fragment_id == result.fragment_diffs[0].new_fragment_id
    assert result.fragment_diffs[0].diff_type == "heading_changed"
    assert result.ast_diffs[0].diff_type == "unchanged"


def test_document_diff_pipeline_increments_revision_for_text_change() -> None:
    old_fragment = _make_fragment("AF-001", "資格情報を共有しないでください。")
    new_fragment = _make_fragment("AF-009", "認証資格情報を共有しないでください。")
    _, old_rule = _make_rule("R-001", old_fragment, object_id="C_CREDENTIAL")
    _, new_rule = _make_rule("R-002", new_fragment, object_id="C_CREDENTIAL")
    fragment_diff = FragmentDiff(
        diff_id="FD-001",
        old_fragment_id=old_fragment.fragment_id,
        new_fragment_id=new_fragment.fragment_id,
        old_fragment_key=old_fragment.fragment_key,
        new_fragment_key=new_fragment.fragment_key,
        diff_type="text_changed",
        content_changed=True,
        location_changed=False,
    )

    from semantic_dsl_lab.services.fragment_lineage_service import FragmentLineageService

    FragmentLineageService().apply(
        [old_fragment],
        [new_fragment],
        [old_rule],
        [new_rule],
        [fragment_diff],
    )

    assert new_fragment.fragment_id == old_fragment.fragment_id
    assert new_fragment.fragment_revision == 2
    assert new_fragment.previous_fragment_revision == 1
    assert new_fragment.previous_source_fingerprint == old_fragment.source_fingerprint
    assert new_fragment.diff_status == "text_changed"
    assert new_rule.fragment_id == old_fragment.fragment_id


def test_document_diff_pipeline_assigns_new_fragment_id_for_added_fragment() -> None:
    new_fragment = _make_fragment("AF-001", "新しい仕様です。")
    _, new_rule = _make_rule("R-001", new_fragment, action="C_ENCRYPT")
    fragment_diff = FragmentDiff(
        diff_id="FD-001",
        new_fragment_id=new_fragment.fragment_id,
        new_fragment_key=new_fragment.fragment_key,
        diff_type="added",
        content_changed=True,
        location_changed=False,
    )

    from semantic_dsl_lab.services.fragment_lineage_service import FragmentLineageService

    FragmentLineageService().apply([], [new_fragment], [], [new_rule], [fragment_diff])

    assert new_fragment.fragment_id == "AF-0001"
    assert new_fragment.lineage_id == "AF-0001"
    assert new_fragment.fragment_revision == 1
    assert new_fragment.previous_fragment_revision is None
    assert new_fragment.previous_source_fingerprint is None
    assert new_fragment.diff_status == "added"


def test_ast_diff_service_treats_wording_variation_as_unchanged() -> None:
    old_fragment = _make_fragment("AF-001", "資格情報を共有しないでください。")
    new_fragment = _make_fragment("AF-002", "認証資格情報を共有しないでください。")
    _, old_rule = _make_rule("R-001", old_fragment, object_id="C_CREDENTIAL")
    _, new_rule = _make_rule("R-002", new_fragment, object_id="C_CREDENTIAL")
    fragment_diff = FragmentDiff(
        diff_id="FD-001",
        old_fragment_id=old_fragment.fragment_id,
        new_fragment_id=new_fragment.fragment_id,
        old_fragment_key=old_fragment.fragment_key,
        new_fragment_key=new_fragment.fragment_key,
        diff_type="text_changed",
        content_changed=True,
        location_changed=False,
    )

    diffs = AstDiffService().compare([old_rule], [new_rule], [fragment_diff])

    assert diffs[0].diff_type == "unchanged"


def test_ast_diff_service_detects_object_and_action_change() -> None:
    old_fragment = _make_fragment("AF-001", "認証資格情報を共有しないでください。")
    new_object_fragment = _make_fragment("AF-002", "トークンを共有しないでください。")
    new_action_fragment = _make_fragment("AF-003", "認証資格情報を保存しないでください。")
    _, old_rule = _make_rule("R-001", old_fragment, action="C_SHARE", object_id="C_CREDENTIAL")
    _, new_object_rule = _make_rule(
        "R-002",
        new_object_fragment,
        action="C_SHARE",
        object_id="C_TOKEN",
    )
    _, new_action_rule = _make_rule(
        "R-003",
        new_action_fragment,
        action="C_STORE",
        object_id="C_CREDENTIAL",
    )

    object_diff = AstDiffService().compare(
        [old_rule],
        [new_object_rule],
        [
            FragmentDiff(
                diff_id="FD-001",
                old_fragment_id=old_fragment.fragment_id,
                new_fragment_id=new_object_fragment.fragment_id,
                old_fragment_key=old_fragment.fragment_key,
                new_fragment_key=new_object_fragment.fragment_key,
                diff_type="text_changed",
                content_changed=True,
                location_changed=False,
            )
        ],
    )[0]
    action_diff = AstDiffService().compare(
        [old_rule],
        [new_action_rule],
        [
            FragmentDiff(
                diff_id="FD-002",
                old_fragment_id=old_fragment.fragment_id,
                new_fragment_id=new_action_fragment.fragment_id,
                old_fragment_key=old_fragment.fragment_key,
                new_fragment_key=new_action_fragment.fragment_key,
                diff_type="text_changed",
                content_changed=True,
                location_changed=False,
            )
        ],
    )[0]

    assert object_diff.diff_type == "modified"
    assert object_diff.changed_slots == ["object"]
    assert object_diff.impact_level == "medium"
    assert action_diff.changed_slots == ["action"]


def test_ast_diff_service_detects_added_and_removed() -> None:
    old_fragment = _make_fragment("AF-001", "認証資格情報を共有しないでください。")
    new_fragment = _make_fragment("AF-002", "認証資格情報を暗号化してください。")
    _, old_rule = _make_rule("R-001", old_fragment)
    _, new_rule = _make_rule("R-002", new_fragment, action="C_ENCRYPT")

    removed = AstDiffService().compare(
        [old_rule],
        [],
        [
            FragmentDiff(
                diff_id="FD-001",
                old_fragment_id=old_fragment.fragment_id,
                old_fragment_key=old_fragment.fragment_key,
                diff_type="removed",
                content_changed=True,
                location_changed=False,
            )
        ],
    )[0]
    added = AstDiffService().compare(
        [],
        [new_rule],
        [
            FragmentDiff(
                diff_id="FD-002",
                new_fragment_id=new_fragment.fragment_id,
                new_fragment_key=new_fragment.fragment_key,
                diff_type="added",
                content_changed=True,
                location_changed=False,
            )
        ],
    )[0]

    assert removed.diff_type == "removed"
    assert added.diff_type == "added"


def test_cli_diff_documents_writes_json_and_summary(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    old_path = tmp_path / "old.md"
    new_path = tmp_path / "new.md"
    output_dir = tmp_path / "diff"
    old_path.write_text(
        "## 第1章\n### 認証\nログイン失敗が5回連続した場合、システムはアカウントをロックする。\n",
        encoding="utf-8",
    )
    new_path.write_text(
        "## 第3章\n### セキュリティ\n"
        "ログイン失敗が5回連続した場合、システムはアカウントをロックする。\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "semantic-dsl-lab",
            "diff-documents",
            "--old",
            str(old_path),
            "--new",
            str(new_path),
            "--output-dir",
            str(output_dir),
        ],
    )

    main()

    captured = capsys.readouterr()
    fragment_diffs = json.loads((output_dir / "fragment_diffs.json").read_text(encoding="utf-8"))
    ast_diffs = json.loads((output_dir / "ast_diffs.json").read_text(encoding="utf-8"))
    summary = json.loads((output_dir / "document_diff_summary.json").read_text(encoding="utf-8"))

    assert "Document diff result:" in captured.out
    assert any(diff["diff_type"] == "heading_changed" for diff in fragment_diffs)
    assert any(diff["diff_type"] == "unchanged" for diff in ast_diffs)
    assert summary["summary"]["fragments_heading_changed"] >= 1
    assert summary["summary"]["ast_unchanged"] >= 1
