import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel

from semantic_dsl_lab.models.analysis_session import (
    AnalysisDecisionStore,
    AnalysisReviewDecision,
    AnalysisSessionRecord,
)
from semantic_dsl_lab.models.bootstrap import (
    BootstrapReviewItem,
    CandidateSimilarity,
    CandidateSimilarityGroup,
    ConceptCandidate,
)

DOCUMENT_EXTENSIONS = {".md", ".txt"}


@dataclass
class AnalysisSessionBundle:
    candidates: list[ConceptCandidate]
    review_items: list[BootstrapReviewItem]
    similarities: list[CandidateSimilarity]
    groups: list[CandidateSimilarityGroup]
    decisions_by_review_id: dict[str, AnalysisReviewDecision]
    decisions_by_key: dict[str, AnalysisReviewDecision]


class AnalysisSessionStore:
    def __init__(self, sessions_root: Path) -> None:
        self.sessions_root = sessions_root

    def list_sessions(self) -> list[AnalysisSessionRecord]:
        records: list[AnalysisSessionRecord] = []
        for path in sorted(self.sessions_root.iterdir()):
            if (path / "session.json").exists():
                records.append(self.load_session_record(path))
        return sorted(records, key=lambda item: item.updated_at, reverse=True)

    def load_session_record(self, session_dir: Path) -> AnalysisSessionRecord:
        return AnalysisSessionRecord.model_validate_json(
            (session_dir / "session.json").read_text(encoding="utf-8")
        )

    def write_session_record(self, record: AnalysisSessionRecord) -> None:
        session_dir = Path(record.session_dir)
        session_dir.mkdir(parents=True, exist_ok=True)
        (session_dir / "session.json").write_text(
            json.dumps(record.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def load_decisions(self, session_dir: Path) -> AnalysisDecisionStore:
        decisions_path = session_dir / "decisions.json"
        if not decisions_path.exists():
            return AnalysisDecisionStore()
        return AnalysisDecisionStore.model_validate_json(decisions_path.read_text(encoding="utf-8"))

    def write_decisions(self, session_dir: Path, store: AnalysisDecisionStore) -> None:
        (session_dir / "decisions.json").write_text(
            json.dumps(store.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def append_history(self, session_dir: Path, message: str) -> None:
        history_path = session_dir / "history.log"
        with history_path.open("a", encoding="utf-8") as handle:
            handle.write(f"{self.now()} {message}\n")

    def load_session_bundle(self, record: AnalysisSessionRecord) -> AnalysisSessionBundle:
        bootstrap_dir = Path(record.artifacts_dir) / "bootstrap"
        candidates = self.load_json_models(
            bootstrap_dir / "concept_candidates.json",
            ConceptCandidate,
        )
        review_items = self.load_json_models(
            bootstrap_dir / "bootstrap_review_items.json",
            BootstrapReviewItem,
        )
        similarities = self.load_json_models(
            bootstrap_dir / "candidate_similarities.json",
            CandidateSimilarity,
        )
        groups = self.load_json_models(
            bootstrap_dir / "candidate_similarity_groups.json",
            CandidateSimilarityGroup,
        )
        decisions = self.load_decisions(Path(record.session_dir))
        return AnalysisSessionBundle(
            candidates=candidates,
            review_items=review_items,
            similarities=similarities,
            groups=groups,
            decisions_by_review_id={
                decision.review_id: decision for decision in decisions.decisions
            },
            decisions_by_key={
                (
                    decision.decision_key
                    or decision.local_concept_id
                    or decision.candidate_id
                ): decision
                for decision in decisions.decisions
            },
        )

    def load_json_models[T: BaseModel](self, path: Path, model_class: type[T]) -> list[T]:
        payload = json.loads(path.read_text(encoding="utf-8"))
        return [model_class.model_validate(item) for item in payload]

    def allocate_session_id(self, stem: str) -> str:
        timestamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        base = f"{timestamp}-{self.slugify(stem)}"
        candidate = base
        serial = 1
        while (self.sessions_root / candidate).exists():
            serial += 1
            candidate = f"{base}-{serial:02d}"
        return candidate

    def discover_documents(self, source_dir: Path) -> list[Path]:
        return sorted(
            path
            for path in source_dir.iterdir()
            if path.is_file() and path.suffix.lower() in DOCUMENT_EXTENSIONS
        )

    def now(self) -> str:
        return datetime.now(UTC).isoformat()

    def slugify(self, value: str) -> str:
        normalized = re.sub(r"[^A-Za-z0-9]+", "-", value).strip("-").lower()
        return normalized or "document"
