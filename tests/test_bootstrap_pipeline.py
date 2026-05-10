import hashlib
import json
from pathlib import Path

import pytest

from semantic_dsl_lab.interfaces.cli.main import main
from semantic_dsl_lab.models.bootstrap import ConceptSeedEntry, ResourceBootstrapResult
from semantic_dsl_lab.models.concept import Concept
from semantic_dsl_lab.models.document_block import DocumentBlock
from semantic_dsl_lab.models.fragment import AnalysisFragment
from semantic_dsl_lab.models.parse import ParseResult
from semantic_dsl_lab.pipeline.resource_bootstrap_pipeline import ResourceBootstrapPipeline
from semantic_dsl_lab.repositories.bootstrap_seed_repository import BootstrapSeedRepository
from semantic_dsl_lab.repositories.profile_repository import ProfileRepository
from semantic_dsl_lab.services.bootstrap_review_service import BootstrapReviewService
from semantic_dsl_lab.services.concept_candidate_extractor import ConceptCandidateExtractor
from semantic_dsl_lab.services.document_parser_service import DocumentParserService
from semantic_dsl_lab.services.fragment_service import FragmentService
from semantic_dsl_lab.services.parse_service import ParseService
from semantic_dsl_lab.services.profile_candidate_extractor import ProfileCandidateExtractor
from semantic_dsl_lab.services.template_candidate_extractor import TemplateCandidateExtractor
from tests.resource_paths import TEST_RESOURCES_DIR


def _build_analysis_fragments(
    markdown: str,
) -> tuple[list[DocumentBlock], list[AnalysisFragment]]:
    parse_result = DocumentParserService().parse(source_ref="S1", source_text=markdown)
    base_profile_path = TEST_RESOURCES_DIR / "profiles" / "base_profile.json"
    document_profile_path = (
        TEST_RESOURCES_DIR / "profiles" / "domains" / "login_spec_profile.json"
    )
    repository = ProfileRepository()
    _raw_fragments, analysis_fragments = FragmentService().create_fragments(
        parse_result=parse_result,
        base_profile=repository.load_base(base_profile_path),
        document_profile=repository.load_document(document_profile_path),
    )
    return parse_result.blocks, analysis_fragments


def _api_security_seed_path() -> Path:
    return TEST_RESOURCES_DIR / "bootstrap" / "seeds" / "api_security_concept_seed.json"


def _load_api_security_concept_seeds() -> list[ConceptSeedEntry]:
    return BootstrapSeedRepository().load_concept_seeds(_api_security_seed_path())


def _build_parsed_fragments(
    analysis_fragments: list[AnalysisFragment],
) -> dict[str, ParseResult]:
    parse_service = ParseService(backend="heuristic")
    return {
        fragment.fragment_id: parse_service.parse(fragment)
        for fragment in analysis_fragments
    }


def test_bootstrap_seed_repository_loads_concept_seed_json() -> None:
    seeds = _load_api_security_concept_seeds()

    assert any(seed.canonical == "token" and seed.concept_id == "C_TOKEN" for seed in seeds)
    assert any(seed.canonical == "revoke" and "取り消す" in seed.variants for seed in seeds)


def test_concept_candidate_extractor_finds_api_security_terms() -> None:
    blocks, analysis_fragments = _build_analysis_fragments(
        "# API Security\n\n"
        "- token を共有しないでください。\n"
        "- credential と secret を保護してください。\n"
        "- 漏えいした場合は token を取り消してください。\n"
    )

    candidates = ConceptCandidateExtractor(
        concept_seed_entries=_load_api_security_concept_seeds()
    ).extract(
        analysis_fragments=analysis_fragments,
        existing_concepts=[],
    )
    concept_ids = {candidate.suggested_concept_id for candidate in candidates}

    assert blocks
    assert {"C_TOKEN", "C_CREDENTIAL", "C_SECRET", "C_REVOKE", "C_SHARE"} <= concept_ids


def test_concept_candidate_extractor_uses_seed_entries() -> None:
    _, analysis_fragments = _build_analysis_fragments("vault を保護してください。")

    candidates = ConceptCandidateExtractor(
        concept_seed_entries=[
            ConceptSeedEntry(
                canonical="vault",
                variants=["vault", "金庫"],
                concept_id="C_VAULT",
                concept_type="entity",
            )
        ]
    ).extract(
        analysis_fragments=analysis_fragments,
        existing_concepts=[],
    )

    assert any(candidate.suggested_concept_id == "C_VAULT" for candidate in candidates)
    assert any(candidate.surface == "保護" for candidate in candidates)


def test_concept_candidate_extractor_finds_terms_without_seed_entries() -> None:
    _, analysis_fragments = _build_analysis_fragments(
        "token を共有しないでください。漏えいした場合は secret を取り消してください。"
    )

    candidates = ConceptCandidateExtractor().extract(
        analysis_fragments=analysis_fragments,
        existing_concepts=[],
        parsed_fragments=_build_parsed_fragments(analysis_fragments),
    )

    candidate_by_surface = {candidate.surface: candidate for candidate in candidates}

    assert candidate_by_surface["token"].suggested_type == "entity"
    assert candidate_by_surface["token"].normalization_cluster_id == "NORM-ENT-TOKEN"
    assert candidate_by_surface["共有する"].suggested_type == "action"
    assert "共有しないでください" in candidate_by_surface["共有する"].aliases
    assert candidate_by_surface["secret"].suggested_type == "entity"
    assert candidate_by_surface["取り消す"].suggested_type == "action"
    assert "取り消してください" in candidate_by_surface["取り消す"].aliases
    assert candidate_by_surface["漏えいする"].suggested_type == "event"
    assert all(
        candidate.suggested_concept_id.startswith("C_AUTO_") for candidate in candidates
    )


def test_concept_candidate_extractor_applies_normalization_dictionary() -> None:
    _, analysis_fragments = _build_analysis_fragments("トークンを共有しないでください。")

    candidates = ConceptCandidateExtractor().extract(
        analysis_fragments=analysis_fragments,
        existing_concepts=[],
        parsed_fragments=_build_parsed_fragments(analysis_fragments),
    )

    candidate_by_surface = {candidate.surface: candidate for candidate in candidates}

    assert "token" in candidate_by_surface
    assert candidate_by_surface["token"].normalization_cluster_id == "NORM-ENT-TOKEN"
    assert "トークン" in candidate_by_surface["token"].aliases
    assert candidate_by_surface["共有する"].suggested_type == "action"


