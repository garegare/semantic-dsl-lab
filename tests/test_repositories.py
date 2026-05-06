from semantic_dsl_lab.config import RESOURCES_DIR
from semantic_dsl_lab.repositories.bootstrap_seed_repository import BootstrapSeedRepository
from semantic_dsl_lab.repositories.concept_registry_repository import ConceptRegistryRepository
from semantic_dsl_lab.repositories.concept_repository import ConceptRepository
from semantic_dsl_lab.repositories.normalization_repository import NormalizationRepository
from semantic_dsl_lab.repositories.template_repository import TemplateRepository
from semantic_dsl_lab.repositories.validation_repository import ValidationRepository
from semantic_dsl_lab.services.concept_registry_service import ConceptRegistryService


def test_resource_repositories_load_json() -> None:
    concept_seeds = BootstrapSeedRepository().load_concept_seeds()
    concepts = ConceptRepository().load(RESOURCES_DIR / "concepts" / "login_concepts.json")
    registry = ConceptRegistryRepository().load(
        RESOURCES_DIR / "concept_registries" / "base_concept_registry.json"
    )
    normalizations = NormalizationRepository().load()
    templates = TemplateRepository().load(RESOURCES_DIR / "templates" / "default_templates.json")
    validation_set = ValidationRepository().load(
        RESOURCES_DIR / "validations" / "login_validation_set.json"
    )
    assert any(seed.concept_id == "C_TOKEN" for seed in concept_seeds)
    assert any(concept.concept_id == "C_LOGIN" for concept in concepts)
    assert any(concept.concept_id == "C_CODE" for concept in concepts)
    assert any(concept.concept_id == "C_ENCRYPT" for concept in concepts)
    assert any(concept.concept_id == "C_CODE" for concept in registry.concepts)
    assert ConceptRegistryService().validate_registry(registry) == []
    assert any(entry.cluster_id == "NORM-ENT-TOKEN" for entry in normalizations)
    assert any(template.template_id == "T001" for template in templates)
    assert validation_set.validation_set_id == "VS-LOGIN-001"
