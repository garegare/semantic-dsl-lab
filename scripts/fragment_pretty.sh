#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"

if [[ $# -gt 0 ]]; then
  SOURCE_TEXT="$*"
else
  SOURCE_TEXT="$(cat)"
fi

if [[ -z "${SOURCE_TEXT}" ]]; then
  echo "usage: $0 'source text'" >&2
  echo "   or: cat input.txt | $0" >&2
  exit 1
fi

PYTHONPATH="${ROOT_DIR}/src" python3 - "${SOURCE_TEXT}" <<'PY'
import sys

from semantic_dsl_lab.pipeline.extraction_pipeline import ExtractionPipeline


def print_section(title: str) -> None:
    print(f"\n## {title}")


source_text = sys.argv[1]
result = ExtractionPipeline().extract(source_ref="CLI", source_text=source_text)
raw_fragments = result.raw_fragments
analysis_fragments = result.analysis_fragments
validation_reports = result.fragment_validation_reports

print_section("元文")
print(source_text)

print_section("raw fragments")
if not raw_fragments:
    print("- なし")
else:
    for fragment in raw_fragments:
        print(f"- {fragment.fragment_id}")
        print(f"  text: {fragment.text}")
        print(f"  span: {fragment.span.start}..{fragment.span.end}")
        print(f"  parent: {fragment.parent_fragment_id or '-'}")
        print(f"  applied_rules: {', '.join(fragment.applied_rules) if fragment.applied_rules else '-'}")
        if fragment.split_decisions:
            print("  split_decisions:")
            for decision in fragment.split_decisions:
                print(
                    "    - "
                    f"{decision.rule_id} "
                    f"({decision.effect}, boundary={decision.boundary}, "
                    f"priority={decision.priority}, confidence={decision.confidence:.2f}, "
                    f"pattern={decision.pattern})"
                )
        else:
            print("  split_decisions: -")

print_section("analysis fragments")
if not analysis_fragments:
    print("- なし")
else:
    validation_by_fragment = {
        report.analysis_fragment_id: report for report in validation_reports
    }
    for fragment in analysis_fragments:
        report = validation_by_fragment.get(fragment.fragment_id)
        print(f"- {fragment.fragment_id}")
        print(f"  text: {fragment.text}")
        print(f"  raw_fragment_ids: {', '.join(fragment.raw_fragment_ids) if fragment.raw_fragment_ids else '-'}")
        print(
            "  context: "
            f"prev={fragment.context_window.prev_fragment_id or '-'} "
            f"next={fragment.context_window.next_fragment_id or '-'}"
        )
        if report is not None:
            print(f"  sufficient_for_ast: {'yes' if report.sufficient_for_ast else 'no'}")
            print(
                "  needs_context: "
                + (", ".join(report.needs_context) if report.needs_context else "-")
            )
            print(
                "  blocking_issues: "
                + (" / ".join(report.blocking_issues) if report.blocking_issues else "-")
            )
            print(
                "  warning_issues: "
                + (" / ".join(report.warning_issues) if report.warning_issues else "-")
            )
            if report.suggestions:
                print("  suggestions:")
                for suggestion in report.suggestions:
                    print(f"    - {suggestion.kind}: {suggestion.message}")
            else:
                print("  suggestions: -")

print_section("profile improvement candidates")
if not result.profile_improvement_candidates:
    print("- なし")
else:
    for candidate in result.profile_improvement_candidates:
        print(f"- {candidate.candidate_id}")
        print(f"  kind: {candidate.kind}")
        print(f"  effect: {candidate.effect or '-'}")
        print(f"  priority: {candidate.priority}")
        print(f"  summary: {candidate.summary}")
        print(
            "  source_fragment_ids: "
            + (
                ", ".join(candidate.source_fragment_ids)
                if candidate.source_fragment_ids
                else "-"
            )
        )
        print(f"  source_issue: {candidate.source_issue or '-'}")
        print(f"  suggested_pattern: {candidate.suggested_pattern or '-'}")
PY