def test_concept_candidate_extractor_builds_compound_entities_without_seed_entries() -> None:
    _, analysis_fragments = _build_analysis_fragments(
        "管理者アカウントを監査ログに記録してください。"
    )

    candidates = ConceptCandidateExtractor().extract(
        analysis_fragments=analysis_fragments,
        existing_concepts=[],
        parsed_fragments=_build_parsed_fragments(analysis_fragments),
    )

    candidate_by_surface = {candidate.surface: candidate for candidate in candidates}

    assert candidate_by_surface["管理者アカウント"].suggested_type == "entity"
    assert candidate_by_surface["監査ログ"].suggested_type == "entity"
    assert candidate_by_surface["記録する"].suggested_type == "action"


def test_concept_candidate_extractor_assigns_roles_from_particles() -> None:
    _, analysis_fragments = _build_analysis_fragments(
        "利用者が token を更新してください。token が漏えいした場合は管理者に通知してください。"
    )

    candidates = ConceptCandidateExtractor().extract(
        analysis_fragments=analysis_fragments,
        existing_concepts=[],
        parsed_fragments=_build_parsed_fragments(analysis_fragments),
    )

    candidate_by_surface = {candidate.surface: candidate for candidate in candidates}

    assert "actor" in candidate_by_surface["利用者"].roles
    assert "object" in candidate_by_surface["token"].roles
    assert "event_source" in candidate_by_surface["token"].roles
    assert "target" in candidate_by_surface["管理者"].roles


def test_concept_candidate_extractor_prefers_chunk_and_role_evidence() -> None:
    _, analysis_fragments = _build_analysis_fragments(
        "認証資格情報を共有しないでください。"
    )

    candidates = ConceptCandidateExtractor().extract(
        analysis_fragments=analysis_fragments,
        existing_concepts=[],
        parsed_fragments=_build_parsed_fragments(analysis_fragments),
    )

    candidate_by_surface = {candidate.surface: candidate for candidate in candidates}

    assert candidate_by_surface["認証資格情報"].suggested_type == "entity"
    assert "object" in candidate_by_surface["認証資格情報"].roles
    assert any(
        "role:object" in evidence
        for evidence in candidate_by_surface["認証資格情報"].evidence
    )
    assert candidate_by_surface["共有する"].suggested_type == "action"
    assert any(
        "role:action" in evidence for evidence in candidate_by_surface["共有する"].evidence
    )


def test_concept_candidate_extractor_keeps_tool_out_of_object_role() -> None:
    _, analysis_fragments = _build_analysis_fragments(
        "メールシステムを使って認証資格情報を共有しないでください。"
    )

    candidates = ConceptCandidateExtractor().extract(
        analysis_fragments=analysis_fragments,
        existing_concepts=[],
        parsed_fragments=_build_parsed_fragments(analysis_fragments),
    )

    candidate_by_surface = {candidate.surface: candidate for candidate in candidates}

    assert "tool" in candidate_by_surface["メールシステム"].roles
    assert "context" in candidate_by_surface["メールシステム"].roles
    assert "object" not in candidate_by_surface["メールシステム"].roles
    assert "object" in candidate_by_surface["認証資格情報"].roles
    assert candidate_by_surface["共有する"].suggested_type == "action"


def test_concept_candidate_extractor_keeps_using_pattern_tools_as_context() -> None:
    _, analysis_fragments = _build_analysis_fragments(
        "GitHub Actions を使用して認証してください。"
        "Vault を使用して認証資格情報を保存してください。"
        "シークレットスキャンを使用して資格情報を検査してください。"
    )

    candidates = ConceptCandidateExtractor().extract(
        analysis_fragments=analysis_fragments,
        existing_concepts=[],
        parsed_fragments=_build_parsed_fragments(analysis_fragments),
    )

    candidate_by_surface = {candidate.surface: candidate for candidate in candidates}

    for surface in ("GitHub Actions", "Vault", "シークレットスキャン"):
        assert "tool" in candidate_by_surface[surface].roles
        assert "context" in candidate_by_surface[surface].roles
        assert "object" not in candidate_by_surface[surface].roles
    assert "使用" not in candidate_by_surface
    assert candidate_by_surface["使用する"].suggested_type == "action"


def test_concept_candidate_extractor_handles_github_app_required_action() -> None:
    _, analysis_fragments = _build_analysis_fragments(
        "GitHub App を作成する必要があります。"
    )

    candidates = ConceptCandidateExtractor().extract(
        analysis_fragments=analysis_fragments,
        existing_concepts=[],
        parsed_fragments=_build_parsed_fragments(analysis_fragments),
    )

    candidate_by_surface = {candidate.surface: candidate for candidate in candidates}

    assert candidate_by_surface["GitHub App"].suggested_type == "entity"
    assert "object" in candidate_by_surface["GitHub App"].roles
    assert candidate_by_surface["作成する"].suggested_type == "action"


def test_concept_candidate_extractor_filters_discourse_and_reference_noise() -> None:
    _, analysis_fragments = _build_analysis_fragments(
        "これらを参照してください。従ってまた詳細などをご覧ください。必ず暗号化してください。"
    )

    candidates = ConceptCandidateExtractor().extract(
        analysis_fragments=analysis_fragments,
        existing_concepts=[],
        parsed_fragments=_build_parsed_fragments(analysis_fragments),
    )

    candidate_surfaces = {candidate.surface for candidate in candidates}

    for surface in ("これら", "従って", "また", "など", "詳細", "きます", "必ず"):
        assert surface not in candidate_surfaces
    assert "暗号化する" in candidate_surfaces


def test_concept_candidate_extractor_handles_chunk_boundaries_and_code_tokens() -> None:
    _, analysis_fragments = _build_analysis_fragments(
        "GitHub Actions シークレットまたを保護してください。"
        "シークレットまたを更新してください。"
        ".env ファイルに GITHUB_TOKEN を保存してください。"
        "GitHub App と GitHub Actions で secret scanning を実行してください。"
    )

    candidates = ConceptCandidateExtractor().extract(
        analysis_fragments=analysis_fragments,
        existing_concepts=[],
        parsed_fragments=_build_parsed_fragments(analysis_fragments),
    )

    candidate_by_surface = {candidate.surface: candidate for candidate in candidates}

    assert "GitHub Actions シークレット" in candidate_by_surface
    assert "シークレットまた" not in candidate_by_surface
    assert ".env ファイル" in candidate_by_surface
    assert ".env" in candidate_by_surface
    assert candidate_by_surface[".env"].confidence >= 0.45
    assert "GITHUB_TOKEN" in candidate_by_surface
    assert "GitHub App" in candidate_by_surface
    assert "GitHub Actions" in candidate_by_surface
    assert "secret scanning" in candidate_by_surface


def test_concept_candidate_extractor_preserves_dot_prefixed_env_surfaces() -> None:
    _, analysis_fragments = _build_analysis_fragments(
        "認証資格情報を .env ファイルに保管してください。"
    )

    candidates = ConceptCandidateExtractor().extract(
        analysis_fragments=analysis_fragments,
        existing_concepts=[],
        parsed_fragments=_build_parsed_fragments(analysis_fragments),
    )

    candidate_by_surface = {candidate.surface: candidate for candidate in candidates}

    assert ".env" in candidate_by_surface
    assert ".env ファイル" in candidate_by_surface
    assert "env" not in candidate_by_surface


