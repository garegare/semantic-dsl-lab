import argparse
import sys
from pathlib import Path

from semantic_dsl_lab.config import ROOT_DIR
from semantic_dsl_lab.interfaces.cli.analysis_session_filters import (
    PendingReviewFilter,
    matches_pending_review_filter,
    pending_review_queue_type,
    pending_review_warning_labels,
)
from semantic_dsl_lab.interfaces.cli.analysis_session_formatter import (
    AnalysisSessionFormatter,
)
from semantic_dsl_lab.interfaces.cli.analysis_session_store import (
    AnalysisSessionBundle,
    AnalysisSessionStore,
)
from semantic_dsl_lab.models.analysis_session import (
    AnalysisDecisionStatus,
    AnalysisDecisionStore,
    AnalysisReviewDecision,
    AnalysisSessionConfig,
    AnalysisSessionRecord,
)
from semantic_dsl_lab.models.bootstrap import (
    BootstrapReviewItem,
    CandidateSimilarityGroup,
    ConceptCandidate,
)
from semantic_dsl_lab.models.resource_bundle import ResourceInputOverrides
from semantic_dsl_lab.pipeline.resource_bootstrap_pipeline import ResourceBootstrapPipeline
from semantic_dsl_lab.services.resource_bundle_resolver import ResourceBundleResolver


def run_analysis_session_command(args: argparse.Namespace) -> None:
    sessions_root = Path(args.sessions_root or ROOT_DIR / "sessions")
    resolver = ResourceBundleResolver()
    explicit_options = _explicit_cli_options(sys.argv[1:])
    input_overrides = ResourceInputOverrides.from_paths(
        base_profile_path=(
            str(args.base_profile)
            if "--base-profile" in explicit_options and args.base_profile
            else None
        ),
        overlay_profile_paths=(
            [str(args.document_profile)]
            if "--document-profile" in explicit_options and args.document_profile
            else None
        ),
        concepts_path=(
            str(args.concepts) if "--concepts" in explicit_options and args.concepts else None
        ),
        results_path=(
            str(args.results) if "--results" in explicit_options and args.results else None
        ),
        templates_path=(
            str(args.templates) if "--templates" in explicit_options and args.templates else None
        ),
        normalization_dir=(
            str(args.normalization_dir)
            if "--normalization-dir" in explicit_options and args.normalization_dir
            else None
        ),
        concept_registry_path=(
            str(args.concept_registry)
            if "--concept-registry" in explicit_options and args.concept_registry
            else (
                str(args.registry)
                if "--registry" in explicit_options and args.registry
                else None
            )
        ),
    )
    app = AnalysisSessionApp(
        sessions_root=sessions_root,
        session_label=args.session_label,
        config=AnalysisSessionConfig(
            resource_bundle=resolver.resolve(input_overrides=input_overrides),
            input_overrides=input_overrides,
            concept_seed=(
                str(Path(args.concept_seed).expanduser().resolve())
                if "--concept-seed" in explicit_options and args.concept_seed
                else None
            ),
        ),
    )
    app.run()


def _explicit_cli_options(argv: list[str]) -> set[str]:
    return {
        token.split("=", 1)[0]
        for token in argv
        if token.startswith("--")
    }


