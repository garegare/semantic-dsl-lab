#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
VALIDATION_PATH="${1:-${ROOT_DIR}/resources/validations/login_validation_set.json}"

PYTHONPATH="${ROOT_DIR}/src" python3 - "${VALIDATION_PATH}" <<'PY'
import sys
from pathlib import Path

from semantic_dsl_lab.repositories.validation_repository import ValidationRepository
from semantic_dsl_lab.services.validation_service import ValidationService


def print_section(title: str) -> None:
    print(f"\n## {title}")


validation_path = sys.argv[1]
validation_set = ValidationRepository().load(Path(validation_path))
report = ValidationService().run(validation_set)

print_section("validation set")
print(validation_set.validation_set_id)
print(validation_set.name)

print_section("summary")
print("passed" if report.passed else "failed")
print(f"cases: {len(validation_set.cases)}")
print(f"issues: {len(report.issues)}")

print_section("cases")
for case in validation_set.cases:
    print(f"- {case.case_id}: {case.source_text}")
    if case.expected_blocks:
        print("  expected_blocks:")
        for block in case.expected_blocks:
            print(
                f"    - {block.block_type}: {block.text} "
                f"(depth={block.depth}, heading_path={block.heading_path})"
            )
    if case.expected_fragments:
        print("  expected_fragments:")
        for fragment in case.expected_fragments:
            print(f"    - {fragment}")
    if case.expected_needs_context:
        print(f"  expected_needs_context: {', '.join(case.expected_needs_context)}")
    if case.expected_blocking_issues:
        print(
            "  expected_blocking_issues: "
            + ", ".join(case.expected_blocking_issues)
        )
    if case.expected_warning_issues:
        print(
            "  expected_warning_issues: "
            + ", ".join(case.expected_warning_issues)
        )
    if case.expected_template_id:
        print(f"  expected_template_id: {case.expected_template_id}")
    if case.expected_dsl:
        print(f"  expected_dsl: {case.expected_dsl}")

if report.issues:
    print_section("issues")
    for issue in report.issues:
        print(f"- {issue.case_id} / {issue.check}")
        print(f"  expected: {issue.expected}")
        print(f"  actual: {issue.actual}")
PY