def test_concept_candidate_extractor_skips_url_derived_tokens() -> None:
    _, analysis_fragments = _build_analysis_fragments(
        "詳細は /actions/security-guides/encrypted-secrets を参照してください。"
    )

    candidates = ConceptCandidateExtractor().extract(
        analysis_fragments=analysis_fragments,
        existing_concepts=[],
        parsed_fragments=_build_parsed_fragments(analysis_fragments),
    )

    candidate_surfaces = {candidate.surface for candidate in candidates}

    assert "/actions/security-guides/encrypted-secrets" not in candidate_surfaces


def test_concept_candidate_extractor_suppresses_reference_intro_and_slug_noise() -> None:
    _, analysis_fragments = _build_analysis_fragments(
        "詳しくは latest/authenticating-with-the-api をご覧ください。"
    )

    candidates = ConceptCandidateExtractor().extract(
        analysis_fragments=analysis_fragments,
        existing_concepts=[],
        parsed_fragments=_build_parsed_fragments(analysis_fragments),
    )

    candidate_surfaces = {candidate.surface for candidate in candidates}

    assert "詳しく" not in candidate_surfaces
    assert "latest" not in candidate_surfaces
    assert "authenticating-with-the-api" not in candidate_surfaces


def test_concept_candidate_extractor_suppresses_markdown_url_reference_noise() -> None:
    _, analysis_fragments = _build_analysis_fragments(
        "[Authenticating with the API]"
        "(https://docs.github.com/en/rest/authentication/authenticating-with-the-api) "
        "を参照してください。"
    )

    candidates = ConceptCandidateExtractor().extract(
        analysis_fragments=analysis_fragments,
        existing_concepts=[],
        parsed_fragments=_build_parsed_fragments(analysis_fragments),
    )

    candidate_surfaces = {candidate.surface for candidate in candidates}

    assert "authenticating-with-the-api" not in candidate_surfaces


@pytest.mark.parametrize("surface", ["あります", "こ", "代わり", "ついて"])
def test_concept_candidate_extractor_suppresses_generic_function_words(surface: str) -> None:
    text_by_surface = {
        "あります": "ベスト プラクティスがあります。",
        "こ": "こ の手順を参照してください。",
        "代わり": "GitHub App の代わりに personal access token を使用する。",
        "ついて": "詳細についてはガイドをご覧ください。",
    }
    _, analysis_fragments = _build_analysis_fragments(text_by_surface[surface])

    candidates = ConceptCandidateExtractor().extract(
        analysis_fragments=analysis_fragments,
        existing_concepts=[],
        parsed_fragments=_build_parsed_fragments(analysis_fragments),
    )

    candidate_surfaces = {candidate.surface for candidate in candidates}

    assert surface not in candidate_surfaces


def test_concept_candidate_extractor_scores_roles_above_unscoped_candidates() -> None:
    _, analysis_fragments = _build_analysis_fragments(
        "利用者が token を更新してください。ガイドを参照。"
    )

    candidates = ConceptCandidateExtractor().extract(
        analysis_fragments=analysis_fragments,
        existing_concepts=[],
        parsed_fragments=_build_parsed_fragments(analysis_fragments),
    )

    candidate_by_surface = {candidate.surface: candidate for candidate in candidates}

    assert candidate_by_surface["token"].confidence > candidate_by_surface["ガイド"].confidence


def test_concept_candidate_extractor_penalizes_reference_adjacent_candidates() -> None:
    _, analysis_fragments = _build_analysis_fragments(
        "token を更新してください。手順 参照。"
    )

    candidates = ConceptCandidateExtractor().extract(
        analysis_fragments=analysis_fragments,
        existing_concepts=[],
        parsed_fragments=_build_parsed_fragments(analysis_fragments),
    )

    candidate_by_surface = {candidate.surface: candidate for candidate in candidates}

    assert candidate_by_surface["手順"].confidence < candidate_by_surface["token"].confidence


def test_concept_candidate_extractor_scores_heading_and_reappearance() -> None:
    _, analysis_fragments = _build_analysis_fragments(
        "# Token 管理\n\n"
        "- token を共有しないでください。\n"
        "- token を保護してください。\n"
    )

    candidates = ConceptCandidateExtractor().extract(
        analysis_fragments=analysis_fragments,
        existing_concepts=[],
        parsed_fragments=_build_parsed_fragments(analysis_fragments),
    )

    candidate_by_surface = {candidate.surface: candidate for candidate in candidates}
    token_candidate = candidate_by_surface["token"]

    assert token_candidate.occurrence_count == 2
    assert token_candidate.heading_paths == [["Token 管理"]]
    assert token_candidate.confidence >= 0.48
    assert "object" in token_candidate.roles


def test_concept_candidate_extractor_links_subspan_candidates_to_parent() -> None:
    _, analysis_fragments = _build_analysis_fragments(
        "GitHub App と GitHub Actions ワークフロー の代わりに personal access token を使用する。"
    )

    candidates = ConceptCandidateExtractor().extract(
        analysis_fragments=analysis_fragments,
        existing_concepts=[],
        parsed_fragments=_build_parsed_fragments(analysis_fragments),
    )

    candidate_by_surface = {candidate.surface: candidate for candidate in candidates}

    assert (
        candidate_by_surface["App"].parent_candidate_id
        == candidate_by_surface["GitHub App"].candidate_id
    )
    assert (
        candidate_by_surface["ワークフロー"].parent_candidate_id
        == candidate_by_surface["GitHub Actions ワークフロー"].candidate_id
    )
    assert (
        candidate_by_surface["access token"].parent_candidate_id
        == candidate_by_surface["personal access token"].candidate_id
    )
    assert (
        candidate_by_surface["App"].review_priority
        < candidate_by_surface["GitHub App"].review_priority
    )
    assert (
        candidate_by_surface["ワークフロー"].review_priority
        < candidate_by_surface["GitHub Actions ワークフロー"].review_priority
    )
    assert (
        candidate_by_surface["access token"].review_priority
        < candidate_by_surface["personal access token"].review_priority
    )


