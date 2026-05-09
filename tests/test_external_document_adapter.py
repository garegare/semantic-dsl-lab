import json
import sys
from pathlib import Path

import pytest

from semantic_dsl_lab.interfaces.cli.main import main
from semantic_dsl_lab.models.external_document import ExternalDocumentPayload
from semantic_dsl_lab.pipeline.extraction_pipeline import ExtractionPipeline
from semantic_dsl_lab.services.external_document_adapter import ExternalDocumentAdapter


def _sample_payload() -> ExternalDocumentPayload:
    return ExternalDocumentPayload.model_validate(
        {
            "payload_id": "PAYLOAD-001",
            "source_ref": "external-word",
            "source_type": "word_json",
            "source_text": "original text from upstream",
            "segments": [
                {
                    "segment_id": "SEG-001",
                    "segment_type": "heading",
                    "text": "ログイン機能",
                    "depth": 1,
                    "location": {"page_index": 1, "paragraph_index": 0},
                },
                {
                    "segment_id": "SEG-002",
                    "segment_type": "paragraph",
                    "text": "ログイン失敗が5回連続した場合、システムはアカウントをロックする。",
                    "parent_segment_id": "SEG-001",
                    "heading_path": ["ログイン機能"],
                    "depth": 1,
                    "location": {"page_index": 1, "paragraph_index": 1},
                },
                {
                    "segment_id": "SEG-003",
                    "segment_type": "table_cell",
                    "text": "管理者",
                    "heading_path": ["ログイン機能"],
                    "location": {
                        "sheet_name": "権限一覧",
                        "table_index": 0,
                        "row_index": 1,
                        "column_index": 0,
                        "cell_address": "A2",
                    },
                },
            ],
        }
    )


def test_external_document_adapter_preserves_provenance_metadata() -> None:
    adapted = ExternalDocumentAdapter().adapt(_sample_payload())

    assert adapted.summary.segment_count == 3
    assert adapted.summary.document_block_count == 3
    assert adapted.summary.raw_fragment_count == 2
    assert adapted.document_parse_result.blocks[1].parent_block_id == "B-001"
    assert adapted.document_parse_result.blocks[1].metadata["page_index"] == "1"
    assert adapted.document_parse_result.blocks[2].metadata["sheet_name"] == "権限一覧"
    assert adapted.document_parse_result.blocks[2].metadata["cell_address"] == "A2"
    assert adapted.raw_fragments[0].source_block_id == "B-002"
    assert adapted.analysis_fragments[0].heading_path == ["ログイン機能"]
    assert adapted.analysis_fragments[0].context_window.next_fragment_id == "AF-0002"
    assert any(diagnostic.code == "source_text_mismatch" for diagnostic in adapted.diagnostics)


def test_external_document_adapter_output_feeds_existing_extraction_pipeline() -> None:
    adapted = ExternalDocumentAdapter().adapt(_sample_payload())

    result = ExtractionPipeline().extract_from_adapted_document(adapted)

    assert result.document_parse_result is not None
    assert result.document_blocks[1].metadata["page_index"] == "1"
    assert [fragment.fragment_id for fragment in result.raw_fragments] == [
        fragment.fragment_id for fragment in adapted.raw_fragments
    ]
    assert [fragment.fragment_id for fragment in result.analysis_fragments] == [
        fragment.fragment_id for fragment in adapted.analysis_fragments
    ]
    assert len(result.rules) == 1
    assert result.rules[0].ast.provenance.source_block_id == "B-002"


def test_import_external_document_cli_writes_adapter_artifacts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    input_file = tmp_path / "external_document.json"
    output_dir = tmp_path / "out"
    input_file.write_text(
        json.dumps(_sample_payload().model_dump(mode="json"), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "semantic-dsl-lab",
            "import-external-document",
            "--input-file",
            str(input_file),
            "--output-dir",
            str(output_dir),
            "--run-extract",
        ],
    )

    main()

    document_blocks = json.loads((output_dir / "document_blocks.json").read_text(encoding="utf-8"))
    extraction_result = json.loads(
        (output_dir / "extraction_result.json").read_text(encoding="utf-8")
    )
    analysis_fragments = json.loads(
        (output_dir / "analysis_fragments.json").read_text(encoding="utf-8")
    )
    assert document_blocks[2]["metadata"]["cell_address"] == "A2"
    assert [item["fragment_id"] for item in analysis_fragments] == [
        item["fragment_id"] for item in extraction_result["analysis_fragments"]
    ]
    assert extraction_result["rules"][0]["ast"]["provenance"]["source_block_id"] == "B-002"
