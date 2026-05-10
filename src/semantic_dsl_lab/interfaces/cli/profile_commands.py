import json
from pathlib import Path

from semantic_dsl_lab.models.profile import BaseLayeredProfile
from semantic_dsl_lab.repositories.profile_repository import ProfileRepository
from semantic_dsl_lab.services.document_profile_draft_service import (
    DocumentProfileDraftService,
)
from semantic_dsl_lab.services.profile_validation_service import ProfileValidationService

TERM_TYPES = {
    "protected_phrases",
    "protected_singleton_terms",
    "contextual_protected_terms",
    "context_terms",
    "suppressed_terms",
    "manual_terms",
}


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
                "profile_type": generated_profile.profile_type,
                "status": generated_profile.status,
                "extends": generated_profile.extends,
                "source_profile_ids": [generated_profile.extends, generated_profile.profile_id],
                "target_document": generated_profile.target_document,
                "output_path": str(output_path),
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
    profiles_root = Path(getattr(args, "profiles_root", "") or "shared_resources/profiles")
    result = ProfileValidationService().validate_directory(profiles_root)
    print("Profile validation result:")
    print(f"- errors: {len(result.errors)}")
    print(f"- warnings: {len(result.warnings)}")
    for message in result.messages:
        print(f"- {message.level}: {message.profile_id}: {message.message}")


def promote_profile_terms_command(args: object) -> None:
    source_profile_path = Path(_required_arg(args, "source_profile", "promote-profile-terms"))
    target_profile_path = Path(
        _required_arg(args, "target_domain_profile", "promote-profile-terms")
    )
    term_type = _required_arg(args, "term_type", "promote-profile-terms")
    if term_type not in TERM_TYPES:
        raise SystemExit(f"unsupported --term-type: {term_type}")
    terms = _parse_terms(_required_arg(args, "terms", "promote-profile-terms"))

    profile_repository = ProfileRepository()
    source_profile = profile_repository.load_resolvable(source_profile_path)
    target_profile = profile_repository.load_resolvable(target_profile_path)
    if target_profile.profile_type != "domain":
        raise SystemExit("--target-domain-profile must point to a domain profile")
    warnings: list[str] = []
    if source_profile.profile_type not in {"document", "generated"}:
        warnings.append(
            "source profile should usually be document/generated for term promotion"
        )

    promoted, missing = _promote_terms(
        source_profile=source_profile,
        target_profile=target_profile,
        term_type=term_type,
        terms=terms,
    )
    summary_path = _promotion_summary_path(args, target_profile_path)
    summary_payload = {
        "dry_run": not bool(getattr(args, "write", False)),
        "source_profile": str(source_profile_path),
        "source_profile_type": source_profile.profile_type,
        "target_domain_profile": str(target_profile_path),
        "target_profile_type": target_profile.profile_type,
        "term_type": term_type,
        "requested_terms": terms,
        "promoted_terms": promoted,
        "missing_terms": missing,
        "warnings": warnings,
        "target_terms_after": list(getattr(target_profile.ai_candidate_review, term_type).add),
    }
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(
        json.dumps(summary_payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    if getattr(args, "write", False):
        target_profile_path.write_text(
            json.dumps(target_profile.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    print("Profile term promotion result:")
    print(f"- dry_run: {not bool(getattr(args, 'write', False))}")
    print(f"- source_profile: {source_profile_path}")
    print(f"- target_domain_profile: {target_profile_path}")
    print(f"- term_type: {term_type}")
    print(f"- promoted: {len(promoted)}")
    print(f"- missing_in_source: {len(missing)}")
    print(f"- summary_json: {summary_path}")
    if warnings:
        print("- warnings:")
        for warning in warnings:
            print(f"  - {warning}")
    if promoted:
        print("- promoted_terms:")
        for term in promoted:
            print(f"  - {term}")
    if missing:
        print("- missing_terms:")
        for term in missing:
            print(f"  - {term}")


def _promote_terms(
    *,
    source_profile: BaseLayeredProfile,
    target_profile: BaseLayeredProfile,
    term_type: str,
    terms: list[str],
) -> tuple[list[str], list[str]]:
    source_changes = getattr(source_profile.ai_candidate_review, term_type)
    target_changes = getattr(target_profile.ai_candidate_review, term_type)
    source_available = set(source_changes.add)
    promoted: list[str] = []
    missing: list[str] = []
    for term in terms:
        if term not in source_available:
            missing.append(term)
            continue
        if term not in target_changes.add:
            target_changes.add.append(term)
        if term not in target_changes.remove:
            promoted.append(term)
    target_changes.add = _dedupe_preserve(target_changes.add)
    return promoted, missing


def _parse_terms(value: str) -> list[str]:
    return _dedupe_preserve([term.strip() for term in value.split(",") if term.strip()])


def _promotion_summary_path(args: object, target_profile_path: Path) -> Path:
    output_dir = getattr(args, "output_dir", None)
    if output_dir:
        return Path(output_dir) / "profile_term_promotion_summary.json"
    return target_profile_path.parent / "profile_term_promotion_summary.json"


def _dedupe_preserve(values: list[str]) -> list[str]:
    return list(dict.fromkeys(value for value in values if value))


def _required_arg(args: object, field: str, command: str) -> str:
    value = getattr(args, field, None)
    if value in (None, ""):
        raise SystemExit(f"--{field.replace('_', '-')} is required for {command}")
    return str(value)