@pytest.mark.parametrize(
    ("text", "surface", "expected_roles"),
    [
        ("リポジトリにプッシュしないでください。", "リポジトリ", {"target", "context"}),
        ("管理者アカウントは対象外とする。", "管理者アカウント", {"target", "topic"}),
        ("環境変数から読み込む。", "環境変数", {"source", "context"}),
        ("ログへ記録する。", "ログ", {"destination", "target", "context"}),
        ("管理者として実行する。", "管理者", {"role_context", "context"}),
    ],
)
def test_concept_candidate_extractor_adds_extended_roles(
    text: str,
    surface: str,
    expected_roles: set[str],
) -> None:
    _, analysis_fragments = _build_analysis_fragments(text)

    candidates = ConceptCandidateExtractor().extract(
        analysis_fragments=analysis_fragments,
        existing_concepts=[],
        parsed_fragments=_build_parsed_fragments(analysis_fragments),
    )

    candidate_by_surface = {candidate.surface: candidate for candidate in candidates}

    assert expected_roles <= set(candidate_by_surface[surface].roles)


def test_concept_candidate_extractor_adds_result_role_for_target_out() -> None:
    _, analysis_fragments = _build_analysis_fragments("管理者アカウントは対象外とする。")

    candidates = ConceptCandidateExtractor().extract(
        analysis_fragments=analysis_fragments,
        existing_concepts=[],
        parsed_fragments=_build_parsed_fragments(analysis_fragments),
    )

    candidate_by_surface = {candidate.surface: candidate for candidate in candidates}

    assert {"result", "context"} <= set(candidate_by_surface["対象外"].roles)


def test_concept_candidate_extractor_prioritizes_role_candidates_over_reference_noise() -> None:
    _, analysis_fragments = _build_analysis_fragments(
        "# Token 管理\n\n"
        "token を更新してください。\n"
        "詳細を参照してください。"
    )

    candidates = ConceptCandidateExtractor().extract(
        analysis_fragments=analysis_fragments,
        existing_concepts=[],
        parsed_fragments=_build_parsed_fragments(analysis_fragments),
    )

    candidate_by_surface = {candidate.surface: candidate for candidate in candidates}

    assert (
        candidate_by_surface["token"].review_priority
        < candidate_by_surface["Token 管理"].review_priority
    )


def test_concept_candidate_extractor_keeps_heading_context_evidence_and_low_heading_only_confidence(
) -> None:
    _, analysis_fragments = _build_analysis_fragments(
        "# API 資格情報の保護\n\n"
        "認証資格情報を共有しないでください。"
    )

    candidates = ConceptCandidateExtractor().extract(
        analysis_fragments=analysis_fragments,
        existing_concepts=[],
        parsed_fragments=_build_parsed_fragments(analysis_fragments),
    )

    candidate_by_surface = {candidate.surface: candidate for candidate in candidates}

    assert "API 資格情報" in candidate_by_surface
    assert any(
        "heading_context" in evidence for evidence in candidate_by_surface["API 資格情報"].evidence
    )
    assert (
        candidate_by_surface["API 資格情報"].confidence
        < candidate_by_surface["認証資格情報"].confidence
    )
    assert candidate_by_surface["認証資格情報"].review_priority > 0


def test_concept_candidate_extractor_deprioritizes_heading_sentence_candidates() -> None:
    _, analysis_fragments = _build_analysis_fragments(
        "# 適切な認証方法を選択する\n\n"
        "# 認証資格情報を安全に保管する\n\n"
        "認証資格情報を .env ファイルに保管できます。"
    )

    candidates = ConceptCandidateExtractor().extract(
        analysis_fragments=analysis_fragments,
        existing_concepts=[],
        parsed_fragments=_build_parsed_fragments(analysis_fragments),
    )

    candidate_by_surface = {candidate.surface: candidate for candidate in candidates}

    assert "適切な認証方法を選択する" not in candidate_by_surface
    assert any(
        warning.warning_label
        in {
            "heading_sentence_candidate",
            "section_title_candidate",
            "long_heading_candidate",
            "long_phrase_candidate",
        }
        for warning in candidate_by_surface["認証資格情報を安全に保管する"].warnings
    )
    assert (
        candidate_by_surface["認証資格情報を安全に保管する"].review_priority
        < candidate_by_surface["認証資格情報"].review_priority
    )
    assert candidate_by_surface["認証資格情報"].review_priority > 0
    assert candidate_by_surface[".env ファイル"].review_priority > 0
    assert any(
        "heading_context" in evidence
        for evidence in candidate_by_surface["認証資格情報を安全に保管する"].evidence
    )


def test_concept_candidate_extractor_keeps_long_heading_candidates_with_low_priority() -> None:
    _, analysis_fragments = _build_analysis_fragments(
        "# 適切な認証方法を選択する\n\n"
        "# 認証資格情報を安全に保管する\n\n"
        "認証資格情報を .env ファイルに保管できます。"
    )

    candidates = ConceptCandidateExtractor().extract(
        analysis_fragments=analysis_fragments,
        existing_concepts=[],
        parsed_fragments=_build_parsed_fragments(analysis_fragments),
    )

    candidate_by_surface = {candidate.surface: candidate for candidate in candidates}

    assert "認証資格情報を安全に保管する" in candidate_by_surface
    assert any(
        warning.warning_label
        in {
            "heading_sentence_candidate",
            "section_title_candidate",
            "long_heading_candidate",
        }
        for warning in candidate_by_surface["認証資格情報を安全に保管する"].warnings
    )
    assert (
        candidate_by_surface["認証資格情報を安全に保管する"].review_priority
        < candidate_by_surface["認証資格情報"].review_priority
    )


def test_concept_candidate_extractor_keeps_env_file_compound_and_normalized_hokan_action() -> None:
    _, analysis_fragments = _build_analysis_fragments(
        "認証資格情報を .env ファイルに保管できます。"
    )

    candidates = ConceptCandidateExtractor().extract(
        analysis_fragments=analysis_fragments,
        existing_concepts=[],
        parsed_fragments=_build_parsed_fragments(analysis_fragments),
    )

    candidate_by_surface = {candidate.surface: candidate for candidate in candidates}

    assert ".env" in candidate_by_surface
    assert ".env ファイル" in candidate_by_surface
    assert (
        candidate_by_surface[".env"].parent_candidate_id
        == candidate_by_surface[".env ファイル"].candidate_id
    )
    assert candidate_by_surface["保管する"].suggested_type == "action"


def test_concept_candidate_extractor_boosts_heading_reappeared_candidates() -> None:
    _, analysis_fragments = _build_analysis_fragments(
        "# Token 管理\n\n"
        "token を共有しないでください。\n"
        "token を保護してください。"
    )

    candidates = ConceptCandidateExtractor().extract(
        analysis_fragments=analysis_fragments,
        existing_concepts=[],
        parsed_fragments=_build_parsed_fragments(analysis_fragments),
    )

    candidate_by_surface = {candidate.surface: candidate for candidate in candidates}

    assert (
        candidate_by_surface["token"].review_priority
        < candidate_by_surface["Token 管理"].review_priority
    )


