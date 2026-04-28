import hashlib
import json
from pathlib import Path

import pytest

from semantic_dsl_lab.config import RESOURCES_DIR
from semantic_dsl_lab.interfaces.cli.main import main
from semantic_dsl_lab.models.bootstrap import ResourceBootstrapResult
from semantic_dsl_lab.models.concept import Concept
from semantic_dsl_lab.models.document_block import DocumentBlock
from semantic_dsl_lab.models.fragment import AnalysisFragment
from semantic_dsl_lab.pipeline.resource_bootstrap_pipeline import ResourceBootstrapPipeline
from semantic_dsl_lab.services.concept_candidate_extractor import ConceptCandidateExtractor
from semantic_dsl_lab.services.document_parser_service import DocumentParserService
from semantic_dsl_lab.services.fragment_service import FragmentService
from semantic_dsl_lab.services.profile_candidate_extractor import ProfileCandidateExtractor
from semantic_dsl_lab.services.template_candidate_extractor import TemplateCandidateExtractor


def _build_analysis_fragments(
    markdown: str,
) -> tuple[list[DocumentBlock], list[AnalysisFragment]]:
    parse_result = DocumentParserService().parse(source_ref="S1", source_text=markdown)
    base_profile_path = RESOURCES_DIR / "profiles" / "base_profile.json"
    document_profile_path = RESOURCES_DIR / "profiles" / "login_document_profile.json"
    from semantic_dsl_lab.repositories.profile_repository import ProfileRepository

    repository = ProfileRepository()
    raw_fragments, analysis_fragments = FragmentService().create_fragments(
        parse_result=parse_result,
        base_profile=repository.load_base(base_profile_path),
        document_profile=repository.load_document(document_profile_path),
    )
    return parse_result.blocks, analysis_fragments


def test_concept_candidate_extractor_finds_api_security_terms() -> None:
    blocks, analysis_fragments = _build_analysis_fragments(
        "# API Security\n\n"
        "- token を共有しないでください。\n"
        "- credential と secret を保護してください。\n"
        "- 漏えいした場合は token を取り消してください。\n"
    )

    candidates = ConceptCandidateExtractor().extract(
        analysis_fragments=analysis_fragments,
        existing_concepts=[],
    )
    concept_ids = {candidate.suggested_concept_id for candidate in candidates}

    assert blocks
    assert {"C_TOKEN", "C_CREDENTIAL", "C_SECRET", "C_REVOKE", "C_SHARE"} <= concept_ids


def test_template_candidate_extractor_builds_must_not_candidate() -> None:
    _, analysis_fragments = _build_analysis_fragments("token を共有しないでください。")

    candidates = TemplateCandidateExtractor().extract(analysis_fragments)

    assert any(
        candidate.suggested_output_op == "MUST_NOT"
        and candidate.pattern_text == "〜しないでください"
        and candidate.required_slots == ["actor", "action", "object"]
        for candidate in candidates
    )


def test_template_candidate_extractor_builds_when_candidate() -> None:
    _, analysis_fragments = _build_analysis_fragments(
        "漏えいした場合は token を取り消してください。"
    )

    candidates = TemplateCandidateExtractor().extract(analysis_fragments)

    assert any(
        candidate.suggested_output_op == "WHEN"
        and candidate.pattern_text == "〜した場合は〜してください"
        and candidate.required_slots
        == ["event_action", "event_result", "actor", "action", "object"]
        for candidate in candidates
    )


def test_profile_candidate_extractor_builds_instruction_and_prohibition_rules() -> None:
    blocks, analysis_fragments = _build_analysis_fragments(
        "secret を保護してください。\n\ntoken を共有しないでください。"
    )

    candidates = ProfileCandidateExtractor().extract(
        analysis_fragments=analysis_fragments,
        document_blocks=blocks,
    )

    assert any(
        candidate.pattern == ".+してください"
        and candidate.effect == "mark_as_instruction"
        for candidate in candidates
    )
    assert any(
        candidate.pattern == ".+しないでください"
        and candidate.effect == "mark_as_prohibition"
        for candidate in candidates
    )


def test_concept_candidate_extractor_excludes_existing_concepts() -> None:
    _, analysis_fragments = _build_analysis_fragments("token と secret を保護してください。")

    candidates = ConceptCandidateExtractor().extract(
        analysis_fragments=analysis_fragments,
        existing_concepts=[
            Concept(
                concept_id="C_TOKEN",
                type="entity",
                canonical_name="token",
                aliases=["トークン"],
            )
        ],
    )

    assert all(candidate.suggested_concept_id != "C_TOKEN" for candidate in candidates)
    assert any(candidate.suggested_concept_id == "C_SECRET" for candidate in candidates)


def test_resource_bootstrap_pipeline_returns_result() -> None:
    pipeline = ResourceBootstrapPipeline()

    result = pipeline.bootstrap(
        source_ref="S1",
        source_text=(
            "# API Security\n\n"
            "- token を共有しないでください。\n"
            "- 漏えいした場合は token を取り消してください。\n"
        ),
    )

    assert isinstance(result, ResourceBootstrapResult)
    assert result.concept_candidates
    assert result.template_candidates
    assert result.profile_rule_candidates
    assert result.review_items


def test_resource_bootstrap_pipeline_writes_draft_json_without_touching_approved_resources(
    tmp_path: Path,
) -> None:
    pipeline = ResourceBootstrapPipeline()
    approved_path = RESOURCES_DIR / "concepts" / "login_concepts.json"
    before_hash = hashlib.sha256(approved_path.read_bytes()).hexdigest()
    output_dir = tmp_path / "bootstrap" / "api_security"

    result = pipeline.bootstrap(
        source_ref="S1",
        source_text="token を共有しないでください。",
        output_dir=output_dir,
    )

    after_hash = hashlib.sha256(approved_path.read_bytes()).hexdigest()
    assert result.concept_candidates
    assert json.loads((output_dir / "concept_candidates.json").read_text(encoding="utf-8"))
    assert json.loads((output_dir / "result_candidates.json").read_text(encoding="utf-8")) == []
    assert json.loads((output_dir / "template_candidates.json").read_text(encoding="utf-8"))
    assert json.loads(
        (output_dir / "profile_rule_candidates.json").read_text(encoding="utf-8")
    )
    assert json.loads(
        (output_dir / "bootstrap_review_items.json").read_text(encoding="utf-8")
    )
    assert before_hash == after_hash


def test_cli_bootstrap_prints_summary_and_writes_output(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    source_path = tmp_path / "api-security.md"
    source_path.write_text("token を共有しないでください。", encoding="utf-8")
    output_dir = tmp_path / "draft"

    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "bootstrap",
            str(source_path),
            "--output-dir",
            str(output_dir),
        ],
    )

    main()

    captured = capsys.readouterr()
    assert "Bootstrap result:" in captured.out
    assert "concept_candidates:" in captured.out
    assert (output_dir / "concept_candidates.json").exists()
