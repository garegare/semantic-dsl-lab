import json
from pathlib import Path

import pytest

from semantic_dsl_lab.interfaces.cli.main import main
from semantic_dsl_lab.models.spec_knowledge import SpecKnowledgeNode, SpecKnowledgeSummary
from semantic_dsl_lab.pipeline.extraction_pipeline import ExtractionResult


def test_extract_cli_writes_spec_knowledge_outputs(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    output_dir = tmp_path / "extract-output"

    def fake_extract(self: object, **kwargs: object) -> ExtractionResult:
        return ExtractionResult(
            spec_knowledge_nodes=[
                SpecKnowledgeNode(
                    node_id="SKN-0001",
                    fragment_id="AF-0001",
                    source_text="認証資格情報とは、秘密情報を指す。",
                    kind="glossary",
                    structure={
                        "type": "definition",
                        "subject": "C_CREDENTIAL",
                        "description": "秘密情報",
                    },
                    concept_ids=["C_CREDENTIAL"],
                )
            ],
            spec_knowledge_summary=SpecKnowledgeSummary(
                nodes_total=1,
                glossary_nodes=1,
                nodes_without_ast=1,
                counts_by_kind={"glossary": 1},
            ),
        )

    monkeypatch.setattr(
        "semantic_dsl_lab.interfaces.cli.main.ExtractionPipeline.extract",
        fake_extract,
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "semantic-dsl-lab",
            "extract",
            "認証資格情報とは、秘密情報を指す。",
            "--output-dir",
            str(output_dir),
        ],
    )

    main()

    nodes = json.loads((output_dir / "spec_knowledge_nodes.json").read_text(encoding="utf-8"))
    summary = json.loads((output_dir / "spec_knowledge_summary.json").read_text(encoding="utf-8"))
    assert nodes[0]["kind"] == "glossary"
    assert nodes[0]["structure"]["subject"] == "C_CREDENTIAL"
    assert summary["nodes_total"] == 1
    assert summary["glossary_nodes"] == 1