def test_concept_candidate_extractor_deprioritizes_weak_context_words_but_keeps_compounds(
) -> None:
    _, analysis_fragments = _build_analysis_fragments(
        "API を確認する。GitHub を使用する。セキュリティ を追加する。"
        "GitHub App を作成する。"
        "GitHub Actions ワークフローで GITHUB_TOKEN と API 資格情報を使用する。"
    )

    candidates = ConceptCandidateExtractor().extract(
        analysis_fragments=analysis_fragments,
        existing_concepts=[],
        parsed_fragments=_build_parsed_fragments(analysis_fragments),
    )

    candidate_by_surface = {candidate.surface: candidate for candidate in candidates}

    for weak_surface in ("API", "GitHub", "セキュリティ"):
        assert weak_surface in candidate_by_surface
        assert any(
            warning.warning_label in {"weak_context_word", "weak_standalone_candidate"}
            for warning in candidate_by_surface[weak_surface].warnings
        )

    assert (
        candidate_by_surface["API"].review_priority
        < candidate_by_surface["API 資格情報"].review_priority
    )
    assert candidate_by_surface["API"].review_priority <= 48
    assert (
        candidate_by_surface["GitHub"].review_priority
        < candidate_by_surface["GitHub App"].review_priority
    )
    assert (
        candidate_by_surface["セキュリティ"].review_priority
        < candidate_by_surface["GitHub Actions ワークフロー"].review_priority
    )
    assert 35 <= candidate_by_surface["セキュリティ"].review_priority <= 40
    assert candidate_by_surface["GitHub App"].review_priority > 0
    assert candidate_by_surface["GitHub Actions ワークフロー"].review_priority > 0
    assert candidate_by_surface["GITHUB_TOKEN"].review_priority > 0


def test_concept_candidate_extractor_deprioritizes_generic_context_surfaces() -> None:
    _, analysis_fragments = _build_analysis_fragments(
        "# 設定\n\n"
        "| 項目 | 内容 |\n"
        "| 監査設定 | 監査ログの設定 |\n"
        "対象の設定を確認する。"
    )

    candidates = ConceptCandidateExtractor().extract(
        analysis_fragments=analysis_fragments,
        existing_concepts=[],
        parsed_fragments=_build_parsed_fragments(analysis_fragments),
    )

    candidate_by_surface = {candidate.surface: candidate for candidate in candidates}

    for surface in ("設定", "項目", "内容", "対象"):
        assert surface in candidate_by_surface
        assert any(
            warning.warning_label == "generic_context_word"
            for warning in candidate_by_surface[surface].warnings
        )
        assert candidate_by_surface[surface].review_priority <= 36

    assert "監査設定" in candidate_by_surface
    assert (
        candidate_by_surface["監査設定"].review_priority
        > candidate_by_surface["設定"].review_priority
    )


def test_concept_candidate_extractor_applies_profile_term_controls() -> None:
    _, analysis_fragments = _build_analysis_fragments(
        "項目を確認する。内容を記録する。IAM を設定する。"
    )

    candidates = ConceptCandidateExtractor(
        context_terms=["項目"],
        suppressed_terms=["内容"],
        manual_terms=["IAM"],
    ).extract(
        analysis_fragments=analysis_fragments,
        existing_concepts=[],
        parsed_fragments=_build_parsed_fragments(analysis_fragments),
    )

    candidate_by_surface = {candidate.surface: candidate for candidate in candidates}

    assert any(
        warning.warning_label == "profile_context_term"
        for warning in candidate_by_surface["項目"].warnings
    )
    assert candidate_by_surface["項目"].review_priority <= 28
    assert any(
        warning.warning_label == "profile_suppressed_term"
        for warning in candidate_by_surface["内容"].warnings
    )
    assert candidate_by_surface["内容"].review_priority <= 16
    assert any(
        warning.warning_label == "profile_manual_term"
        for warning in candidate_by_surface["IAM"].warnings
    )


def test_concept_candidate_extractor_marks_partial_candidates_with_relations() -> None:
    _, analysis_fragments = _build_analysis_fragments(
        "GitHub App と GitHub Actions ワークフロー の代わりに "
        "personal access token と認証資格情報を使用する。"
        ".env ファイルに資格情報を保管する。"
    )

    candidates = ConceptCandidateExtractor().extract(
        analysis_fragments=analysis_fragments,
        existing_concepts=[],
        parsed_fragments=_build_parsed_fragments(analysis_fragments),
    )

    candidate_by_surface = {candidate.surface: candidate for candidate in candidates}

    assert candidate_by_surface["App"].candidate_relation == "subspan_of"
    assert (
        candidate_by_surface["App"].parent_candidate_id
        == candidate_by_surface["GitHub App"].candidate_id
    )
    assert candidate_by_surface["Actions ワークフロー"].candidate_relation == "subspan_of"
    assert (
        candidate_by_surface["Actions ワークフロー"].parent_candidate_id
        == candidate_by_surface["GitHub Actions ワークフロー"].candidate_id
    )
    assert candidate_by_surface["ワークフロー"].candidate_relation == "subspan_of"
    assert candidate_by_surface["access token"].candidate_relation in {
        "subspan_of",
        "granularity_of",
    }
    assert candidate_by_surface["資格情報"].candidate_relation in {
        "subspan_of",
        "granularity_of",
    }
    assert (
        candidate_by_surface["資格情報"].parent_candidate_id
        == candidate_by_surface["認証資格情報"].candidate_id
    )
    assert any(
        warning.warning_label == "subspan_candidate"
        for warning in candidate_by_surface["App"].warnings
    )
    assert any(
        warning.warning_label == "granularity_candidate"
        for warning in candidate_by_surface["資格情報"].warnings
    )
    assert (
        candidate_by_surface["App"].review_priority
        < candidate_by_surface["GitHub App"].review_priority
    )
    assert (
        candidate_by_surface["App"].review_priority
        <= candidate_by_surface["GitHub App"].review_priority - 10
    )
    assert candidate_by_surface["App"].review_priority <= 50
    assert (
        candidate_by_surface["ワークフロー"].review_priority
        <= candidate_by_surface["GitHub Actions ワークフロー"].review_priority - 10
    )
    assert candidate_by_surface["ワークフロー"].review_priority <= 50
    assert (
        candidate_by_surface["資格情報"].review_priority
        < candidate_by_surface["認証資格情報"].review_priority
    )
    assert (
        candidate_by_surface["資格情報"].review_priority
        <= candidate_by_surface["認証資格情報"].review_priority - 10
    )
    assert candidate_by_surface["資格情報"].review_priority <= 50
    assert (
        candidate_by_surface["access token"].review_priority
        <= candidate_by_surface["personal access token"].review_priority - 10
    )
    assert candidate_by_surface["access token"].review_priority <= 58


