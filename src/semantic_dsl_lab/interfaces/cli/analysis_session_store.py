import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from semantic_dsl_lab.config import ROOT_DIR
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
NON_PATH_PARENT_KEYS = {"resolution_sources"}
NON_PATH_VALUE_KEYS = {"source"}
PATH_VALUE_KEYS = {
    "source_path",
    "source_ref",
    "sessions_root",
    "session_dir",
    "artifacts_dir",
    "concept_seed",
    "base_profile_path",
    "overlay_profile_paths",
    "concepts_path",
    "results_path",
    "templates_path",
    "normalization_dir",
    "materialized_registry_view_path",
    "path",
    "manifest_path",
    "raw_value",
    "resolved_value",
}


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
        payload = json.loads((session_dir / "session.json").read_text(encoding="utf-8"))
        return AnalysisSessionRecord.model_validate(
            self._absolutize_session_payload(payload)
        )

    def write_session_record(self, record: AnalysisSessionRecord) -> None:
        session_dir = Path(record.session_dir)
        session_dir.mkdir(parents=True, exist_ok=True)
        payload = self._relativize_session_payload(record.model_dump(mode="json"))
        (session_dir / "session.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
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

    def allocate_session_id(self, stem: str, *, label: str | None = None) -> str:
        timestamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        stem_parts = [label, stem] if label else [stem]
        base = f"{timestamp}-{self.slugify('-'.join(stem_parts))}"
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

    def display_path(self, path: Path | str) -> str:
        candidate = Path(path)
        if candidate.is_absolute():
            try:
                return candidate.relative_to(ROOT_DIR).as_posix()
            except ValueError:
                return str(candidate)
        return candidate.as_posix()

    def _relativize_session_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        converted = self._convert_session_payload_paths(
            payload,
            path_context=False,
            direction="to_repo",
            allow_path_keys=True,
        )
        return converted if isinstance(converted, dict) else {}

    def _absolutize_session_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        converted = self._convert_session_payload_paths(
            payload,
            path_context=False,
            direction="from_repo",
            allow_path_keys=True,
        )
        return converted if isinstance(converted, dict) else {}

    def _convert_session_payload_paths(
        self,
        value: Any,
        *,
        path_context: bool,
        direction: str,
        allow_path_keys: bool,
    ) -> Any:
        if isinstance(value, dict):
            return {
                key: self._convert_session_payload_paths(
                    item,
                    path_context=(
                        False
                        if key in NON_PATH_VALUE_KEYS
                        else path_context or (allow_path_keys and key in PATH_VALUE_KEYS)
                    ),
                    direction=direction,
                    allow_path_keys=(
                        False if key in NON_PATH_PARENT_KEYS else allow_path_keys
                    ),
                )
                for key, item in value.items()
            }
        if isinstance(value, list):
            return [
                self._convert_session_payload_paths(
                    item,
                    path_context=path_context,
                    direction=direction,
                    allow_path_keys=allow_path_keys,
                )
                for item in value
            ]
        if not path_context or not isinstance(value, str):
            return value
        if direction == "to_repo":
            return self.display_path(value)
        return self._resolve_repo_relative_path(value)

    def _resolve_repo_relative_path(self, value: str) -> str:
        candidate = Path(value)
        if candidate.is_absolute():
            return str(candidate)
        if value in {".", ""}:
            return str(ROOT_DIR)
        return str((ROOT_DIR / candidate).resolve())
