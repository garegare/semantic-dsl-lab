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
import json
import sys
from collections import defaultdict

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


def collect_candidate_info(decision_log: list[str]) -> tuple[list[str], dict[str, list[str]]]:
    scores: list[str] = []
    missing: dict[str, list[str]] = defaultdict(list)
    for line in decision_log:
        if line.startswith("candidate:"):
            scores.append(line.removeprefix("candidate:"))
        elif line.startswith("candidate_missing:"):
            _, template_id, message = line.split(":", 2)
            missing[template_id].append(message)
    return scores, missing


source_text = sys.argv[1]
pipeline = ExtractionPipeline()
result = pipeline.extract(source_ref="CLI", source_text=source_text)

print_section("元文")
print(source_text)
print_fragments(result)

if not result.rules:
    print_section("結果")
    print("rule は生成されませんでした。")
    sys.exit(0)

trace_by_rule = {trace.rule_id: trace for trace in result.parse_traces}

for rule in result.rules:
    trace = trace_by_rule.get(rule.rule_id)
    print_section(rule.rule_id)
    print("元文:")
    print(rule.source_text)
    print("\n採用 template:")
    print(trace.template_id if trace else "(unknown)")

    if trace:
        candidate_scores, candidate_missing = collect_candidate_info(trace.decision_log)
        print("\n候補 template:")
        for item in candidate_scores:
            print(f"- {item}")

        rejected = []
        for item in candidate_scores:
            template_id = item.split(":", 1)[0]
            if template_id != trace.template_id:
                messages = candidate_missing.get(template_id, [])
                if messages:
                    rejected.append(f"- {template_id}: " + " / ".join(messages))
                else:
                    rejected.append(f"- {template_id}: 条件不一致")

        print("\n不採用理由:")
        if rejected:
            for line in rejected:
                print(line)
        else:
            print("- なし")

    print("\nAST:")
    print(json.dumps(rule.ast.model_dump(mode="json"), ensure_ascii=False, indent=2))

    print("\nDSL:")
    print(rule.dsl)

    print("\n再生成文:")
    print(rule.generated_text)

    print("\nconfidence:")
    print(f"{rule.confidence:.2f}")

    if rule.unresolved:
        print("\nunresolved:")
        for item in rule.unresolved:
            print(f"- {item}")
PY
