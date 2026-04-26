from __future__ import annotations

import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PYPROJECT = ROOT / "pyproject.toml"
RUNTIME_LOCK = ROOT / "requirements.lock"

HEAVY_NLP_PACKAGES = {"sudachipy", "ginza", "spacy"}
DEV_ONLY_PACKAGES = {"mypy", "pytest", "ruff", "hatchling"}


def _normalize_requirement_name(requirement: str) -> str:
    match = re.match(r"^\s*([A-Za-z0-9_.-]+)", requirement)
    return match.group(1).lower() if match is not None else requirement.strip().lower()


def main() -> int:
    pyproject = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
    project = pyproject.get("project", {})
    runtime_requirements = project.get("dependencies", [])
    optional_dependencies = project.get("optional-dependencies", {})
    nlp_requirements = optional_dependencies.get("nlp", [])
    runtime_names = {
        _normalize_requirement_name(requirement) for requirement in runtime_requirements
    }
    nlp_names = {_normalize_requirement_name(requirement) for requirement in nlp_requirements}
    locked_names = {
        _normalize_requirement_name(line)
        for line in RUNTIME_LOCK.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    }

    errors: list[str] = []

    mixed_dev = sorted(runtime_names & DEV_ONLY_PACKAGES)
    if mixed_dev:
        errors.append(
            "dev-only packages must stay out of runtime dependencies: "
            + ", ".join(mixed_dev)
        )

    heavy_nlp_in_runtime = sorted(runtime_names & HEAVY_NLP_PACKAGES)
    if heavy_nlp_in_runtime:
        errors.append(
            "heavy NLP packages must not be added to runtime dependencies: "
            + ", ".join(heavy_nlp_in_runtime)
        )

    heavy_nlp_in_runtime_lock = sorted(locked_names & HEAVY_NLP_PACKAGES)
    if heavy_nlp_in_runtime_lock:
        errors.append(
            "heavy NLP packages must not appear in requirements.lock: "
            + ", ".join(heavy_nlp_in_runtime_lock)
        )

    if nlp_names & DEV_ONLY_PACKAGES:
        errors.append("nlp optional dependencies should contain NLP-only packages")

    if errors:
        for error in errors:
            print(f"dependency-policy: {error}", file=sys.stderr)
        print(
            "dependency-policy: add SudachiPy / GiNZA / spaCy only via "
            "[project.optional-dependencies].nlp and review lockfile impact first",
            file=sys.stderr,
        )
        return 1

    print("dependency-policy: ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
