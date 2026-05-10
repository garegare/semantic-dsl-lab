from semantic_dsl_lab.repositories.validation_repository import ValidationRepository
from semantic_dsl_lab.services.validation_service import ValidationService
from tests.resource_paths import TEST_RESOURCES_DIR
from tests.sample_pipeline import SampleExtractionPipeline


def test_validation_service_passes_login_validation_set() -> None:
    validation_set = ValidationRepository().load(
        TEST_RESOURCES_DIR / "validations" / "login_validation_set.json"
    )

    report = ValidationService(pipeline=SampleExtractionPipeline()).run(validation_set)

    assert report.validation_set_id == "VS-LOGIN-001"
    assert report.passed is True
    assert report.issues == []