def test_concept_candidate_extractor_deprioritizes_structural_granularity_without_surface_list(
) -> None:
    _, analysis_fragments = _build_analysis_fragments(
        "新しい 資格情報 と 資格情報 を保管する。"
        "拡張 設定 と 設定 を確認する。"
    )

    candidates = ConceptCandidateExtractor().extract(
        analysis_fragments=analysis_fragments,
        existing_concepts=[],
        parsed_fragments=_build_parsed_fragments(analysis_fragments),
    )

    candidate_by_surface = {candidate.surface: candidate for candidate in candidates}

    assert candidate_by_surface["資格情報"].candidate_relation == "granularity_of"
    assert (
        candidate_by_surface["資格情報"].parent_candidate_id
        == candidate_by_surface["新しい 資格情報"].candidate_id
    )
    assert candidate_by_surface["資格情報"].review_priority <= 50
    assert (
        candidate_by_surface["資格情報"].review_priority
        < candidate_by_surface["新しい 資格情報"].review_priority
    )

    assert candidate_by_surface["設定"].candidate_relation == "granularity_of"
    assert (
        candidate_by_surface["設定"].parent_candidate_id
        == candidate_by_surface["拡張 設定"].candidate_id
    )
    assert candidate_by_surface["設定"].review_priority <= 50
    assert (
        candidate_by_surface["設定"].review_priority
        < candidate_by_surface["拡張 設定"].review_priority
    )


def test_seedless_bootstrap_review_items_deprioritize_weak_and_partial_concepts() -> None:
    result = ResourceBootstrapPipeline().bootstrap(
        source_ref="S1",
        source_text=(
            "# 適切な認証方法を選択する\n\n"
            "API 資格情報と API を確認する。\n"
            "セキュリティ 設定とセキュリティ を確認する。\n"
            "認証資格情報をメール システムで共有する。\n"
            "GitHub App を作成する。\n"
            "GitHub Actions ワークフローで GITHUB_TOKEN と access token を使用する。\n"
            "personal access token で認証する。\n"
            "資格情報を保管する。\n"
        ),
    )

    review_rank_by_id = {
        item.candidate_id: index
        for index, item in enumerate(
            [item for item in result.review_items if item.candidate_type == "concept"]
        )
    }
    candidate_by_surface = {candidate.surface: candidate for candidate in result.concept_candidates}

    assert 34 <= candidate_by_surface["API"].review_priority <= 40
    assert (
        candidate_by_surface["API"].parent_candidate_id
        == candidate_by_surface["API 資格情報"].candidate_id
    )
    assert (
        candidate_by_surface["セキュリティ"].parent_candidate_id
        == candidate_by_surface["セキュリティ 設定"].candidate_id
    )
    assert candidate_by_surface["セキュリティ"].review_priority <= 38
    assert (
        candidate_by_surface["資格情報"].review_priority
        <= candidate_by_surface["認証資格情報"].review_priority - 10
    )
    assert candidate_by_surface["資格情報"].review_priority <= 50
    assert (
        candidate_by_surface["App"].review_priority
        <= candidate_by_surface["GitHub App"].review_priority - 10
    )
    assert (
        candidate_by_surface["access token"].review_priority
        <= candidate_by_surface["personal access token"].review_priority - 10
    )
    assert review_rank_by_id[candidate_by_surface["API"].candidate_id] > review_rank_by_id[
        candidate_by_surface["認証資格情報"].candidate_id
    ]
    assert review_rank_by_id[candidate_by_surface["セキュリティ"].candidate_id] > review_rank_by_id[
        candidate_by_surface["セキュリティ 設定"].candidate_id
    ]
    assert review_rank_by_id[candidate_by_surface["App"].candidate_id] > review_rank_by_id[
        candidate_by_surface["GitHub App"].candidate_id
    ]
    assert review_rank_by_id[candidate_by_surface["資格情報"].candidate_id] > review_rank_by_id[
        candidate_by_surface["認証資格情報"].candidate_id
    ]
    assert review_rank_by_id[candidate_by_surface["access token"].candidate_id] > review_rank_by_id[
        candidate_by_surface["personal access token"].candidate_id
    ]


def test_seedless_bootstrap_keeps_major_candidates_and_review_items() -> None:
    result = ResourceBootstrapPipeline().bootstrap(
        source_ref="S1",
        source_text=(
            "# 適切な認証方法を選択する\n\n"
            "# 認証資格情報を安全に保管する\n\n"
            "API を確認する。\n"
            "認証資格情報をメール システムで共有する。\n"
            "GitHub App を作成する。\n"
            "GitHub Actions ワークフローで GITHUB_TOKEN と token を使用する。\n"
            "personal access token で認証する。\n"
            "認証資格情報を .env ファイルに保管する。\n"
            "資格情報を保管する。\n"
        ),
    )

    surfaces = {candidate.surface for candidate in result.concept_candidates}
    review_item_ids = {
        item.candidate_id for item in result.review_items if item.candidate_type == "concept"
    }
    candidate_by_surface = {candidate.surface: candidate for candidate in result.concept_candidates}

    assert len(result.concept_candidates) > 1
    assert len(result.review_items) >= len(result.concept_candidates)
    for surface in {
        "認証資格情報",
        "token",
        "personal access token",
        "GitHub App",
        "GitHub Actions ワークフロー",
        "GITHUB_TOKEN",
        "メール システム",
        "共有する",
        "作成する",
        "使用する",
        "認証する",
        "保管する",
    }:
        assert surface in surfaces
        assert candidate_by_surface[surface].candidate_id in review_item_ids
    assert "認証資格情報を安全に保管する" in candidate_by_surface
    assert any(
        warning.warning_label in {"heading_sentence_candidate", "long_heading_candidate"}
        for warning in candidate_by_surface["認証資格情報を安全に保管する"].warnings
    )
    assert "API" in candidate_by_surface
    assert any(
        warning.warning_label in {"weak_context_word", "weak_standalone_candidate"}
        for warning in candidate_by_surface["API"].warnings
    )
    assert (
        candidate_by_surface["App"].parent_candidate_id
        == candidate_by_surface["GitHub App"].candidate_id
    )
    assert candidate_by_surface["資格情報"].candidate_relation in {
        "subspan_of",
        "granularity_of",
    }


def test_concept_candidate_extractor_marks_unnatural_object_action_warning_without_removal(
) -> None:
    _, analysis_fragments = _build_analysis_fragments("secret を取り消してください。")

    candidates = ConceptCandidateExtractor().extract(
        analysis_fragments=analysis_fragments,
        existing_concepts=[],
        parsed_fragments=_build_parsed_fragments(analysis_fragments),
    )

    candidate_by_surface = {candidate.surface: candidate for candidate in candidates}

    assert "secret" in candidate_by_surface
    assert "取り消す" in candidate_by_surface
    assert any(
        warning.warning_label == "unnatural_object_action_combo"
        for warning in candidate_by_surface["secret"].warnings
    )


