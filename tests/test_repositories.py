from semantic_dsl_lab.config import RESOURCES_DIR
from semantic_dsl_lab.repositories.concept_repository import ConceptRepository
from semantic_dsl_lab.repositories.template_repository import TemplateRepository


def test_resource_repositories_load_json() -> None:
    concepts = ConceptRepository().load(RESOURCES_DIR / "concepts" / "login_concepts.json")
    templates = TemplateRepository().load(RESOURCES_DIR / "templates" / "default_templates.json")
    assert any(concept.concept_id == "C_LOGIN" for concept in concepts)
    assert any(template.template_id == "T001" for template in templates)
