from semantic_dsl_lab.config import RESOURCES_DIR
from semantic_dsl_lab.repositories.concept_repository import ConceptRepository
from semantic_dsl_lab.repositories.result_repository import ResultRepository
from semantic_dsl_lab.services.candidate_graph_service import CandidateGraphService
from semantic_dsl_lab.services.fragment_service import FragmentService
from semantic_dsl_lab.repositories.profile_repository import ProfileRepository


def test_candidate_graph_exposes_signals_and_resolved_slots() -> None:
    profile_repository = ProfileRepository()
    base_profile = profile_repository.load_base(RESOURCES_DIR / "profiles" / "base_profile.json")
    document_profile = profile_repository.load_document(
        RESOURCES_DIR / "profiles" / "login_document_profile.json"
    )
    raw_fragments, analysis_fragments = FragmentService().create_fragments(
        source_ref="S1",
        source_text="ログイン失敗が5回連続した場合、システムはアカウントをロックする。",
        base_profile=base_profile,
        document_profile=document_profile,
    )
    assert len(raw_fragments) == 1
    concepts = ConceptRepository().load(RESOURCES_DIR / "concepts" / "login_concepts.json")
    results = ResultRepository().load(RESOURCES_DIR / "results" / "default_results.json")
    graph = CandidateGraphService().build(
        fragment=analysis_fragments[0],
        parsed={"text": analysis_fragments[0].text},
        concepts=concepts,
        results=results,
    )
    assert any(signal.name == "has_consecutive" for signal in graph.signals)
    assert any(slot.name == "count" and slot.value == "5" for slot in graph.resolved_slots)
    assert any(slot.name == "event_action" and slot.value == "C_LOGIN" for slot in graph.resolved_slots)