def test_concept_candidate_extractor_marks_generic_object_warning() -> None:
    _, analysis_fragments = _build_analysis_fragments("使用を禁止してください。")

    candidates = ConceptCandidateExtractor().extract(
        analysis_fragments=analysis_fragments,
        existing_concepts=[],
        parsed_fragments=_build_parsed_fragments(analysis_fragments),
    )

    candidate_by_surface = {candidate.surface: candidate for candidate in candidates}

    assert any(
        warning.warning_label == "generic_surface_role"
        for warning in candidate_by_surface["使用"].warnings
    )


def test_concept_candidate_extractor_suppresses_bootstrap_fragment_noise() -> None:
    _, analysis_fragments = _build_analysis_fragments(
        "た。そ。ど。えば。"
        "きません。なります。あって。制限されます。"
        "アクセスしてそれらを扱います。"
        "対してアクションします。"
        "よって制限されます。"
    )

    candidates = ConceptCandidateExtractor().extract(
        analysis_fragments=analysis_fragments,
        existing_concepts=[],
        parsed_fragments=_build_parsed_fragments(analysis_fragments),
    )

    candidate_surfaces = {candidate.surface for candidate in candidates}

    for surface in (
        "た",
        "そ",
        "ど",
        "えば",
        "きません",
        "なります",
        "あって",
        "制限されます",
        "アクセスしてそれら",
        "対してアクション",
        "よって制限されます",
        "扱います",
    ):
        assert surface not in candidate_surfaces


def test_concept_candidate_extractor_deprioritizes_discourse_markers() -> None:
    _, analysis_fragments = _build_analysis_fragments(
        "同様に認証資格情報を保管できます。"
        "さらには他の例もあります。"
    )

    candidates = ConceptCandidateExtractor().extract(
        analysis_fragments=analysis_fragments,
        existing_concepts=[],
        parsed_fragments=_build_parsed_fragments(analysis_fragments),
    )

    candidate_by_surface = {candidate.surface: candidate for candidate in candidates}

    assert candidate_by_surface["認証資格情報"].review_priority > 0
    assert (
        candidate_by_surface["認証資格情報"].review_priority
        > candidate_by_surface["同様"].review_priority
    )
    assert "さら" not in candidate_by_surface
    assert "他" not in candidate_by_surface
    assert any(
        warning.warning_label == "discourse_marker_candidate"
        for warning in candidate_by_surface["同様"].warnings
    )


def test_concept_candidate_extractor_drops_entity_candidates_with_predicate_suffixes() -> None:
    _, analysis_fragments = _build_analysis_fragments(
        "認証資格情報を保管できます。メール システムを使用する。"
    )

    candidates = ConceptCandidateExtractor().extract(
        analysis_fragments=analysis_fragments,
        existing_concepts=[],
        parsed_fragments=_build_parsed_fragments(analysis_fragments),
    )

    candidate_by_surface = {candidate.surface: candidate for candidate in candidates}

    assert "保管できます" not in candidate_by_surface
    assert "認証資格情報" in candidate_by_surface
    assert "保管する" in candidate_by_surface
    assert "メール システム" in candidate_by_surface
    assert "使用する" in candidate_by_surface


def test_concept_candidate_extractor_keeps_major_candidates_while_suppressing_noise() -> None:
    _, analysis_fragments = _build_analysis_fragments(
        "# GitHub Automation\n\n"
        "認証資格情報を保管する。"
        "token と personal access token を使用する。"
        "GitHub App と GitHub Actions ワークフローで GITHUB_TOKEN を作成する。"
        "メール システムで認証する。"
        "認証資格情報を共有する。"
        "同様にアクセスしてそれらを扱います。"
        "よって制限されます。"
    )

    candidates = ConceptCandidateExtractor().extract(
        analysis_fragments=analysis_fragments,
        existing_concepts=[],
        parsed_fragments=_build_parsed_fragments(analysis_fragments),
    )

    candidate_surfaces = {candidate.surface for candidate in candidates}

    for surface in (
        "認証資格情報",
        "token",
        "personal access token",
        "GitHub App",
        "GitHub Actions ワークフロー",
        "GITHUB_TOKEN",
        "メール システム",
        "共有する",
        "作成する",
        "使用する",
        "認証する",
        "保管する",
    ):
        assert surface in candidate_surfaces


def test_bootstrap_review_service_sorts_by_review_priority_and_includes_warnings() -> None:
    _, analysis_fragments = _build_analysis_fragments(
        "# Token 管理\n\n"
        "token を共有しないでください。\n"
        "secret を取り消してください。"
    )

    concept_candidates = ConceptCandidateExtractor().extract(
        analysis_fragments=analysis_fragments,
        existing_concepts=[],
        parsed_fragments=_build_parsed_fragments(analysis_fragments),
    )
    review_items = BootstrapReviewService().build_review_items(
        concept_candidates=concept_candidates,
        result_candidates=[],
        template_candidates=[],
        profile_rule_candidates=[],
    )

    assert review_items == sorted(
        review_items,
        key=lambda item: (item.review_priority, len(item.warnings), len(item.evidence)),
        reverse=True,
    )
    assert any(item.warnings for item in review_items)
    assert all("[local=DOC_CONCEPT:" in item.suggestion for item in review_items)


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

    concept_candidates = ConceptCandidateExtractor().extract(
        analysis_fragments=analysis_fragments,
        existing_concepts=[],
        parsed_fragments=_build_parsed_fragments(analysis_fragments),
    )
    candidates = TemplateCandidateExtractor().extract(
        analysis_fragments,
        concept_candidates=concept_candidates,
    )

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


def test_template_candidate_extractor_expands_requirement_slots_from_roles() -> None:
    _, analysis_fragments = _build_analysis_fragments("利用者は管理者に承認を必要とする。")

    concept_candidates = ConceptCandidateExtractor().extract(
        analysis_fragments=analysis_fragments,
        existing_concepts=[],
        parsed_fragments=_build_parsed_fragments(analysis_fragments),
    )
    candidates = TemplateCandidateExtractor().extract(
        analysis_fragments,
        concept_candidates=concept_candidates,
    )

    assert any(
        candidate.pattern_text == "〜を必要とする"
        and candidate.suggested_output_op == "SHALL"
        and "target" in candidate.required_slots
        for candidate in candidates
    )


