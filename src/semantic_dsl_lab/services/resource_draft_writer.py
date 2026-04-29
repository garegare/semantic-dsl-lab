import json
from collections.abc import Sequence
from pathlib import Path

from pydantic import BaseModel

from semantic_dsl_lab.models.bootstrap import ResourceBootstrapResult


class ResourceDraftWriter:
    """bootstrap 候補を draft JSON として書き出す。"""

    def write(self, output_dir: Path, result: ResourceBootstrapResult) -> None:
        """approved resource とは別ディレクトリへ候補を書き出す。"""
        output_dir.mkdir(parents=True, exist_ok=True)
        payloads: dict[str, Sequence[BaseModel]] = {
            "concept_candidates.json": result.concept_candidates,
            "result_candidates.json": result.result_candidates,
            "template_candidates.json": result.template_candidates,
            "profile_rule_candidates.json": result.profile_rule_candidates,
            "candidate_similarities.json": result.candidate_similarities,
            "candidate_similarity_groups.json": result.candidate_similarity_groups,
            "ai_candidate_review_inputs.json": result.ai_candidate_review_inputs,
            "ai_manual_review_items.json": result.ai_manual_review_items,
            "ai_review_input_skipped.json": result.ai_review_input_skipped,
            "bootstrap_review_items.json": result.review_items,
        }
        for filename, payload in payloads.items():
            (output_dir / filename).write_text(
                json.dumps(
                    [item.model_dump(mode="json") for item in payload],
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
