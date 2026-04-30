from dataclasses import dataclass
from typing import Protocol

from semantic_dsl_lab.models.document_block import DocumentParseResult
from semantic_dsl_lab.models.extracted_document import ExtractedDocument
from semantic_dsl_lab.models.source_artifact import SourceArtifact


class SourceExtractorProtocol(Protocol):
    """artifact extractor protocol for route wiring."""

    def extract(self, source_artifact: SourceArtifact) -> ExtractedDocument:
        """Extract a source artifact into an intermediate document."""


class ExtractedDocumentCanonicalizerProtocol(Protocol):
    """canonicalizer protocol for route wiring."""

    def canonicalize(self, extracted_document: ExtractedDocument) -> DocumentParseResult:
        """Canonicalize an extracted document into DocumentParseResult."""


@dataclass(frozen=True)
class ArtifactRoute:
    """format ごとの extraction/canonicalization route。"""

    extractor: SourceExtractorProtocol
    canonicalizer: ExtractedDocumentCanonicalizerProtocol


class ArtifactRouteRegistry:
    """artifact format ごとの route registry。"""

    def __init__(self, default_route: ArtifactRoute) -> None:
        self.default_route = default_route
        self.routes: dict[str, ArtifactRoute] = {}

    def register(self, source_format: str, route: ArtifactRoute) -> None:
        self.routes[source_format] = route

    def resolve(self, source_format: str) -> ArtifactRoute:
        return self.routes.get(source_format, self.default_route)