def test_profile_candidate_extractor_builds_exception_and_requirement_rules() -> None:
    blocks, analysis_fragments = _build_analysis_fragments(
        "# 例外\n\n"
        "ただし管理者アカウントは対象外とする。\n"
        "初期化時は承認を必要とする。"
    )

    concept_candidates = ConceptCandidateExtractor().extract(
        analysis_fragments=analysis_fragments,
        existing_concepts=[],
        parsed_fragments=_build_parsed_fragments(analysis_fragments),
    )
    candidates = ProfileCandidateExtractor().extract(
        analysis_fragments=analysis_fragments,
        document_blocks=blocks,
        concept_candidates=concept_candidates,
    )

    assert any(
        candidate.pattern == ".+対象外とする"
        and candidate.effect == "mark_as_exception_clause"
        for candidate in candidates
    )
    assert any(
        candidate.pattern == ".+必要とする"
        and candidate.effect == "mark_as_requirement_clause"
        for candidate in candidates
    )


def test_concept_candidate_extractor_excludes_existing_concepts() -> None:
    _, analysis_fragments = _build_analysis_fragments("token と secret を保護してください。")

    candidates = ConceptCandidateExtractor(
        concept_seed_entries=_load_api_security_concept_seeds()
    ).extract(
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
            "# GitHub Automation\n\n"
            "- personal access token を使う。\n"
            "- access token を共有しないでください。\n"
            "- GitHub Actions ワークフローでは GitHub Actions シークレットを設定してください。\n"
        ),
    )

    assert isinstance(result, ResourceBootstrapResult)
    assert result.concept_candidates
    assert result.template_candidates
    assert result.profile_rule_candidates
    assert result.candidate_similarities
    assert result.candidate_similarity_groups
    assert result.ai_candidate_curation_inputs or result.ai_manual_review_items
    assert result.review_items


def test_resource_bootstrap_pipeline_extracts_concepts_without_seed_path() -> None:
    pipeline = ResourceBootstrapPipeline()

    result = pipeline.bootstrap(
        source_ref="S1",
        source_text="token を共有しないでください。",
        concept_seed_path=None,
    )

    assert any(candidate.surface == "token" for candidate in result.concept_candidates)


def test_resource_bootstrap_pipeline_accepts_concept_seed_path(tmp_path: Path) -> None:
    seed_path = tmp_path / "custom_concept_seed.json"
    seed_path.write_text(
        json.dumps(
            [
                {
                    "canonical": "vault",
                    "variants": ["vault"],
                    "concept_id": "C_VAULT",
                    "concept_type": "entity",
                }
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    pipeline = ResourceBootstrapPipeline()
    result = pipeline.bootstrap(
        source_ref="S1",
        source_text="vault を保護してください。",
        concept_seed_path=seed_path,
    )

    assert any(
        candidate.surface == "vault" and candidate.suggested_concept_id == "C_VAULT"
        for candidate in result.concept_candidates
    )


def test_seed_swap_changes_candidate_vocabulary(tmp_path: Path) -> None:
    seed_path = tmp_path / "custom_concept_seed.json"
    seed_path.write_text(
        json.dumps(
            [
                {
                    "canonical": "vault",
                    "variants": ["vault"],
                    "concept_id": "C_VAULT",
                    "concept_type": "entity",
                }
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    pipeline = ResourceBootstrapPipeline()
    default_result = pipeline.bootstrap(
        source_ref="S1",
        source_text="vault を保護してください。",
    )
    custom_result = pipeline.bootstrap(
        source_ref="S1",
        source_text="vault を保護してください。",
        concept_seed_path=seed_path,
    )

    assert any(
        candidate.surface == "vault" and candidate.suggested_concept_id.startswith("C_AUTO_")
        for candidate in default_result.concept_candidates
    )
    assert any(
        candidate.suggested_concept_id == "C_VAULT"
        for candidate in custom_result.concept_candidates
    )


def test_resource_bootstrap_pipeline_uses_explicit_normalization_dir(tmp_path: Path) -> None:
    normalization_dir = tmp_path / "normalization"
    normalization_dir.mkdir()
    (normalization_dir / "result_clusters.json").write_text(
        json.dumps(
            [
                {
                    "cluster_id": "NORM-R-001",
                    "canonical": "incident",
                    "aliases": ["leaked"],
                    "targets": ["result"],
                }
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    result = ResourceBootstrapPipeline().bootstrap(
        source_ref="S1",
        source_text="token が leaked しました。",
        normalization_dir=normalization_dir,
    )

    assert any(candidate.surface == "incident" for candidate in result.result_candidates)


def test_cli_bootstrap_works_without_concept_seed(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    source_path = tmp_path / "api-security.md"
    source_path.write_text("token を共有しないでください。", encoding="utf-8")

    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "bootstrap",
            str(source_path),
        ],
    )

    main()

    captured = capsys.readouterr()
    assert "Bootstrap result:" in captured.out
    assert "concept_candidates:" in captured.out


def test_resource_bootstrap_pipeline_writes_draft_json_without_touching_approved_resources(
    tmp_path: Path,
) -> None:
    pipeline = ResourceBootstrapPipeline()
    approved_path = TEST_RESOURCES_DIR / "concepts" / "login_concepts.json"
    before_hash = hashlib.sha256(approved_path.read_bytes()).hexdigest()
    output_dir = tmp_path / "bootstrap" / "api_security"

    result = pipeline.bootstrap(
        source_ref="S1",
        source_text=(
            "personal access token を使う。"
            "access token を共有しないでください。"
            "GitHub Actions ワークフローでは GitHub Actions シークレットを設定してください。"
        ),
        concept_seed_path=_api_security_seed_path(),
        output_dir=output_dir,
    )

    after_hash = hashlib.sha256(approved_path.read_bytes()).hexdigest()
    assert result.concept_candidates
    assert json.loads((output_dir / "concept_candidates.json").read_text(encoding="utf-8"))
    assert json.loads(
        (output_dir / "candidate_similarities.json").read_text(encoding="utf-8")
    )
    assert json.loads(
        (output_dir / "candidate_similarity_groups.json").read_text(encoding="utf-8")
    )
    assert json.loads((output_dir / "result_candidates.json").read_text(encoding="utf-8")) == []
    assert json.loads((output_dir / "template_candidates.json").read_text(encoding="utf-8"))
    assert json.loads(
        (output_dir / "profile_rule_candidates.json").read_text(encoding="utf-8")
    )
    assert json.loads(
        (output_dir / "bootstrap_review_items.json").read_text(encoding="utf-8")
    )
    assert any(item.similarity_group_ids for item in result.review_items)
    assert any(item.related_candidate_ids for item in result.review_items)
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
            "--concept-seed",
            str(_api_security_seed_path()),
            "--output-dir",
            str(output_dir),
        ],
    )

    main()

    captured = capsys.readouterr()
    assert "Bootstrap result:" in captured.out
    assert "concept_candidates:" in captured.out
    assert "candidate_similarities:" in captured.out
    assert "candidate_similarity_groups:" in captured.out
    assert (output_dir / "concept_candidates.json").exists()
    assert (output_dir / "candidate_similarities.json").exists()
    assert (output_dir / "candidate_similarity_groups.json").exists()
