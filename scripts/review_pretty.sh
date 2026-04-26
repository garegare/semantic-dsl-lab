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


def print_fragments(result) -> None:
    print_section("document blocks")
    if not result.document_blocks:
        print("- なし")
    else:
        validation_by_block = {
            report.block_id: report for report in result.document_block_validation_reports
        }
        for block in result.document_blocks:
            report = validation_by_block.get(block.block_id)
            print(f"- {block.block_id}")
            print(f"  type: {block.block_type}")
            print(f"  text: {block.text}")
            print(f"  depth: {block.depth}")
            print(
                "  heading_path: "
                + (" > ".join(block.heading_path) if block.heading_path else "-")
            )
            if report is not None:
                print("  block_issues: " + (" / ".join(report.issues) if report.issues else "-"))
                print(
                    "  block_warning_issues: "
                    + (" / ".join(report.warning_issues) if report.warning_issues else "-")
                )

    print_section("raw fragments")
    if not result.raw_fragments:
        print("- なし")
    else:
        for fragment in result.raw_fragments:
            print(f"- {fragment.fragment_id}")
            print(f"  text: {fragment.text}")
            print(f"  span: {fragment.span.start}..{fragment.span.end}")
            print(f"  parent: {fragment.parent_fragment_id or '-'}")
            if fragment.split_decisions:
                print("  split_decisions:")
                for decision in fragment.split_decisions:
                    print(
                        "    - "
                        f"{decision.rule_id} "
                        f"({decision.effect}, boundary={decision.boundary}, "
                        f"priority={decision.priority}, confidence={decision.confidence:.2f})"
                    )
            else:
                print("  split_decisions: -")

    print_section("analysis fragments")
    if not result.analysis_fragments:
        print("- なし")
    else:
        validation_by_fragment = {
            report.analysis_fragment_id: report
            for report in result.fragment_validation_reports
        }
        for fragment in result.analysis_fragments:
            report = validation_by_fragment.get(fragment.fragment_id)
            print(f"- {fragment.fragment_id}")
            print(f"  text: {fragment.text}")
            print(
                "  raw_fragment_ids: "
                + (", ".join(fragment.raw_fragment_ids) if fragment.raw_fragment_ids else "-")
            )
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

    print_section("profile improvement candidates")
    if not result.profile_improvement_candidates:
        print("- なし")
    else:
        for candidate in result.profile_improvement_candidates:
            print(
                f"- {candidate.candidate_id}: {candidate.kind} / "
                f"priority={candidate.priority} / {candidate.summary}"
            )


source_text = sys.argv[1]
pipeline = ExtractionPipeline()
result = pipeline.extract(source_ref="CLI", source_text=source_text)

print_section("元文")
print(source_text)
print_fragments(result)

if not result.review_items:
    print_section("結果")
    print("review item は生成されませんでした。")
    sys.exit(0)

for item in result.review_items:
    summary = item.template_match_summary
    print_section(item.review_id)
    print("rule_id:")
    print(item.rule_id)

    print("\ngenerated_text:")
    print(item.generated_text)

    print("\nselected template:")
    print(summary.selected_summary)

    print("\nselected reasons:")
    if summary.selected_reasons:
        for reason in summary.selected_reasons:
            print(f"- {reason}")
    else:
        print("- なし")

    print("\nbindings:")
    if summary.binding_summaries:
        for binding in summary.binding_summaries:
            print(f"- {binding}")
    else:
        print("- なし")

    print("\nmissing bindings:")
    if summary.missing_binding_summaries:
        for binding in summary.missing_binding_summaries:
            print(f"- {binding}")
    else:
        print("- なし")

    print("\ncandidates:")
    for candidate in summary.candidates:
        print(f"- {candidate.template_id}: {candidate.summary}")

    print("\nconfidence:")
    print(f"{item.confidence:.2f}")

    print("\nunresolved:")
    if item.unresolved:
        for unresolved in item.unresolved:
            print(f"- {unresolved}")
    else:
        print("- なし")
PY
