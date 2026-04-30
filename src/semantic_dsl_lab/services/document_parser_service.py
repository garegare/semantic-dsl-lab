from typing import Protocol

from semantic_dsl_lab.models.document_block import (
    DocumentBlock,
    DocumentParseResult,
)
from semantic_dsl_lab.models.extracted_document import (
    ExtractedDocument,
    ExtractedElement,
    ExtractionProvenance,
)
from semantic_dsl_lab.models.fragment import Span
from semantic_dsl_lab.models.source_artifact import SourceArtifact
from semantic_dsl_lab.services.document_block_canonicalizer import (
    MarkdownExtractedDocumentCanonicalizer,
    StructuredExtractedDocumentCanonicalizer,
)
from semantic_dsl_lab.services.document_ingestion_routes import (
    ArtifactRoute,
    ArtifactRouteRegistry,
)
from semantic_dsl_lab.services.docx_source_extractor import DocxSourceExtractor
from semantic_dsl_lab.services.markdown_document_parser import (
    MarkdownDocumentParser,
    PlainTextDocumentParser,
)

LineWithSpan = tuple[str, int, int]


class DocumentParser(Protocol):
    """入力を DocumentBlock へ変換する parser。"""

    def parse(self, source_ref: str, source_text: str) -> DocumentParseResult:
        """source を block 構造へ正規化する。"""


class TableParser(Protocol):
    """table block の差し替え口。"""

    def parse(
        self,
        source_ref: str,
        block_id: str,
        sequence: int,
        heading_path: list[str],
        lines: list[LineWithSpan],
    ) -> list[DocumentBlock]:
        """table lines を table 系 block 群へ正規化する。"""


class SourceExtractor(Protocol):
    """artifact を入力依存の抽出表現へ変換する。"""

    def extract(self, source_artifact: SourceArtifact) -> ExtractedDocument:
        """artifact から抽出結果を返す。"""


class ExtractedDocumentCanonicalizer(Protocol):
    """抽出表現を canonical DocumentBlock へ正規化する。"""

    def canonicalize(self, extracted_document: ExtractedDocument) -> DocumentParseResult:
        """抽出結果から canonical block を返す。"""


class TextSourceExtractor:
    """text 系 artifact を最小の抽出表現へ変換する extractor。"""

    def extract(self, source_artifact: SourceArtifact) -> ExtractedDocument:
        return ExtractedDocument(
            extracted_document_id=f"ED-{source_artifact.artifact_id}",
            source_ref=source_artifact.source_ref,
            artifact_id=source_artifact.artifact_id,
            elements=[
                ExtractedElement(
                    element_id="E-001",
                    element_type="raw_text",
                    text=source_artifact.text,
                    metadata={
                        "format": source_artifact.format,
                        **source_artifact.metadata,
                    },
                    provenance=ExtractionProvenance(
                        artifact_id=source_artifact.artifact_id,
                        span=Span(start=0, end=len(source_artifact.text)),
                        extraction_method="text_passthrough",
                    ),
                )
            ],
            metadata={"format": source_artifact.format},
        )


class DocumentParserService:
    """入力形式差を吸収して canonical DocumentParseResult を返す service。"""

    def __init__(
        self,
        parser: DocumentParser | None = None,
        extractor: SourceExtractor | None = None,
        canonicalizer: ExtractedDocumentCanonicalizer | None = None,
    ) -> None:
        default_parser = parser or MarkdownDocumentParser()
        self.parser = default_parser
        self.extractor = extractor or TextSourceExtractor()
        self.canonicalizer = canonicalizer or MarkdownExtractedDocumentCanonicalizer(
            parser=default_parser
        )
        self.docx_extractor = DocxSourceExtractor()
        self.structured_canonicalizer = StructuredExtractedDocumentCanonicalizer()
        default_route = ArtifactRoute(
            extractor=self.extractor,
            canonicalizer=self.canonicalizer,
        )
        self.route_registry = ArtifactRouteRegistry(default_route=default_route)
        self.route_registry.register("markdown", default_route)
        self.route_registry.register(
            "plain_text",
            ArtifactRoute(
                extractor=TextSourceExtractor(),
                canonicalizer=MarkdownExtractedDocumentCanonicalizer(
                    parser=PlainTextDocumentParser(),
                ),
            ),
        )
        self.route_registry.register(
            "docx",
            ArtifactRoute(
                extractor=self.docx_extractor,
                canonicalizer=self.structured_canonicalizer,
            ),
        )

    def parse(self, source_ref: str, source_text: str) -> DocumentParseResult:
        return self.parse_artifact(
            SourceArtifact(
                artifact_id=source_ref,
                source_ref=source_ref,
                format="markdown",
                text=source_text,
            )
        )

    def parse_artifact(self, source_artifact: SourceArtifact) -> DocumentParseResult:
        route = self.route_registry.resolve(source_artifact.format)
        extracted_document = route.extractor.extract(source_artifact)
        return route.canonicalizer.canonicalize(extracted_document)
