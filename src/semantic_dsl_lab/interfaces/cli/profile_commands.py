import json
from pathlib import Path

from semantic_dsl_lab.services.document_profile_draft_service import (
    DocumentProfileDraftService,
)
from semantic_dsl_lab.services.profile_validation_service import ProfileValidationService


def bootstrap_profile_command(args: object) -> None:
    source_arg = getattr(args, "text", "")
    if not source_arg:
        raise SystemExit("bootstrap-profile requires a source document path or inline text")
    source_path = Path(source_arg)
    source_ref = str(source_path) if source_path.exists() else "CLI"
    source_text = source_path.read_text(encoding="utf-8") if source_path.exists() else source_arg
    domain_profile_path = Path(_required_arg(args, "domain_profile", "bootstrap-profile"))
    output_dir = Path(_required_arg(args, "output_dir", "bootstrap-profile"))
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = Path(
        getattr(args, "document_profile_output", None)
        or output_dir / "document_profile.draft.json"
    )

    generated_profile, suggestions = DocumentProfileDraftService().bootstrap_profile(
        source_ref=source_ref,
        source_text=source_text,
        domain_profile_path=domain_profile_path,
        output_path=output_path,
    )
    suggestions_path = output_dir / "profile_term_suggestions.json"
    summary_path = output_dir / "profile_bootstrap_summary.json"
    suggestions_path.write_text(
        json.dumps(suggestions.model_dump(mode="json"), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    summary_path.write_text(
        json.dumps(
            {
                "profile_id": generated_profile.profile_id,
                "extends": generated_profile.extends,
                "target_document": generated_profile.target_document,
                "protected_phrases": len(suggestions.protected_phrases),
                "context_terms": len(suggestions.context_terms),
                "suppressed_terms": len(suggestions.suppressed_terms),
                "manual_terms": len(suggestions.manual_terms),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print("Profile bootstrap result:")
    print(f"- document_profile: {output_path}")
    print(f"- profile_term_suggestions: {suggestions_path}")
    print(f"- profile_bootstrap_summary: {summary_path}")


def validate_profiles_command(args: object) -> None:
    profiles_root = Path(getattr(args, "profiles_root", "") or "resources/profiles")
    result = ProfileValidationService().validate_directory(profiles_root)
    print("Profile validation result:")
    print(f"- errors: {len(result.errors)}")
    print(f"- warnings: {len(result.warnings)}")
    for message in result.messages:
        print(f"- {message.level}: {message.profile_id}: {message.message}")


def _required_arg(args: object, field: str, command: str) -> str:
    value = getattr(args, field, None)
    if value in (None, ""):
        raise SystemExit(f"--{field.replace('_', '-')} is required for {command}")
    return str(value)
