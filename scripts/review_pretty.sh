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
pipeline = ExtractionPipeline()
result = pipeline.extract(source_ref="CLI", source_text=source_text)

print_section("元文")
print(source_text)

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