class AnalysisSessionApp:
    def __init__(
        self,
        *,
        sessions_root: Path,
        session_label: str | None,
        config: AnalysisSessionConfig,
    ) -> None:
        self.sessions_root = sessions_root
        self.session_label = session_label
        self.config = config
        self.bootstrap_pipeline = ResourceBootstrapPipeline()
        self.resource_bundle_resolver = ResourceBundleResolver()
        self.store = AnalysisSessionStore(sessions_root)
        self.formatter = AnalysisSessionFormatter()

    def run(self) -> None:
        self.sessions_root.mkdir(parents=True, exist_ok=True)
        while True:
            sessions = self.store.list_sessions()
            self.formatter.print_startup_screen(self.sessions_root, sessions)
            command = self._read_command("startup")
            if command == "q":
                return
            if command == "n":
                self._create_session_flow()
                continue
            if command.isdigit():
                index = int(command) - 1
                if 0 <= index < len(sessions):
                    self._session_menu(sessions[index])
                else:
                    self._print_message("Unknown session number.")
                continue
            self._print_message("Allowed actions: session number / n / q")

    def _create_session_flow(self) -> None:
        print("=== NEW SESSION ===")
        print("FIELD document_path:")
        source_input = input("> ").strip()
        if not source_input:
            self._print_message("Document path is required.")
            return
        source_path = Path(source_input).expanduser().resolve()
        if not source_path.exists():
            self._print_message("Document path not found.")
            return
        if source_path.is_dir():
            self._create_session_from_directory(source_path)
            return
        self._create_session_for_file(source_path)

    def _create_session_from_directory(self, source_dir: Path) -> None:
        candidates = self.store.discover_documents(source_dir)
        print("=== DIRECTORY DOCUMENT SELECTOR ===")
        print(f"FIELD directory: {source_dir}")
        print(f"FIELD candidate_count: {len(candidates)}")
        if not candidates:
            self._print_message("No selectable documents found.")
            return
        for index, path in enumerate(candidates, start=1):
            print(f"ITEM {index}: {path.name}")
        print("ACTIONS: <number>=create-one / a=create-all / q=cancel")
        command = self._read_command("directory-selector")
        if command == "q":
            return
        if command == "a":
            for path in candidates:
                self._create_session_for_file(path, announce=False)
            self._print_message(f"Created {len(candidates)} sessions.")
            return
        if command.isdigit():
            index = int(command) - 1
            if 0 <= index < len(candidates):
                self._create_session_for_file(candidates[index])
                return
        self._print_message("Allowed actions: <number> / a / q")

    def _create_session_for_file(self, source_path: Path, *, announce: bool = True) -> None:
        if source_path.suffix.lower() not in {".md", ".txt"}:
            self._print_message("Supported session files are .md and .txt.")
            return
        session_id = self.store.allocate_session_id(
            source_path.stem,
            label=self.session_label,
        )
        session_dir = self.sessions_root / session_id
        artifacts_dir = session_dir / "artifacts"
        session_dir.mkdir(parents=True, exist_ok=False)
        artifacts_dir.mkdir(parents=True, exist_ok=True)
        record = AnalysisSessionRecord(
            session_id=session_id,
            source_path=str(source_path),
            source_ref=str(source_path),
            sessions_root=str(self.sessions_root),
            session_dir=str(session_dir),
            artifacts_dir=str(artifacts_dir),
            created_at=self.store.now(),
            updated_at=self.store.now(),
            config=self.config,
        )
        self.store.write_session_record(record)
        self.store.write_decisions(session_dir, AnalysisDecisionStore())
        self.store.append_history(
            session_dir,
            f"create_session source={self.store.display_path(source_path)}",
        )
        self._rebuild_session(record)
        if announce:
            self._print_message(f"Created session {session_id}.")

    def _session_menu(self, record: AnalysisSessionRecord) -> None:
        while True:
            record = self.store.load_session_record(Path(record.session_dir))
            self.formatter.print_session_menu(record)
            command = self._read_command("session-menu")
            if command == "b":
                return
            if command == "r":
                self._resume_session(record)
                continue
            if command == "i":
                self._inspect_session(record)
                continue
            if command == "u":
                self._rebuild_session(record)
                continue
            if command == "d":
                if self._delete_session(record):
                    return
                continue
            if command == "q":
                raise SystemExit(0)
            self._print_message("Allowed actions: r / i / u / d / b / q")

    def _resume_session(self, record: AnalysisSessionRecord) -> None:
        while True:
            bundle = self.store.load_session_bundle(record)
            pending_item = next(
                (
                    item
                    for item in bundle.review_items
                    if self._decision_key_for_candidate(
                        self._find_candidate(bundle.candidates, item.candidate_id)
                    )
                    not in bundle.decisions_by_key
                ),
                None,
            )
            if pending_item is None:
                self._print_message("No pending review items.")
                return
            self._review_item(record, pending_item, bundle)
            if self.store.load_session_record(Path(record.session_dir)).status == "completed":
                return

    def _review_item(
        self,
        record: AnalysisSessionRecord,
        item: BootstrapReviewItem,
        bundle: AnalysisSessionBundle,
    ) -> None:
        candidate = self._find_candidate(bundle.candidates, item.candidate_id)
        if candidate is None:
            self._print_message(f"Candidate not found for review_id={item.review_id}")
            return
        group = self._find_group(bundle.groups, item.similarity_group_ids)
        while True:
            is_group = group is not None
            print("=== GROUP REVIEW ===" if is_group else "=== SINGLE CANDIDATE REVIEW ===")
            self.formatter.print_review_common_fields(
                record,
                item,
                candidate,
                bundle.similarities,
                group,
            )
            if group is not None:
                self.formatter.print_group_fields(group)
                print(
                    "ACTIONS: m=approve-group / p=reject-group / "
                    "c=edited-note / u=inspect-session / "
                    "i=candidate / k=keep-pending / q=quit"
                )
            else:
                print(
                    "ACTIONS: a=approve / r=reject / "
                    "c=edited-note / s=inspect / "
                    "i=candidate / k=keep-pending / q=quit"
                )
            command = self._read_command("group-review" if is_group else "single-review")
            if self._handle_review_command(record, item, candidate, bundle, group, command):
                return

    def _handle_review_command(
        self,
        record: AnalysisSessionRecord,
        item: BootstrapReviewItem,
        candidate: ConceptCandidate,
        bundle: AnalysisSessionBundle,
        group: CandidateSimilarityGroup | None,
        command: str,
    ) -> bool:
        if command == "q":
            raise SystemExit(0)
        if command == "i":
            return self._inspect_candidate_flow(record, candidate, bundle)
        if command == "k":
            self.store.append_history(
                Path(record.session_dir),
                f"keep_pending review_id={item.review_id}",
            )
            return True
        if group is None and command == "s":
            self.formatter.print_session_summary(
                self.store.load_session_record(Path(record.session_dir))
            )
            return False
        if group is not None and command == "u":
            self.formatter.print_session_summary(
                self.store.load_session_record(Path(record.session_dir))
            )
            return False
        if command == "c":
            note = self._prompt_note()
            action = "edited-group-note" if group is not None else "edited-note"
            self._save_decision(record, item, candidate, "edited", action, note)
            return True
        mapping = self._decision_mapping(group)
        if command in mapping:
            status, action = mapping[command]
            if group is None:
                self._save_decision(record, item, candidate, status, action)
            else:
                self._save_group_decision(record, group, bundle, status, action)
            return True
        self._print_message(
            "Allowed actions: m / p / c / u / i / k / q"
            if group is not None
            else "Allowed actions: a / r / c / s / i / k / q"
        )
        return False

    def _inspect_session(self, record: AnalysisSessionRecord) -> None:
        review_filter = PendingReviewFilter()
        while True:
            bundle = self.store.load_session_bundle(record)
            print("=== INSPECT SESSION ===")
            self.formatter.print_session_summary(
                self.store.load_session_record(Path(record.session_dir))
            )
            print(f"FIELD active_pending_filter: {review_filter.describe()}")
            print(
                "ACTIONS: r=resume / c=candidate / "
                "g=history-log / l=list-pending / "
                "f=set-filter / x=clear-filter / b=back / q=quit"
            )
            command = self._read_command("inspect-session")
            if command == "b":
                return
            if command == "q":
                raise SystemExit(0)
            if command == "r":
                self._resume_session(record)
                return
            if command == "g":
                self._print_history(record)
                continue
            if command == "l":
                self._print_pending_reviews(bundle, review_filter)
                continue
            if command == "f":
                review_filter = self._prompt_pending_review_filter(review_filter)
                continue
            if command == "x":
                review_filter = PendingReviewFilter()
                self._print_message("Cleared pending review filter.")
                continue
            if command == "c":
                print("FIELD review_id_or_index:")
                candidate = self._resolve_candidate_from_input(input("> ").strip(), bundle)
                if candidate is None:
                    self._print_message("Candidate not found.")
                    continue
                self._inspect_candidate_flow(record, candidate, bundle)
                continue
            self._print_message("Allowed actions: r / c / g / l / f / x / b / q")

    def _inspect_candidate_flow(
        self,
        record: AnalysisSessionRecord,
        candidate: ConceptCandidate,
        bundle: AnalysisSessionBundle,
    ) -> bool:
        while True:
            self.formatter.print_candidate_inspect_screen(candidate, bundle.similarities)
            print("ACTIONS: a=act / b=back / q=quit")
            command = self._read_command("inspect-candidate")
            if command == "q":
                raise SystemExit(0)
            if command == "b":
                return False
            if command in {"a", "act"}:
                review_item = self._find_review_item_for_candidate(bundle, candidate.candidate_id)
                if review_item is None:
                    self._print_message("Review item not found for candidate.")
                    continue
                self._review_item(record, review_item, bundle)
                return True
            self._print_message("Allowed actions: a / b / q")

    def _rebuild_session(self, record: AnalysisSessionRecord) -> None:
        source_path = Path(record.source_path)
        if source_path.suffix.lower() not in {".md", ".txt"}:
            raise SystemExit("analysis-session rebuild supports only .md and .txt sources")
        runtime_bundle = self.resource_bundle_resolver.resolve(
            saved_bundle=record.config.resource_bundle,
            input_overrides=self.config.input_overrides,
        )
        self.bootstrap_pipeline.bootstrap(
            source_ref=record.source_ref,
            source_text=source_path.read_text(encoding="utf-8"),
            resource_bundle=runtime_bundle,
            concept_seed_path=(
                Path(record.config.concept_seed) if record.config.concept_seed else None
            ),
            output_dir=Path(record.artifacts_dir) / "bootstrap",
        )
        rebuilt_record = self.store.load_session_record(Path(record.session_dir))
        rebuilt_bundle = self.store.load_session_bundle(rebuilt_record)
        review_items = rebuilt_bundle.review_items
        decision_store = self.store.load_decisions(Path(record.session_dir))
        decision_keys = {
            decision.decision_key or decision.local_concept_id or decision.candidate_id
            for decision in decision_store.decisions
        }
        completed = sum(
            1
            for item in review_items
            if self._decision_key_for_review_item(item, rebuilt_bundle) in decision_keys
        )
        updated = record.model_copy(
            update={
                "updated_at": self.store.now(),
                "total_review_items": len(review_items),
                "completed_review_items": completed,
                "current_review_index": min(completed, len(review_items)),
                "status": (
                    "completed"
                    if review_items and completed == len(review_items)
                    else "active"
                ),
                "config": record.config.model_copy(
                    update={
                        "resource_bundle": runtime_bundle,
                        "input_overrides": self.config.input_overrides,
                    }
                ),
            }
        )
        self.store.write_session_record(updated)
        self.store.append_history(Path(record.session_dir), "rebuild_artifacts")
        self._print_message(f"Rebuilt artifacts for {record.session_id}.")

    def _delete_session(self, record: AnalysisSessionRecord) -> bool:
        print("=== DELETE SESSION ===")
        print(f"FIELD session_id: {record.session_id}")
        print("ACTIONS: y=delete / n=cancel")
        if self._read_command("delete-session") != "y":
            return False
        session_dir = Path(record.session_dir)
        for path in sorted(session_dir.rglob("*"), reverse=True):
            if path.is_file():
                path.unlink()
            elif path.is_dir():
                path.rmdir()
        session_dir.rmdir()
        self._print_message(f"Deleted session {record.session_id}.")
        return True

    def _print_pending_reviews(
        self,
        bundle: AnalysisSessionBundle,
        review_filter: PendingReviewFilter,
    ) -> None:
        print("=== PENDING REVIEWS ===")
        print(f"FIELD active_filter: {review_filter.describe()}")
        decisions_by_key = bundle.decisions_by_key
        matched = 0
        for index, item in enumerate(bundle.review_items, start=1):
            candidate = self._find_candidate(bundle.candidates, item.candidate_id)
            if self._decision_key_for_candidate(candidate) in decisions_by_key:
                continue
            group = self._find_group(bundle.groups, item.similarity_group_ids)
            if not matches_pending_review_filter(
                review_filter,
                item=item,
                candidate=candidate,
                group=group,
            ):
                continue
            matched += 1
            surface = candidate.surface if candidate is not None else item.source_text
            warning_labels = ", ".join(pending_review_warning_labels(item, candidate)) or "-"
            print(
                f"ITEM {index}: {item.review_id} | "
                f"candidate_id={item.candidate_id} | surface={surface} | "
                f"queue_type={pending_review_queue_type(group)} | "
                f"warning_labels={warning_labels} | source_text={item.source_text}"
            )
        print(f"FIELD matched_pending_items: {matched}")

    def _prompt_pending_review_filter(
        self,
        current_filter: PendingReviewFilter,
    ) -> PendingReviewFilter:
        print("=== SET PENDING FILTER ===")
        print("FIELD queue_type(single_review/group_review/blank):")
        queue_type = input("> ").strip().lower()
        if queue_type and queue_type not in {"single_review", "group_review"}:
            self._print_message("queue_type must be single_review, group_review, or blank.")
            return current_filter
        print("FIELD warning_label(blank=any):")
        warning_label = input("> ").strip()
        print("FIELD surface_contains(blank=any):")
        surface_query = input("> ").strip()
        updated_filter = PendingReviewFilter(
            queue_type=queue_type or None,
            warning_label=warning_label or None,
            surface_query=surface_query or None,
        )
        self._print_message(f"Active pending review filter: {updated_filter.describe()}")
        return updated_filter

    def _print_history(self, record: AnalysisSessionRecord) -> None:
        print("=== HISTORY LOG ===")
        history_path = Path(record.session_dir) / "history.log"
        if history_path.exists():
            for line in history_path.read_text(encoding="utf-8").splitlines()[-20:]:
                print(line)

    def _save_decision(
        self,
        record: AnalysisSessionRecord,
        item: BootstrapReviewItem,
        candidate: ConceptCandidate,
        status: AnalysisDecisionStatus,
        action: str,
        reviewer_note: str = "",
    ) -> None:
        session_dir = Path(record.session_dir)
        decision_store = self.store.load_decisions(session_dir)
        decision_key = self._decision_key_for_candidate(candidate)
        decisions = [
            decision
            for decision in decision_store.decisions
            if (decision.decision_key or decision.local_concept_id or decision.candidate_id)
            != decision_key
        ]
        decisions.append(
            AnalysisReviewDecision(
                review_id=item.review_id,
                candidate_id=item.candidate_id,
                local_concept_id=candidate.local_concept_id,
                decision_key=decision_key,
                group_id=item.similarity_group_ids[0] if item.similarity_group_ids else None,
                status=status,
                action=action,
                reviewer_note=reviewer_note,
                updated_at=self.store.now(),
            )
        )
        self.store.write_decisions(session_dir, AnalysisDecisionStore(decisions=decisions))
        self.store.write_session_record(self._refresh_progress(self.store.load_session_record(session_dir)))
        self.store.append_history(
            session_dir,
            f"decision review_id={item.review_id} candidate_id={item.candidate_id} status={status}",
        )

    def _save_group_decision(
        self,
        record: AnalysisSessionRecord,
        group: CandidateSimilarityGroup,
        bundle: AnalysisSessionBundle,
        status: AnalysisDecisionStatus,
        action: str,
    ) -> None:
        group_candidate_ids = set(group.candidate_ids)
        target_items = [
            review_item
            for review_item in bundle.review_items
            if review_item.candidate_id in group_candidate_ids
        ]
        candidates_by_id = {
            candidate.candidate_id: candidate for candidate in bundle.candidates
        }
        session_dir = Path(record.session_dir)
        decision_store = self.store.load_decisions(session_dir)
        group_decision_keys = {
            self._decision_key_for_candidate(candidates_by_id.get(candidate_id))
            for candidate_id in group_candidate_ids
        }
        remaining = [
            decision
            for decision in decision_store.decisions
            if (decision.decision_key or decision.local_concept_id or decision.candidate_id)
            not in group_decision_keys
        ]
        remaining.extend(
            AnalysisReviewDecision(
                review_id=review_item.review_id,
                candidate_id=review_item.candidate_id,
                local_concept_id=(
                    candidates_by_id[review_item.candidate_id].local_concept_id
                    if review_item.candidate_id in candidates_by_id
                    else ""
                ),
                decision_key=self._decision_key_for_candidate(
                    candidates_by_id.get(review_item.candidate_id)
                ),
                group_id=group.group_id,
                status=status,
                action=action,
                reviewer_note="",
                updated_at=self.store.now(),
            )
            for review_item in target_items
        )
        self.store.write_decisions(session_dir, AnalysisDecisionStore(decisions=remaining))
        self.store.write_session_record(
            self._refresh_progress(self.store.load_session_record(session_dir))
        )
        self.store.append_history(
            session_dir,
            f"group_decision group_id={group.group_id} "
            f"candidate_ids={','.join(group.candidate_ids)} status={status}",
        )

    def _refresh_progress(self, record: AnalysisSessionRecord) -> AnalysisSessionRecord:
        bundle = self.store.load_session_bundle(record)
        review_items = bundle.review_items
        decisions_by_key = bundle.decisions_by_key
        completed = sum(
            1
            for item in review_items
            if self._decision_key_for_candidate(
                self._find_candidate(bundle.candidates, item.candidate_id)
            )
            in decisions_by_key
        )
        return record.model_copy(
            update={
                "updated_at": self.store.now(),
                "completed_review_items": completed,
                "current_review_index": completed,
                "status": (
                    "completed"
                    if review_items and completed == len(review_items)
                    else "active"
                ),
            }
        )

    def _resolve_candidate_from_input(
        self,
        value: str,
        bundle: AnalysisSessionBundle,
    ) -> ConceptCandidate | None:
        review_items = bundle.review_items
        candidates = bundle.candidates
        if value.isdigit():
            index = int(value) - 1
            if 0 <= index < len(review_items):
                return self._find_candidate(candidates, review_items[index].candidate_id)
        for item in review_items:
            if item.review_id == value:
                return self._find_candidate(candidates, item.candidate_id)
        return self._find_candidate(candidates, value)

    def _find_candidate(
        self,
        candidates: list[ConceptCandidate],
        candidate_id: str,
    ) -> ConceptCandidate | None:
        return next(
            (
                candidate
                for candidate in candidates
                if candidate.candidate_id == candidate_id
            ),
            None,
        )

    def _find_group(
        self,
        groups: list[CandidateSimilarityGroup],
        group_ids: list[str],
    ) -> CandidateSimilarityGroup | None:
        group_id_set = set(group_ids)
        return next((group for group in groups if group.group_id in group_id_set), None)

    def _find_review_item_for_candidate(
        self,
        bundle: AnalysisSessionBundle,
        candidate_id: str,
    ) -> BootstrapReviewItem | None:
        return next(
            (
                item
                for item in bundle.review_items
                if item.candidate_id == candidate_id
            ),
            None,
        )

    def _decision_mapping(
        self,
        group: CandidateSimilarityGroup | None,
    ) -> dict[str, tuple[AnalysisDecisionStatus, str]]:
        if group is None:
            return {"a": ("approved", "approve"), "r": ("rejected", "reject")}
        return {"m": ("approved", "approve-group"), "p": ("rejected", "reject-group")}

    def _decision_key_for_review_item(
        self,
        item: BootstrapReviewItem,
        bundle: AnalysisSessionBundle,
    ) -> str:
        candidate = self._find_candidate(bundle.candidates, item.candidate_id)
        return self._decision_key_for_candidate(candidate)

    def _decision_key_for_candidate(
        self,
        candidate: ConceptCandidate | None,
    ) -> str:
        if candidate is None:
            return ""
        return candidate.local_concept_id or candidate.candidate_id

    def _prompt_note(self) -> str:
        print("FIELD reviewer_note:")
        return input("> ").strip()

    def _read_command(self, screen_name: str) -> str:
        print(f"COMMAND {screen_name}:")
        return input("> ").strip().lower()

    def _print_message(self, message: str) -> None:
        print(f"MESSAGE: {message}")
