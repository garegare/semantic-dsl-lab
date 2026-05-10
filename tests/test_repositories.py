from semantic_dsl_lab.repositories.bootstrap_seed_repository import BootstrapSeedRepository
from semantic_dsl_lab.repositories.concept_repository import ConceptRepository
from semantic_dsl_lab.repositories.normalization_repository import NormalizationRepository
from semantic_dsl_lab.repositories.template_repository import TemplateRepository
from semantic_dsl_lab.repositories.validation_repository import ValidationRepository
from tests.resource_paths import TEST_RESOURCES_DIR


def test_resource_repositories_load_json() -> None:
    concept_seeds = BootstrapSeedRepository().load_concept_seeds(
        TEST_RESOURCES_DIR / "bootstrap" / "seeds" / "api_security_concept_seed.json"
    )
    concepts = ConceptRepository().load(
        TEST_RESOURCES_DIR / "concepts" / "login_concepts.json"
    )
    normalizations = NormalizationRepository().load(TEST_RESOURCES_DIR / "normalization")
    templates = TemplateRepository().load(
        TEST_RESOURCES_DIR / "templates" / "default_templates.json"
    )
    validation_set = ValidationRepository().load(
        TEST_RESOURCES_DIR / "validations" / "login_validation_set.json"
    )
    assert any(seed.concept_id == "C_TOKEN" for seed in concept_seeds)
    assert any(concept.concept_id == "C_LOGIN" for concept in concepts)
    assert any(entry.cluster_id == "NORM-ENT-TOKEN" for entry in normalizations)
    assert any(template.template_id == "T001" for template in templates)
    assert validation_set.validation_set_id == "VS-LOGIN-001"
